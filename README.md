# Ralphy

Ralphy is a Python CLI that orchestrates autonomous multi-agent workflows. It builds on the [Ralph pattern](https://github.com/snarktank/ralph) — an autonomous AI agent loop that runs coding tools repeatedly until all tasks are complete — and extends it with multi-agent coordination, context management, and skill extraction.

## What's different from Ralph

Ralph runs a single agent in a loop with fresh context each iteration. Ralphy adds:

- **4-agent architecture**: Worker (executes tasks), Monitor (watches progress in real-time), Summarizer (compresses context between iterations), Skill Extractor (captures reusable knowledge from failures and workarounds)
- **Configurable backend**: Claude Code (default) or kiro-cli, switchable via config
- **Git branch isolation**: Each session runs on its own `ralphy/<name>` branch, enabling parallel sessions
- **Context memory**: A living `_context.md` file accumulates agent output across iterations, with automatic summarization when it exceeds a threshold
- **Per-iteration archiving**: Raw output and LLM-generated summaries saved for every iteration
- **Skill learning**: Reusable skills extracted from agent struggles are written to `.claude/skills/` (or `.kiro/skills/`), promotable to global scope

## Install

```bash
pip install -e .
```

Requires Python 3.11+ and either [Claude Code](https://docs.anthropic.com/en/docs/claude-code) or [kiro-cli](https://www.npmjs.com/package/@anthropic/kiro-cli) on PATH.

## Quick start

```bash
# 1. Create a session (scaffolds prompt.md + tasks.md)
ralphy run my_feature

# 2. Fill in the session files
vim .ralphy/sessions/session_my_feature/prompt.md
vim .ralphy/sessions/session_my_feature/tasks.md

# 3. Run the agent loop (creates git branch ralphy/my_feature from main)
ralphy run my_feature

# Fork from a different branch
ralphy run my_feature --start-from develop

# Limit iterations
ralphy run my_feature --max-iterations 5

# Resume a paused session
ralphy run my_feature
```

## Session files

Each session has two user-authored files:

**`prompt.md`** (read-only context) — Background, architecture, constraints. Never modified by the agent.

**`tasks.md`** (tasks + status) — Two sections:

```markdown
# Tasks

## Tasks
### 1. Set up the database schema
### 1.1. Create users table
### 1.2. Create orders table
### 2. Implement the API endpoints

## Status
- [ ] 1. Set up the database schema
- [ ] 1.1. Create users table
- [ ] 1.2. Create orders table
- [ ] 2. Implement the API endpoints
```

The agent checks off tasks in the Status section and writes `<promise>COMPLETE</promise>` when done.

## Commands

| Command | Description |
|---------|-------------|
| `ralphy run <session>` | Start or resume a session |
| `ralphy promote` | Promote workspace skills to global `~/.claude/skills/` |

### `ralphy run` options

| Option | Default | Description |
|--------|---------|-------------|
| `--max-iterations N` | 50 | Maximum agent loop iterations |
| `--start-from <branch>` | main | Base branch to fork from (new sessions only) |
| `--no-monitor` | false | Disable the monitor agent |

## Configuration

Optional `.ralphy/config.yaml`:

```yaml
max_iterations: 50
base_branch: "main"
completion_signal: "<promise>COMPLETE</promise>"
monitor:
  enabled: true
  interval_seconds: 5
summarization:
  threshold_lines: 3000
  keep_recent_lines: 100
agent_backend:
  name: "claude"            # "claude" or "kiro-cli"
  claude:
    flags: "-p --dangerously-skip-permissions"
  kiro_cli:
    flags: "--trust-all-tools --no-interactive"
```

## Architecture

```
.ralphy/
  config.yaml
  sessions/
    index.yaml                          # session registry
    session_<name>/
      prompt.md                         # read-only context
      tasks.md                          # tasks + agent status
      _context.md                       # living memory
      monitor.log                       # monitor observations
      archive/
        history/                        # context snapshots before summarization
        iterations/                     # per-iteration output + summaries
.claude/skills/                         # extracted skills (claude backend)
```

**Agent loop per iteration:**
1. Read prompt.md, tasks.md, _context.md
2. Assemble prompt and spawn worker agent
3. Stream output to _context.md via tee
4. Archive iteration output and generate summary
5. Extract skills from new context
6. Check for completion signal
7. Summarize context if over threshold

## Credits

Built on the [Ralph pattern](https://github.com/snarktank/ralph) by Geoffrey Huntley and snarktank.

## License

MIT
