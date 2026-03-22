# Design Document: Ralphy CLI

## Overview

Ralphy is a Python CLI that orchestrates autonomous multi-agent workflows using a configurable agent backend. It coordinates four agents:

- **Agent 1 (Worker)**: Executes tasks defined in `tasks.md`, using `prompt.md` as read-only context, via the agent backend
- **Agent 2 (Monitor)**: Watches Agent 1's output and tracks file changes (local + remote) via its own agent backend instance
- **Agent 3 (Summarizer)**: Compresses context between iterations when it overflows the line threshold
- **Agent 4 (Skill Extractor)**: Runs after every iteration to extract reusable skills from the latest context and writes them to `.kiro/skills/`

### Agent Backend

Ralphy supports two agent backends, configured via `config.yaml`:

| Backend | Command | Autonomous flags | Default |
|---------|---------|-----------------|---------|
| **Claude Code** | `claude` | `-p --dangerously-skip-permissions` | Yes |
| **kiro-cli** | `kiro-cli` | `--trust-all-tools --no-interactive` | No |

- `-p` (print mode) = non-interactive, single prompt in / response out
- `--dangerously-skip-permissions` = trust all tools without prompting

All four agents use the same backend. The backend is a session-level setting — switching mid-session is not supported.

**Terminology note**: Each session has a single memory file: `_context.md`. It starts empty and accumulates Agent 1's output (appended in real-time via tee). After each iteration, Python saves that iteration's raw output to `archive/iterations/iteration_<N>_output.md` and an LLM generates a brief summary saved to `archive/iterations/iteration_<N>_summary.md`. When `_context.md` exceeds the line threshold, Python code archives it as `archive/history/history_<timestamp>.md`, then Agent 3 (via the agent backend) generates a summary. Python writes the summary + last 100 raw lines into a fresh `_context.md`. This cycle repeats — _context.md is always the agent's living memory.

**Separation of concerns**: All file I/O (archiving, copying, truncating, writing _context.md) is done by Python code. Only summary generation, skill extraction, and skill promotion use the LLM via the agent backend. The `index.yaml` session registry is only touched by Python code, never by agents.

Ralphy is workspace-scoped — all state lives in `.ralphy/` at the project root, found by walking up from the current directory (same discovery pattern as git finding `.git/`). Installable via `uv` for global CLI availability.

### Git Branch Isolation

Each session runs on its own git branch, named `ralphy/<session_name>`. This enables multiple sessions to work in parallel without interfering with each other. When a session starts, Ralphy creates the branch from a base branch and checks it out. The base branch defaults to `main` but can be overridden with `--start-from <branch_name>`. When sessions complete, the user merges branches back using standard git or kiro — Ralphy does not include merge functionality.

### Session Files

Each session has two user-authored files with distinct roles:

- **`prompt.md`** (read-only context): The user's ground truth. Contains background, constraints, references, architecture decisions — everything the agent needs to understand the project. No agent ever modifies this file. It is re-read each iteration as immutable context.
- **`tasks.md`** (user tasks + agent status): Has two sections. The user carefully defines numbered tasks in the Tasks section. The agent writes progress and checks off tasks in the Status section.

## Data Model

### index.yaml — Session Registry

Lives at `.ralphy/sessions/index.yaml`. This is the central registry of all sessions. **Only touched by Python code, never by agents.**

Schema:

```yaml
sessions:
  <session_name>:
    status: running | paused | completed
    created_at: "2026-03-18T14:30:22"     # ISO 8601
    last_run_at: "2026-03-18T16:04:55"    # ISO 8601, updated each iteration
    iteration_count: 7                     # total iterations executed
    branch: "ralphy/my_first_plan"         # git branch for this session
    base_branch: "main"                    # branch this session was forked from
    summary_count: 0                       # how many times summarization ran
```

- `status: running` — agent loop is actively executing
- `status: paused` — interrupted (Ctrl+C) or max iterations reached
- `status: completed` — completion signal detected in tasks.md

### Directory Structure

```
my-project/
  .ralphy/
    config.yaml                              # user settings (optional, defaults used if absent)
    sessions/
      index.yaml                             # session registry (schema above)
      session_my_first_plan/                 # session dir (prefixed with session_)
        prompt.md                            # read-only context (user-authored, never modified by agent)
        tasks.md                             # user-defined tasks + agent-written status
        _context.md                           # agent's living memory (starts empty, accumulates output)
        monitor.log                          # Agent 2 observations
        archive/
          history/                           # archived full _context.md snapshots before summarization
            history_2026-03-18T143022.md
            history_2026-03-19T091500.md
          iterations/                        # per-iteration output and summaries
            iteration_001_output.md          # raw Agent 1 output from iteration 1
            iteration_001_summary.md         # LLM-generated summary of iteration 1
            iteration_002_output.md
            iteration_002_summary.md
  .claude/                                     # (or .kiro/ when using kiro-cli backend)
    skills/                                  # workspace-level learned skills (extracted by Agent 4)
```

System prompts for agents (agent, monitor, summarizer, skill_extractor) are bundled inside the Ralphy Python package, not in `.ralphy/`. Users don't need to manage them.

### prompt.md — Read-Only Context (User-Authored)

The user writes this file carefully. It is the ground truth for the project. Agent 1 reads it every iteration as immutable context but never modifies it.

```markdown
# My Prompt

## Background
What this project is about, why we're doing it, key constraints.

## Architecture
System design, key components, data flow.

## References
- Link to design doc
- Link to API spec
- Link to relevant code

## Constraints
- Must use Python 3.11+
- Must not modify files outside src/
- Leviathan remote path: /fsx/shared/checkpoints/
```

### tasks.md — User Tasks + Agent Status

Has two sections with distinct ownership:

- **Tasks section** (user-owned): The user defines numbered tasks with hierarchy. No checkboxes here — this is the specification of what needs to be done.
- **Status section** (agent-owned): The user initializes this with checkbox entries mirroring the tasks. Agent 1 checks them off and appends progress notes.

```markdown
# Tasks

## Tasks
### 1. Set up the database schema
### 1.1. Create users table
### 1.2. Create orders table
### 2. Implement the API endpoints
### 2.1. GET /users
### 2.2. POST /orders
### 3. Write integration tests

## Status
- [ ] 1. Set up the database schema
- [ ] 1.1. Create users table
- [ ] 1.2. Create orders table
- [ ] 2. Implement the API endpoints
- [ ] 2.1. GET /users
- [ ] 2.2. POST /orders
- [ ] 3. Write integration tests

(Agent 1 checks off tasks and appends progress notes below)
```

Agent 1 checks off tasks (`- [x]`) in the Status section and appends progress notes. When all tasks are done, Agent 1 writes `<promise>COMPLETE</promise>` in the Status section. The tasks.md file is re-read each iteration because Agent 1 modifies the Status section.

## CLI Interface

### `ralphy run <session_name>`

The only way to start or resume a session. No separate `init` command needed.

**Behavior**:
1. Walk up from cwd to find `.ralphy/`; auto-create if not found
2. Look for `.ralphy/sessions/session_<session_name>/`
   - If session dir does not exist → create it with template `prompt.md` and `tasks.md`, then print: "Session created. Edit prompt.md and tasks.md, then run again." and exit
   - If session dir exists but `prompt.md` or `tasks.md` is empty/template-only → print: "Fill in prompt.md and tasks.md first, then run again." and exit
3. Check `index.yaml` (Python code only, never agents):
   - If session exists with `status: running` → error: "Session already running"
   - If session exists with `status: paused` or `completed` → resume (continue from last iteration count)
   - If session not in index → create git branch `ralphy/<session_name>` from the base branch, register as new, `iteration_count: 0`
4. Checkout the session's git branch
5. Start the agent loop

**Options**:
- `--max-iterations N` (default: 50, overrides config)
- `--start-from <branch_name>` (default: `main`) — base branch to fork from when creating a new session. Ignored on resume.
- `--no-monitor` (disable Agent 2)

### `ralphy promote`

Promotes learned skills from workspace `.kiro/skills/` to global `~/.kiro/skills/`.

**Behavior**:
1. Read learned skills from `.kiro/skills/`
2. Read existing global skills from `~/.kiro/skills/`
3. Feed both to a `kiro-cli` agent that detects duplicates/conflicts and proposes a merge
4. Write proposed merge to a temporary promotion doc `.ralphy/promotion_draft.md`
5. Print the path and ask the user to open it in their editor to review
6. Enter a review loop:
   - User reviews the draft in their editor and provides feedback in terminal (accept, reject, or revise instructions)
   - If revise: feed feedback to kiro-cli, regenerate the draft, ask user to review again
   - If accept: write merged files to `~/.kiro/skills/`, delete draft, done
   - If reject: delete draft, abort

## Use Cases

### UC1: Start a new session

```bash
# First run creates the session folder with template files
ralphy run my_plan
# → "Session created. Edit prompt.md and tasks.md, then run again."

# User fills in the prompt (context) and tasks
vim .ralphy/sessions/session_my_plan/prompt.md
vim .ralphy/sessions/session_my_plan/tasks.md

# Second run creates git branch ralphy/my_plan from main and starts the agent loop
ralphy run my_plan

# Or fork from a different branch
ralphy run my_plan --start-from develop
```

### UC2: Resume a paused session

```bash
# Session was interrupted (Ctrl+C) or hit max iterations
# Just run again — Ralphy detects paused status, checks out branch, continues
ralphy run my_plan
```

### UC3: Parallel sessions

```bash
# Start two sessions — each on its own git branch (forked from main by default)
ralphy run feature_a    # branch: ralphy/feature_a from main
ralphy run feature_b    # branch: ralphy/feature_b from main (in another terminal)

# Or fork from different branches
ralphy run feature_c --start-from develop

# When both complete, merge branches using git or kiro (not ralphy)
git checkout main
git merge ralphy/feature_a
git merge ralphy/feature_b
```

### UC4: Promote learned skills to global

```bash
ralphy promote
# Shows diff of workspace skills vs global skills
# User confirms merge
```

## Data Flow

### Agent Loop — One Iteration

```mermaid
flowchart TD
    START([Start Iteration]) --> READ_PROMPT[Read prompt.md as immutable context]
    READ_PROMPT --> READ_TASKS[Read tasks.md<br/>fresh each iteration — agent modifies status]
    READ_TASKS --> BUILD_CTX[Read _context.md<br/>agent's living memory]
    BUILD_CTX --> RECORD_OFFSET[Python: record _context.md<br/>line count as iteration_start_offset]
    RECORD_OFFSET --> SPAWN_A1[Spawn Agent 1<br/>agent backend with prompt + tasks + context]

    SPAWN_A1 --> A1_RUN[Agent 1 executes<br/>output streams → _context.md via tee]

    SPAWN_A1 -.->|parallel, if monitor enabled| SPAWN_A2[Spawn Agent 2<br/>agent backend monitor instance]
    SPAWN_A2 --> MON_LOOP[Every N seconds:<br/>read new _context.md lines<br/>feed to agent backend for LLM reasoning<br/>→ monitor.log]
    
    A1_RUN --> STOP_MON[Stop Agent 2]
    MON_LOOP --> STOP_MON
    
    STOP_MON --> SAVE_ITER[Python: extract _context.md lines<br/>from iteration_start_offset to end<br/>→ archive/iterations/iteration_N_output.md<br/>LLM: generate iteration summary<br/>→ archive/iterations/iteration_N_summary.md]
    SAVE_ITER --> CHECK_DONE{tasks.md contains<br/>COMPLETE signal?}

    CHECK_DONE -->|yes| DONE([Session Complete<br/>status → completed])
    CHECK_DONE -->|no| SKILL_EXT[Agent 4: Skill Extractor<br/>agent backend with skill_extractor prompt<br/>reads _context.md<br/>→ .kiro/skills/]
    SKILL_EXT --> CHECK_SIZE{_context.md ><br/>threshold lines?}
    CHECK_SIZE -->|no| NEXT([Next Iteration])
    CHECK_SIZE -->|yes| SUMMARIZE[Python: archive _context.md<br/>→ archive/history/history_timestamp.md<br/>LLM: generate summary<br/>Python: write new _context.md<br/>Python: reset Agent 2 line counter]
    SUMMARIZE --> NEXT
```

**Prompt is immutable context**: `prompt.md` is read every iteration but never modified by any agent. It is the user's ground truth.

**Tasks re-read each iteration**: `tasks.md` is read fresh each iteration because Agent 1 modifies the Status section (checks off tasks, writes progress).

**Completion signal**: Detected by scanning `tasks.md` for `<promise>COMPLETE</promise>`. Agent 1 writes this in the Status section when it believes all tasks are done. Python checks for it between iterations.

**Per-iteration archiving**: Before each iteration, Python records the current line count of `_context.md` as the offset. After Agent 1 finishes, Python extracts lines from that offset to the end of `_context.md` — these are the new lines produced by this iteration. Python copies them to `archive/iterations/iteration_<N>_output.md`, and an LLM generates a brief summary saved to `archive/iterations/iteration_<N>_summary.md`. No in-memory buffering is needed since the output is already on disk via `tee`.

**Summarization — Python vs LLM split**: File operations (archive, copy, write) are done by Python. Only summary text generation uses the LLM via the agent backend. Skill extraction is handled separately by Agent 4 after every iteration. This keeps the process deterministic where possible.

**Why monitor can be disabled**: For lightweight runs or when spawning a second agent backend instance is too expensive. The `--no-monitor` flag or `monitor.enabled: false` in config skips Agent 2.

**Context threshold**: Default 3000 lines. A single iteration typically produces 200-400 lines, so this triggers after roughly 8-10 iterations. Summarization runs between iterations so it never interrupts the working agent.

### Session Resolution Flow

```mermaid
flowchart TD
    INPUT[ralphy run session_name] --> FIND_RALPH[Walk up from cwd<br/>to find .ralphy/]
    FIND_RALPH --> FOUND{.ralphy/<br/>found?}
    FOUND -->|no| CREATE_RALPH[Auto-create .ralphy/<br/>with defaults]
    FOUND -->|yes| CHECK_DIR
    CREATE_RALPH --> CHECK_DIR
    
    CHECK_DIR{session dir<br/>exists?}
    CHECK_DIR -->|no| CREATE_SESSION[Create session dir<br/>with template prompt.md + tasks.md<br/>ask user to fill them in]
    CHECK_DIR -->|yes| CHECK_FILES{prompt.md + tasks.md<br/>filled in?}
    
    CHECK_FILES -->|no, still template| PROMPT_USER([Print: fill in prompt.md<br/>and tasks.md first])
    CHECK_FILES -->|yes| CHECK_INDEX{In index.yaml?}
    
    CHECK_INDEX -->|yes, running| ERROR([Error: session already running])
    CHECK_INDEX -->|yes, paused/completed| RESUME[Resume: checkout branch<br/>load existing context]
    CHECK_INDEX -->|no| REGISTER[Create git branch from base branch<br/>register new session in index.yaml]
    
    CREATE_SESSION --> PROMPT_USER
    RESUME --> RUN([Start agent loop])
    REGISTER --> RUN
```

### Skill Promotion Flow

```mermaid
flowchart TD
    START([ralphy promote]) --> LOAD[Read .kiro/skills/<br/>workspace learned skills]
    LOAD --> READ_GLOBAL[Read ~/.kiro/skills/<br/>global skills]
    READ_GLOBAL --> MERGE_CHECK[Agent via backend:<br/>detect duplicates/conflicts<br/>propose merge]
    MERGE_CHECK --> WRITE_DRAFT[Write proposed merge<br/>to .ralphy/promotion_draft.md]
    WRITE_DRAFT --> SHOW[Print path, ask user<br/>to open draft in editor]
    SHOW --> REVIEW{User review?}
    REVIEW -->|accept| WRITE[Write merged skills<br/>to ~/.kiro/skills/<br/>delete draft]
    REVIEW -->|revise| FEEDBACK[User provides feedback]
    FEEDBACK --> REGENERATE[Feed feedback to kiro-cli<br/>regenerate draft]
    REGENERATE --> WRITE_DRAFT
    REVIEW -->|reject| ABORT([Delete draft, aborted])
    WRITE --> DONE([Done])
```


## Agent Responsibilities

### Agent 1 (Worker)
- Reads `prompt.md` as immutable context (never modifies it)
- Reads `tasks.md` to know what to work on
- Checks off tasks (`- [x]`) and writes progress to the Status section of `tasks.md`
- Writes `<promise>COMPLETE</promise>` in tasks.md Status section when all tasks are done
- Executes via the agent backend (default: `claude -p --dangerously-skip-permissions`)
- Output streamed to `_context.md` in real-time via `tee` (survives Ctrl+C)
- Both files re-read each iteration; prompt.md for context, tasks.md for current task state
- Full input to agent = prompt.md + tasks.md + _context.md + agent system prompt (bundled in package)

### Agent 2 (Monitor)
- Runs in parallel with Agent 1 in a background thread
- Every N seconds (default 5): reads new lines from `_context.md` since last check
- Feeds the diff to its own agent backend instance with monitoring system prompt
- Uses its own tools (shell, file read, ssh, etc.) to check local and remote file changes — pure LLM reasoning
- Writes observations to `monitor.log`
- State: a line counter in the Python process memory (which line of _context.md was last read)
- Line counter resets only when summarization happens (not every cycle)
- Non-fatal: if Agent 2 crashes, Agent 1 continues unaffected

### Agent 3 (Summarizer)
- Runs between iterations only (after Agent 1 finishes, before next iteration starts)
- Triggered when `_context.md` exceeds threshold (default 3000 lines)
- Python archives current `_context.md` → `archive/history/history_<timestamp>.md`
- LLM generates summary of archived content via the agent backend
- Python writes new `_context.md`: summary + last 100 raw lines
- New _context.md is only written after successful summarization (atomic safety)

### Agent 4 (Skill Extractor)
- Runs after every iteration (after completion check, before summarization check)
- Reads the current `_context.md` content
- Feeds it to its own agent backend instance with the `skill_extractor.md` system prompt
- Writes extracted skills to `.kiro/skills/` at the workspace level
- Non-fatal: if skill extraction fails, the loop continues unaffected
- Separate from summarization — runs regardless of context size

## Config

```yaml
# .ralphy/config.yaml (all fields optional, defaults shown)
max_iterations: 50
monitor:
  enabled: true
  interval_seconds: 5
summarization:
  threshold_lines: 3000
  keep_recent_lines: 100
base_branch: "main"                          # default base branch for new sessions
completion_signal: "<promise>COMPLETE</promise>"
agent_backend:
  name: "claude"                             # "claude" (default) or "kiro-cli"
  claude:
    flags: "-p --dangerously-skip-permissions"
  kiro_cli:
    flags: "--trust-all-tools --no-interactive"
```

## Key Function Flows

### 1. find_workspace_root()

```
Start from cwd
While current_dir != filesystem root:
  If .ralphy/ exists in current_dir → return current_dir
  current_dir = parent of current_dir
Return None (not found)
```

### 2. resolve_session(session_name)

```
INPUT: session_name (string)
OUTPUT: Session object or exit with message

1. workspace_root = find_workspace_root() or cwd (auto-create .ralphy/ if needed)
2. session_dir = workspace_root / .ralphy / sessions / session_{session_name}
3. If session_dir does not exist:
   a. Create session_dir/
   b. Write template prompt.md and tasks.md
   c. Print "Session created. Edit prompt.md and tasks.md, then run again."
   d. Exit
4. If prompt.md or tasks.md is empty/template-only:
   a. Print "Fill in prompt.md and tasks.md first, then run again."
   b. Exit
5. Load index.yaml (Python only)
6. If session in index and status == running → ERROR "Already running"
7. If session in index and status == paused|completed → checkout branch, return Session(resume=True)
8. If session not in index → create branch ralphy/{session_name} from base_branch (default: main, or --start-from value), register with base_branch in index, return Session(resume=False)
```

### 3. run_loop(session, config)

```
INPUT: Session, Config
OUTPUT: final status (completed | paused)

1. FOR i in range(remaining_iterations):
   a. Python: set session.status = running in index.yaml
   b. Read prompt.md (immutable context, fresh each iteration)
   c. Read tasks.md (fresh each iteration — agent modifies status)
   d. Read _context.md (agent's living memory)
   e. Assemble prompt = system prompt + context + prompt.md + tasks.md
   f. Python: record current line count of _context.md as iteration_start_offset
   g. Spawn Agent 1: agent backend with assembled prompt
      - Stream output → append to _context.md via subprocess + tee
   h. If monitor enabled: start Agent 2 in background thread
   i. Wait for Agent 1 process to finish
   j. Stop Agent 2
   k. Python: extract lines from iteration_start_offset to end of _context.md → archive/iterations/iteration_<N>_output.md
   l. LLM: generate brief iteration summary from iteration output → archive/iterations/iteration_<N>_summary.md
   l. Python: scan tasks.md for completion_signal
      - If found: status=completed, return
   m. LLM: run Agent 4 (Skill Extractor) via agent backend with skill_extractor prompt
      - Reads _context.md, extracts skills → .kiro/skills/
   n. Python: if _context.md lines > threshold:
      - Python: archive _context.md → archive/history/history_<timestamp>.md
      - LLM: generate summary via agent backend
      - Python: write new _context.md (summary + last 100 lines)
      - Python: reset Agent 2 line counter
   o. Python: increment iteration_count in index.yaml

2. Max iterations reached: status=paused, return
```

### 4. run_summarizer(session, config)

```
INPUT: Session, Config
OUTPUT: new _context.md, archived old context as history

1. Python: copy current _context.md → archive/history/history_<timestamp>.md
2. LLM: feed archived content + monitor.log to agent backend → produce summary text
3. Python: write new _context.md = summary text + last 100 raw lines from archived content
   (Python writes new _context.md only after successful LLM summarization — atomic safety)
```

### 5. promote_skills()

```
INPUT: none (reads from workspace .kiro/skills/)
OUTPUT: merged skills in ~/.kiro/skills/

1. Load workspace skills from .kiro/skills/
2. Load global skills from ~/.kiro/skills/
3. Feed both to agent backend: detect duplicates, conflicts, propose merge
4. Write proposed merge to .ralphy/promotion_draft.md
5. Print path, ask user to open draft in their editor
6. LOOP:
   a. User reviews in editor, responds in terminal: accept / revise / reject
   b. If accept: write merged files to ~/.kiro/skills/, delete draft, return
   c. If revise: collect user feedback, feed to agent backend, regenerate draft, go to 5
   d. If reject: delete draft, abort
```

## Signal Handling

- **SIGINT (Ctrl+C)**: Python catches it, kills Agent 1 subprocess, stops Agent 2 thread, sets session status to `paused` in index.yaml, exits cleanly. Context is already on disk (streamed via tee).
- **SIGTERM**: Same as SIGINT.
- Agent 1 output is streamed to `_context.md` in real-time, so no data is lost on interrupt.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Workspace discovery finds nearest ancestor

*For any* directory tree where `.ralphy/` exists at some ancestor level, `find_workspace_root()` called from any descendant directory shall return the nearest ancestor containing `.ralphy/`.

**Validates: Requirements 1.1, 1.3**

### Property 2: Session scaffolding creates valid empty files

*For any* valid session name where the session directory does not yet exist, `resolve_session()` shall create a `session_<name>/` directory containing an empty `prompt.md`, an empty `tasks.md`, and an empty `_context.md`.

**Validates: Requirement 2.1**

### Property 3: Empty file detection rejects unfilled files

*For any* session directory where `prompt.md` or `tasks.md` is empty (zero bytes), `resolve_session()` shall exit without starting the agent loop.

**Validates: Requirement 2.2**

### Property 4: Session registration creates correct branch and index entry

*For any* valid session name not already in the index, registering the session shall create a git branch named `ralphy/<session_name>` from the specified base branch (defaulting to `main`), and add an entry to `index.yaml` with `iteration_count: 0`, `branch: ralphy/<session_name>`, and `base_branch` set to the branch it was forked from.

**Validates: Requirements 2.3, 4.1**

### Property 5: Index enforces session and branch uniqueness

*For any* set of sessions in the Index_Registry, no two sessions shall share the same session name or the same branch name.

**Validates: Requirements 4.3, 13.2**

### Property 6: Prompt assembly includes all components

*For any* session with non-empty prompt.md, tasks.md, and _context.md, the assembled agent input shall contain the system prompt, the prompt.md content, the tasks.md content, and the _context.md content.

**Validates: Requirement 5.2**

### Property 7: Iteration count tracks correctly and respects bounds

*For any* session run with `max_iterations = N`, the agent loop shall execute at most N iterations, and after K iterations complete (without a completion signal), `iteration_count` in the index shall have increased by exactly K.

**Validates: Requirements 5.4, 5.5**

### Property 8: Prompt file immutability

*For any* session iteration, the content of `prompt.md` before the iteration shall be byte-identical to the content after the iteration.

**Validates: Requirement 6.1**

### Property 9: Completion signal detection

*For any* `tasks.md` content, the completion scanner shall return `True` if and only if the configured completion signal string appears in the file content.

**Validates: Requirement 8.1**

### Property 10: Monitor reads lines incrementally

*For any* context file with N total lines where the monitor last read up to line M, the next monitor check cycle shall read exactly lines M+1 through N (the new lines only).

**Validates: Requirement 9.2**

### Property 11: Summarization triggers at threshold

*For any* context file, summarization shall be triggered after an iteration if and only if the line count of the context file exceeds the configured threshold.

**Validates: Requirement 10.1**

### Property 12: Summarization preserves content via archive and keeps recent lines

*For any* context file that triggers summarization, the archived `archive/history/history_<timestamp>.md` file shall contain the full original context content, and the new `_context.md` shall end with the last N raw lines (configurable, default 100) from the original content.

**Validates: Requirements 10.2, 10.4**

### Property 13: Per-iteration output and summary are saved

*For any* completed iteration N, `archive/iterations/iteration_<N>_output.md` shall contain exactly the lines appended to `_context.md` during that iteration (from `iteration_start_offset` to end of file), and `archive/iterations/iteration_<N>_summary.md` shall exist and contain a non-empty LLM-generated summary of that iteration's activity.

**Validates: Per-iteration archiving requirement**

### Property 14: Index rebuild from disk is consistent

*For any* set of session directories on disk, rebuilding the Index_Registry by scanning those directories shall produce an index where every directory has a corresponding entry and every entry corresponds to an existing directory.

**Validates: Requirement 13.3**

### Property 15: Config parsing round-trip

*For any* valid `config.yaml` content, parsing the config shall produce a configuration object whose values match the YAML source, and missing keys shall resolve to their documented defaults.

**Validates: Requirement 15.1**

## Error Handling

| Scenario | Response | Recovery |
|----------|----------|----------|
| No `.ralphy/` found | Auto-create on `ralphy run` | First run initializes workspace |
| Agent backend not on PATH | Error with install instructions | User installs `claude` or `kiro-cli` |
| Session dir or prompt.md missing | Auto-create session with templates | User fills in prompt.md + tasks.md, runs again |
| Session status is `running` | Error: already running | User waits or manually edits index.yaml |
| Corrupted `index.yaml` | Rebuild from session directories on disk | Scan dirs, reconstruct entries |
| Git branch conflict | Error with branch name | User resolves manually |
| Agent 2 crash | Log error, continue Agent 1 | Non-fatal, monitoring degrades gracefully |
| Agent 3 failure | Don't replace _context.md, log error | Next iteration retries if threshold still exceeded |

## Dependencies

- **Python 3.11+** with **uv** for installation (`uv tool install ralphy`)
- **click**: CLI framework
- **PyYAML**: Config and index parsing
- **claude** (default) or **kiro-cli**: Agent backend, external binary, must be on PATH
- **git**: For branch management per session
