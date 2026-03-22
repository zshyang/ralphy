# Implementation Plan: Ralphy CLI

## Overview

Build the Ralphy CLI as an installable Python package using click and PyYAML. Implementation proceeds bottom-up: project scaffolding → data model & config → workspace/session resolution → agent loop core → monitor → summarizer → skill promotion → signal handling → CLI wiring.

## Tasks

- [x] 1. Project scaffolding and package structure
  - [x] 1.1 Create pyproject.toml with entry point, dependencies (click, PyYAML), and Python 3.11+ requirement
    - Define `[project.scripts] ralphy = "ralphy.cli:main"` entry point
    - Add click, PyYAML as dependencies
    - Configure for `uv tool install ralphy`
    - _Requirements: 18.1, 18.2_
  - [x] 1.2 Create package directory structure and __init__.py files
    - `src/ralphy/` with `__init__.py`, `cli.py`, `config.py`, `workspace.py`, `session.py`, `agents.py`, `monitor.py`, `summarizer.py`, `promote.py`, `signals.py`
    - `src/ralphy/prompts/` with bundled system prompt files: `agent.md`, `monitor.md`, `summarizer.md`
    - _Requirements: 16.3_
  - [x] 1.3 Create stub CLI with click group, `run` command, and `promote` command
    - Wire `@click.group()` with `run` and `promote` subcommands
    - Add `--max-iterations` and `--no-monitor` options to `run`
    - _Requirements: 17.1, 17.2, 17.3_

- [x] 2. Configuration and data model
  - [x] 2.1 Implement config loading from `.ralph/config.yaml` with defaults
    - Parse YAML, merge with defaults (max_iterations: 50, monitor.enabled: true, monitor.interval_seconds: 5, summarization.threshold_lines: 3000, summarization.keep_recent_lines: 100, completion_signal: `<promise>COMPLETE</promise>`)
    - CLI flags override config values
    - _Requirements: 15.1, 15.2, 15.3_
  - [x] 2.2 Write property test for config round-trip parsing
    - **Property 14: Config parsing round-trip**
    - **Validates: Requirement 15.1**
  - [x] 2.3 Implement index.yaml session registry read/write
    - Load/save `index.yaml` with session entries (status, created_at, last_run_at, iteration_count, branch, summary_count)
    - Enforce unique session names on write
    - _Requirements: 13.1, 13.2_
  - [x] 2.4 Write property test for index uniqueness enforcement
    - **Property 5: Index enforces session and branch uniqueness**
    - **Validates: Requirements 4.3, 13.2**

- [x] 3. Workspace discovery and session resolution
  - [x] 3.1 Implement `find_workspace_root()` — walk up from cwd to find `.ralph/`
    - Return nearest ancestor containing `.ralph/`, or None
    - _Requirements: 1.1, 1.3_
  - [x] 3.2 Write property test for workspace discovery
    - **Property 1: Workspace discovery finds nearest ancestor**
    - **Validates: Requirements 1.1, 1.3**
  - [x] 3.3 Implement auto-creation of `.ralph/` with default structure when not found
    - Create `.ralph/`, `.ralph/sessions/`, `.ralph/config.yaml` (empty or defaults)
    - _Requirements: 1.2_
  - [x] 3.4 Implement `resolve_session(session_name)` — full session resolution flow
    - Create session dir with empty prompt.md, tasks.md, context.md if not exists → print message, exit
    - Detect empty/template files → print message, exit
    - Check index: running → error; paused/completed → resume; not found → register new
    - _Requirements: 2.1, 2.2, 2.3, 3.1, 3.2_
  - [x] 3.5 Write property tests for session scaffolding and empty file detection
    - **Property 2: Session scaffolding creates valid empty files**
    - **Property 3: Empty file detection rejects unfilled files**
    - **Validates: Requirements 2.1, 2.2**

- [x] 4. Checkpoint — Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 5. Git branch management
  - [x] 5.1 Implement git branch creation and checkout for sessions
    - Create branch `ralphy/<session_name>` on new session registration
    - Checkout existing branch on resume
    - Validate git is on PATH, error with message if not
    - _Requirements: 4.1, 4.2, 17.5_
  - [x] 5.2 Write property test for session registration with branch
    - **Property 4: Session registration creates correct branch and index entry**
    - **Validates: Requirements 2.3, 4.1**

- [x] 6. Agent loop core
  - [x] 6.1 Implement prompt assembly — combine system prompt + prompt.md + tasks.md + context.md
    - Read bundled system prompt from package
    - Read session files each iteration
    - _Requirements: 5.1, 5.2, 6.1, 6.2_
  - [x] 6.2 Write property test for prompt assembly completeness
    - **Property 6: Prompt assembly includes all components**
    - **Validates: Requirement 5.2**
  - [x] 6.3 Implement Agent 1 (Worker) spawning via kiro-cli subprocess
    - Spawn `kiro-cli --trust-all-tools --no-interactive` with assembled prompt
    - Stream output to context.md in real-time via tee (subprocess pipe + file write)
    - Validate kiro-cli is on PATH, error with install instructions if not
    - _Requirements: 5.3, 14.5, 17.4_
  - [x] 6.4 Implement completion signal detection — scan tasks.md for configured signal
    - Check for `<promise>COMPLETE</promise>` (or configured value) after each iteration
    - _Requirements: 8.1, 8.2, 8.3_
  - [x] 6.5 Write property test for completion signal detection
    - **Property 9: Completion signal detection**
    - **Validates: Requirement 8.1**
  - [x] 6.6 Implement the main `run_loop()` — iterate, enforce max_iterations, update index
    - Loop up to max_iterations, call agent each iteration
    - Increment iteration_count in index after each iteration
    - Set status to completed on signal, paused on max iterations
    - _Requirements: 5.4, 5.5, 3.3, 3.4, 3.5_
  - [x] 6.7 Write property test for iteration count tracking
    - **Property 7: Iteration count tracks correctly and respects bounds**
    - **Validates: Requirements 5.4, 5.5**

- [x] 7. Checkpoint — Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 8. Monitor agent
  - [x] 8.1 Implement Monitor Agent (Agent 2) — background thread with incremental line reading
    - Run in background thread, every N seconds read new lines from context.md since last check
    - Feed new lines to its own kiro-cli instance with monitor system prompt
    - Write observations to monitor.log
    - Non-fatal: catch exceptions, log, continue Agent 1
    - _Requirements: 9.1, 9.2, 9.3, 9.4_
  - [x] 8.2 Write property test for incremental line reading
    - **Property 10: Monitor reads lines incrementally**
    - **Validates: Requirement 9.2**
  - [x] 8.3 Wire monitor into agent loop — start/stop with `--no-monitor` support
    - Start monitor thread when Agent 1 spawns (if enabled)
    - Stop monitor thread when Agent 1 finishes
    - Respect `--no-monitor` flag and `monitor.enabled` config
    - _Requirements: 9.1, 9.5_

- [x] 9. Context summarization and skill extraction
  - [x] 9.1 Implement summarization trigger — check context.md line count against threshold
    - After each iteration, count lines in context.md
    - Trigger summarization if exceeds threshold
    - _Requirements: 10.1_
  - [x] 9.2 Write property test for summarization threshold trigger
    - **Property 11: Summarization triggers at threshold**
    - **Validates: Requirement 10.1**
  - [x] 9.3 Implement `run_summarizer()` — archive, summarize via LLM, write new context.md
    - Python: copy context.md → archive/history_<timestamp>.md
    - LLM: generate summary via kiro-cli with summarizer system prompt
    - Python: write new context.md = summary + last N raw lines
    - Retry once on failure; restore from archive on second failure
    - Reset monitor line counter after summarization
    - _Requirements: 10.2, 10.3, 10.4, 10.5, 10.6, 10.7_
  - [x] 9.4 Write property test for summarization archive and recent lines preservation
    - **Property 12: Summarization preserves content via archive and keeps recent lines**
    - **Validates: Requirements 10.2, 10.4**
  - [x] 9.5 Implement skill extraction — extract skills from archived content via kiro-cli
    - Feed archived content to kiro-cli with skill extraction prompt
    - Write extracted skills to `.kiro/skills/` using Python file I/O
    - _Requirements: 11.1, 11.2_

- [x] 10. Checkpoint — Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 11. Signal handling
  - [x] 11.1 Implement SIGINT/SIGTERM handler — graceful shutdown
    - Catch SIGINT and SIGTERM
    - Kill Agent 1 subprocess
    - Stop Agent 2 monitor thread
    - Set session status to `paused` in index.yaml
    - Exit cleanly
    - _Requirements: 14.1, 14.2, 14.3, 14.4_

- [x] 12. Skill promotion command
  - [x] 12.1 Implement `ralphy promote` — read workspace and global skills
    - Read `.kiro/skills/` and `~/.kiro/skills/`
    - Exit with message if no workspace skills exist
    - _Requirements: 12.1, 12.2_
  - [x] 12.2 Implement promotion merge proposal via kiro-cli
    - Feed both skill sets to kiro-cli agent for duplicate/conflict detection
    - Write proposed merge to `.ralph/promotion_draft.md`
    - _Requirements: 12.3, 12.4_
  - [x] 12.3 Implement interactive review loop — accept/revise/reject
    - Print draft path, prompt user for action
    - Accept: write merged skills to `~/.kiro/skills/`, delete draft
    - Revise: collect feedback, regenerate via kiro-cli, loop
    - Reject: delete draft, abort
    - _Requirements: 12.5, 12.6, 12.7_

- [x] 13. Index rebuild and error handling
  - [x] 13.1 Implement index rebuild from disk — scan session directories to reconstruct index.yaml
    - Scan `.ralph/sessions/` for session dirs
    - Reconstruct index entries from directory presence
    - Detect and handle corrupted index.yaml
    - _Requirements: 13.3_
  - [x] 13.2 Write property test for index rebuild consistency
    - **Property 13: Index rebuild from disk is consistent**
    - **Validates: Requirement 13.3**

- [x] 14. Wire everything together in CLI
  - [x] 14.1 Wire `ralphy run` command — connect workspace discovery, session resolution, config, git, agent loop, signal handling
    - Full flow: find workspace → resolve session → load config → checkout branch → run loop → handle completion/pause
    - _Requirements: 1.1, 1.2, 1.3, 2.1, 2.2, 2.3, 3.1, 3.2, 5.1, 17.1_
  - [x] 14.2 Wire `ralphy promote` command — connect skill reading, merge proposal, review loop
    - Full flow: read skills → propose merge → review loop → write or abort
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5, 17.2_
  - [x] 14.3 Write integration tests for run and promote end-to-end flows
    - Test session creation, resume, completion detection
    - Test promote with accept/reject paths
    - _Requirements: 17.1, 17.2_

- [x] 15. Final checkpoint — Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 16. Agent backend abstraction
  - [ ] 16.1 Implement `AgentBackend` abstraction — factory for claude vs kiro-cli
    - Define backend interface: command name, autonomous flags, how to invoke with a prompt
    - `claude` backend: `claude -p --dangerously-skip-permissions`
    - `kiro-cli` backend: `kiro-cli --trust-all-tools --no-interactive`
    - Read `agent_backend.name` from config, default to `claude`
    - _Requirements: 18.1, 18.2, 18.3, 18.4, 18.5_
  - [ ] 16.2 Update all agent spawning to use backend abstraction
    - Replace hardcoded kiro-cli calls in Worker, Monitor, Summarizer, Skill Extractor
    - Validate chosen backend is on PATH, error with install instructions if not
    - _Requirements: 18.4, 17.4_
  - [ ] 16.3 Update config defaults and parsing for agent_backend settings
    - Add `agent_backend.name`, `agent_backend.claude.flags`, `agent_backend.kiro_cli.flags` to config schema
    - _Requirements: 15.4_
  - [ ] 16.4 Write tests for backend abstraction
    - Test factory returns correct backend for "claude" and "kiro-cli"
    - Test command construction with correct flags
    - Test PATH validation for each backend
    - _Requirements: 18.1, 18.2, 18.3_

- [ ] 17. Base branch support (--start-from)
  - [ ] 17.1 Add `--start-from` CLI option to `run` command
    - Default to `main`, overridable per invocation
    - Ignored on resume (existing session already has a branch)
    - _Requirements: 4.4, 4.5, 4.7, 17.3_
  - [ ] 17.2 Update git branch creation to fork from base branch
    - `git checkout -b ralphy/<session_name> <base_branch>`
    - Record `base_branch` in index.yaml entry
    - _Requirements: 4.1, 4.4, 4.5, 4.6_
  - [ ] 17.3 Update index.yaml schema to include `base_branch` field
    - Add `base_branch` to session entry on registration
    - Read `base_branch` default from config.yaml
    - _Requirements: 4.6, 15.2_
  - [ ] 17.4 Write tests for base branch support
    - Test branch created from main by default
    - Test branch created from custom base via --start-from
    - Test --start-from ignored on resume
    - Test base_branch recorded in index.yaml
    - _Requirements: 4.4, 4.5, 4.6, 4.7_

- [ ] 18. Archive directory restructure
  - [ ] 18.1 Restructure archive to use `archive/history/` and `archive/iterations/` subdirectories
    - Update summarizer to archive to `archive/history/history_<timestamp>.md`
    - Create subdirectories automatically when first needed
    - _Requirements: 21.1, 21.2, 21.3_
  - [ ] 18.2 Implement per-iteration output archiving
    - Record context.md line count before each iteration (iteration_start_offset)
    - After iteration, extract new lines from offset → `archive/iterations/iteration_<N>_output.md`
    - _Requirements: 19.1, 19.2_
  - [ ] 18.3 Implement per-iteration summary generation
    - After saving iteration output, generate LLM summary via agent backend
    - Save to `archive/iterations/iteration_<N>_summary.md`
    - Non-fatal: log warning and continue if summary generation fails
    - _Requirements: 19.3, 19.5_
  - [ ] 18.4 Write tests for archive restructure
    - Test history archives go to `archive/history/`
    - Test iteration output files created with correct content
    - Test iteration summary files created
    - Test subdirectories auto-created
    - Test iteration summary failure is non-fatal
    - **Property 13: Per-iteration output and summary are saved**
    - _Requirements: 19.1, 19.2, 19.3, 19.4, 19.5, 21.1, 21.2, 21.3_

- [ ] 19. Checkpoint — Ensure all new tests pass
  - Run full test suite, verify all new and existing tests pass

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties from the design document
- All file I/O is Python; only summary generation, skill extraction, iteration summaries, and promotion merge use agent backend LLM calls
- System prompts are bundled in the package under `src/ralphy/prompts/`
- Tasks 1-15 (original) are complete; tasks 16-19 cover the three new design changes
