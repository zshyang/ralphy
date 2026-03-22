# Requirements Document

## Introduction

Ralphy is a Python CLI that orchestrates autonomous multi-agent workflows using a configurable agent backend (Claude Code by default, kiro-cli as alternative). It manages sessions with git branch isolation, coordinates four agents (Worker, Monitor, Summarizer, Skill Extractor), and provides skill promotion from workspace to global scope. All file I/O is performed by Python; only summary generation, skill extraction, and skill promotion use the LLM via the agent backend.

## Glossary

- **Ralphy**: The Python CLI application that orchestrates multi-agent workflows
- **Session**: A named unit of work with its own directory, git branch, and agent state
- **Worker_Agent**: Agent 1 — executes tasks defined in tasks.md using the agent backend
- **Monitor_Agent**: Agent 2 — watches file changes and Agent 1 output in parallel via its own agent backend instance
- **Summarizer_Agent**: Agent 3 — compresses context when it overflows the line threshold between iterations
- **Skill_Extractor_Agent**: Agent 4 — extracts reusable skills from context after every iteration via its own agent backend instance
- **Agent_Backend**: The CLI tool used to run agents — either `claude` (default) or `kiro-cli`
- **Base_Branch**: The git branch from which a session's branch is forked (default: `main`)
- **Iteration_Output**: The raw output from a single iteration, archived to `archive/iterations/`
- **Iteration_Summary**: An LLM-generated summary of a single iteration's activity
- **Workspace_Root**: The project directory containing `.ralphy/`, discovered by walking up from cwd
- **Session_Directory**: The directory `.ralphy/sessions/session_<name>/` containing all session files
- **Index_Registry**: The file `.ralphy/sessions/index.yaml` tracking all sessions (only modified by Python)
- **Context_File**: The file `_context.md` serving as the agent's living memory within a session
- **Prompt_File**: The file `prompt.md` containing read-only user-authored context
- **Tasks_File**: The file `tasks.md` containing user-defined tasks and agent-written status
- **Completion_Signal**: The string `<promise>COMPLETE</promise>` written by Agent 1 when all tasks are done
- **Skill**: A reusable pattern or knowledge extracted by the Summarizer and stored in `.kiro/skills/`
- **Promotion**: The process of merging workspace skills into global `~/.kiro/skills/`
- **Agent_Loop**: The iterative cycle of spawning Agent 1, monitoring, checking completion, and summarizing

## Requirements

### Requirement 1: Workspace Discovery

**User Story:** As a developer, I want Ralphy to automatically find or create the workspace root, so that I can run it from any subdirectory of my project.

#### Acceptance Criteria

1. WHEN `ralphy run` is invoked, THE Ralphy SHALL walk up from the current working directory to find a `.ralphy/` directory
2. WHEN no `.ralphy/` directory is found in any ancestor directory, THE Ralphy SHALL auto-create `.ralphy/` in the current working directory with default structure
3. WHEN `.ralphy/` is found in an ancestor directory, THE Ralphy SHALL use that directory as the Workspace_Root

### Requirement 2: Session Initialization

**User Story:** As a developer, I want Ralphy to create and scaffold new sessions automatically, so that I can start working with minimal setup.

#### Acceptance Criteria

1. WHEN `ralphy run <session_name>` is invoked and the Session_Directory does not exist, THE Ralphy SHALL create the Session_Directory with an empty Prompt_File, an empty Tasks_File, and an empty Context_File, print a message asking the user to fill in prompt.md and tasks.md, and exit
2. WHEN `ralphy run <session_name>` is invoked and the Prompt_File or Tasks_File is empty (zero bytes), THE Ralphy SHALL print a message asking the user to fill in the files and exit without starting the Agent_Loop
3. WHEN a new session is registered, THE Ralphy SHALL create a git branch named `ralphy/<session_name>` and add the session to the Index_Registry with `iteration_count: 0`

### Requirement 3: Session Status Management

**User Story:** As a developer, I want Ralphy to track session status accurately, so that I can safely run, pause, and resume sessions.

#### Acceptance Criteria

1. WHEN `ralphy run` is invoked for a session with status `running` in the Index_Registry, THE Ralphy SHALL report an error indicating the session is already running
2. WHEN `ralphy run` is invoked for a session with status `paused` or `completed`, THE Ralphy SHALL resume the session by checking out the session's git branch and continuing from the last iteration count
3. WHILE the Agent_Loop is executing, THE Ralphy SHALL maintain the session status as `running` in the Index_Registry
4. WHEN the Completion_Signal is detected in the Tasks_File, THE Ralphy SHALL set the session status to `completed` in the Index_Registry
5. WHEN the maximum iteration count is reached without a Completion_Signal, THE Ralphy SHALL set the session status to `paused` in the Index_Registry

### Requirement 4: Git Branch Isolation

**User Story:** As a developer, I want each session to operate on its own git branch forked from a specified base, so that parallel sessions do not interfere with each other.

#### Acceptance Criteria

1. WHEN a new session is started, THE Ralphy SHALL create and checkout a git branch named `ralphy/<session_name>` from the Base_Branch
2. WHEN resuming an existing session, THE Ralphy SHALL checkout the session's existing git branch before starting the Agent_Loop
3. THE Ralphy SHALL ensure each session name maps to exactly one git branch in the Index_Registry
4. THE Ralphy SHALL default the Base_Branch to `main` when `--start-from` is not provided
5. WHEN `--start-from <branch_name>` is provided, THE Ralphy SHALL use the specified branch as the Base_Branch for the new session
6. THE Ralphy SHALL record the Base_Branch in the Index_Registry for each session
7. WHEN resuming an existing session, THE Ralphy SHALL ignore the `--start-from` flag

### Requirement 5: Agent Loop Execution

**User Story:** As a developer, I want Ralphy to execute the agent loop correctly each iteration, so that tasks are completed autonomously.

#### Acceptance Criteria

1. WHEN an iteration begins, THE Ralphy SHALL read the Prompt_File as immutable context, the Tasks_File for current task state, and the Context_File for living memory
2. THE Ralphy SHALL assemble the full agent input from the system prompt (bundled in the Python package), the Prompt_File, the Tasks_File, and the Context_File
3. WHEN the Worker_Agent is spawned, THE Ralphy SHALL stream its output to the Context_File in real-time via tee
4. BEFORE spawning the Worker_Agent, THE Ralphy SHALL record the current line count of the Context_File as the iteration start offset
5. WHEN an iteration completes, THE Ralphy SHALL extract lines from the iteration start offset to the end of the Context_File and save them to `archive/iterations/iteration_<N>_output.md`
6. WHEN an iteration completes, THE Ralphy SHALL generate a brief LLM summary of the iteration's output and save it to `archive/iterations/iteration_<N>_summary.md`
7. WHEN an iteration completes, THE Ralphy SHALL increment the `iteration_count` in the Index_Registry
8. THE Ralphy SHALL enforce the `max_iterations` limit per invocation, defaulting to 50


### Requirement 6: Prompt File Immutability

**User Story:** As a developer, I want my prompt.md to remain unchanged by agents, so that my ground truth context is preserved across all iterations.

#### Acceptance Criteria

1. THE Ralphy SHALL treat the Prompt_File as read-only context that no agent modifies
2. WHEN each iteration begins, THE Ralphy SHALL re-read the Prompt_File to provide fresh immutable context to the Worker_Agent

### Requirement 7: Tasks File Ownership

**User Story:** As a developer, I want clear ownership boundaries in tasks.md, so that user-defined tasks and agent status updates coexist without conflict.

#### Acceptance Criteria

1. THE Worker_Agent SHALL only modify the Status section of the Tasks_File by checking off tasks and appending progress notes
2. WHEN all tasks are completed, THE Worker_Agent SHALL write the Completion_Signal in the Status section of the Tasks_File
3. WHEN each iteration begins, THE Ralphy SHALL re-read the Tasks_File to capture the latest agent-written status

### Requirement 8: Completion Detection

**User Story:** As a developer, I want Ralphy to detect when all tasks are done, so that sessions end automatically.

#### Acceptance Criteria

1. WHEN an iteration finishes, THE Ralphy SHALL scan the Tasks_File for the Completion_Signal
2. WHEN the Completion_Signal is found, THE Ralphy SHALL stop the Agent_Loop and set the session status to `completed`
3. THE Ralphy SHALL use the configurable `completion_signal` value from config.yaml, defaulting to `<promise>COMPLETE</promise>`

### Requirement 9: Monitor Agent

**User Story:** As a developer, I want a monitor agent to observe the worker's progress in real-time, so that file changes and anomalies are tracked.

#### Acceptance Criteria

1. WHILE the Worker_Agent is executing and monitoring is enabled, THE Ralphy SHALL run the Monitor_Agent in a background thread
2. WHEN the Monitor_Agent runs a check cycle, THE Monitor_Agent SHALL read new lines from the Context_File since the last check and feed them to its own agent backend instance
3. THE Monitor_Agent SHALL write observations to `monitor.log` in the Session_Directory
4. IF the Monitor_Agent crashes, THEN THE Ralphy SHALL log the error and continue the Worker_Agent execution without interruption
5. WHEN the `--no-monitor` flag is provided or `monitor.enabled` is `false` in config, THE Ralphy SHALL skip spawning the Monitor_Agent

### Requirement 10: Context Summarization

**User Story:** As a developer, I want context to be summarized when it grows too large, so that the agent's memory stays manageable without losing important information.

#### Acceptance Criteria

1. WHEN an iteration completes and the Context_File exceeds the configured threshold (default 3000 lines), THE Ralphy SHALL trigger summarization
2. WHEN summarization is triggered, THE Ralphy SHALL archive the current Context_File as `archive/history/history_<timestamp>.md` using Python file I/O
3. WHEN summarization is triggered, THE Summarizer_Agent SHALL generate a summary of the archived content via the agent backend
4. WHEN summarization completes successfully, THE Ralphy SHALL write a new Context_File containing the summary text followed by the last N raw lines (default 100) from the archived content
5. IF the Summarizer_Agent fails to generate a summary, THEN THE Ralphy SHALL retry the summarization once, logging a warning to the user that a retry is in progress
6. IF the Summarizer_Agent fails on retry, THEN THE Ralphy SHALL restore the Context_File from the archived copy, log the error, and continue to the next iteration

7. WHEN summarization completes, THE Ralphy SHALL reset the Monitor_Agent line counter

### Requirement 11: Skill Extraction

**User Story:** As a developer, I want reusable skills extracted from session context, so that learned patterns can be reused across sessions.

#### Acceptance Criteria

1. WHEN each iteration completes, THE Skill_Extractor_Agent SHALL extract reusable skills and patterns from the current context via its own agent backend instance with the skill_extractor system prompt
2. THE Ralphy SHALL write extracted skills to `.kiro/skills/` at the workspace level using Python file I/O

### Requirement 12: Skill Promotion

**User Story:** As a developer, I want to promote workspace skills to my global skill set, so that I can reuse learned patterns across all projects.

#### Acceptance Criteria

1. WHEN `ralphy promote` is invoked, THE Ralphy SHALL read workspace skills from `.kiro/skills/` and global skills from `~/.kiro/skills/`
2. WHEN `.kiro/skills/` does not exist or is empty, THE Ralphy SHALL display a message indicating no skills to promote and exit
3. THE Ralphy SHALL feed both skill sets to an agent backend instance that detects duplicates, conflicts, and proposes a merge
4. THE Ralphy SHALL write the proposed merge to `.ralphy/promotion_draft.md` and print the path for user review
5. WHEN the user accepts the promotion draft, THE Ralphy SHALL write the merged skills to `~/.kiro/skills/` and delete the draft
6. WHEN the user requests revisions, THE Ralphy SHALL feed the feedback to the agent backend, regenerate the draft, and present it for review again
7. WHEN the user rejects the promotion draft, THE Ralphy SHALL delete the draft and abort the promotion

### Requirement 13: Index Registry Integrity

**User Story:** As a developer, I want the session registry to be reliable and consistent, so that session state is never corrupted by agents.

#### Acceptance Criteria

1. THE Ralphy SHALL ensure the Index_Registry is only modified by Python code, never by any agent
2. THE Ralphy SHALL enforce unique session names in the Index_Registry
3. IF the Index_Registry is corrupted, THEN THE Ralphy SHALL rebuild it by scanning session directories on disk

### Requirement 14: Signal Handling

**User Story:** As a developer, I want Ralphy to handle interrupts gracefully, so that no context data is lost when I stop a session.

#### Acceptance Criteria

1. WHEN a SIGINT or SIGTERM signal is received, THE Ralphy SHALL terminate the Worker_Agent subprocess
2. WHEN a SIGINT or SIGTERM signal is received, THE Ralphy SHALL stop the Monitor_Agent thread
3. WHEN a SIGINT or SIGTERM signal is received, THE Ralphy SHALL set the session status to `paused` in the Index_Registry
4. WHEN a SIGINT or SIGTERM signal is received, THE Ralphy SHALL exit cleanly after completing steps 1-3
5. THE Ralphy SHALL stream Worker_Agent output to the Context_File in real-time, so that all context written before an interrupt is preserved on disk

### Requirement 15: Configuration

**User Story:** As a developer, I want to customize Ralphy's behavior through a config file, so that I can tune iteration limits, monitoring, and summarization thresholds.

#### Acceptance Criteria

1. THE Ralphy SHALL read configuration from `.ralphy/config.yaml` when present
2. WHEN `.ralphy/config.yaml` is absent, THE Ralphy SHALL use default values for all settings (max_iterations: 50, monitor.enabled: true, monitor.interval_seconds: 5, summarization.threshold_lines: 3000, summarization.keep_recent_lines: 100, base_branch: "main", agent_backend.name: "claude")
3. WHEN the `--max-iterations` CLI flag is provided, THE Ralphy SHALL override the config file value for max_iterations
4. THE Ralphy SHALL support `agent_backend.name` config with values `claude` (default) or `kiro-cli`

### Requirement 16: Python/LLM Separation

**User Story:** As a developer, I want a clear boundary between Python file operations and LLM calls, so that the system is deterministic where possible.

#### Acceptance Criteria

1. THE Ralphy SHALL perform all file I/O operations (archiving, copying, truncating, writing _context.md, updating index.yaml) using Python code
2. THE Ralphy SHALL use agent backend LLM calls only for summary generation, skill extraction (via the Skill_Extractor_Agent), iteration summary generation, and skill promotion merge proposals
3. THE Ralphy SHALL bundle agent system prompts inside the Python package, not in the `.ralphy/` directory

### Requirement 17: CLI Interface

**User Story:** As a developer, I want a simple CLI with clear commands, so that I can manage sessions and skills without memorizing complex syntax.

#### Acceptance Criteria

1. THE Ralphy SHALL provide a `run <session_name>` command as the single entry point for starting and resuming sessions
2. THE Ralphy SHALL provide a `promote` command for promoting workspace skills to global scope
3. THE Ralphy SHALL accept `--max-iterations N`, `--start-from <branch_name>`, and `--no-monitor` flags on the `run` command
4. WHEN the configured agent backend is not found on PATH, THE Ralphy SHALL display an error with installation instructions
5. WHEN `git` is not found on PATH, THE Ralphy SHALL display an error indicating git is required for branch management

### Requirement 18: Agent Backend Abstraction

**User Story:** As a developer, I want to choose between Claude Code and kiro-cli as my agent backend, so that I can use the tool I prefer or have available.

#### Acceptance Criteria

1. THE Ralphy SHALL support two agent backends: `claude` (default) and `kiro-cli`
2. WHEN using the `claude` backend, THE Ralphy SHALL invoke agents with `claude -p --dangerously-skip-permissions`
3. WHEN using the `kiro-cli` backend, THE Ralphy SHALL invoke agents with `kiro-cli --trust-all-tools --no-interactive`
4. THE Ralphy SHALL use the same backend for all four agents within a session
5. THE Ralphy SHALL read the backend setting from `agent_backend.name` in config.yaml

### Requirement 19: Per-Iteration Archiving

**User Story:** As a developer, I want each iteration's output and summary archived individually, so that I have a granular, browsable history of what each iteration accomplished.

#### Acceptance Criteria

1. BEFORE each iteration, THE Ralphy SHALL record the current line count of the Context_File as the iteration start offset
2. WHEN an iteration completes, THE Ralphy SHALL extract lines from the iteration start offset to the end of the Context_File and write them to `archive/iterations/iteration_<N>_output.md`
3. WHEN an iteration completes, THE Ralphy SHALL generate an LLM summary of the iteration output and write it to `archive/iterations/iteration_<N>_summary.md`
4. THE Ralphy SHALL create the `archive/iterations/` directory if it does not exist
5. THE iteration summary generation SHALL be non-fatal — if it fails, the loop continues with a logged warning

### Requirement 20: Dependencies and Installation

**User Story:** As a developer, I want to install Ralphy easily via uv, so that I can use it as a global CLI tool.

#### Acceptance Criteria

1. THE Ralphy SHALL be installable via `uv tool install ralphy` for global CLI availability
2. THE Ralphy SHALL depend on Python 3.11+, click, PyYAML, and require the configured agent backend (`claude` or `kiro-cli`) and git on PATH

### Requirement 21: Archive Directory Structure

**User Story:** As a developer, I want archived content organized into clear subdirectories, so that full context snapshots and per-iteration records are easy to find.

#### Acceptance Criteria

1. THE Ralphy SHALL store full context archives in `archive/history/` subdirectory
2. THE Ralphy SHALL store per-iteration output and summary files in `archive/iterations/` subdirectory
3. THE Ralphy SHALL create these subdirectories automatically when first needed
