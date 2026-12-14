<p align="center"><img src="../src/axonloop/dashboard/assets/logo.svg" alt="AxonLoop" width="420"></p>

# How AxonLoop is laid out

AxonLoop is the project-management harness your AI coding agent uses to plan, build, test, review and commit a project. **It is not your application.** Since 0.6 the engine is installed once per machine; a project keeps only its data and a small launcher.

- **People:** run `axonloop.cmd dashboard` (Linux/macOS: `python .axonloop/axonloop.py dashboard`) to watch progress, or `axonloop.cmd` for a menu.
- **Agents:** start from [`AGENTS.md`](../AGENTS.md) in the project root. Never read `.axonloop/` wholesale.

## Layout

```text
~/.axonloop/                      machine-wide (AXONLOOP_HOME overrides)
  engines/<version>/axonloop/     an engine, side by side; engines/current.txt names the newest setup
  bin/axonloop(.cmd)              global command: defers to a project's axonloop.py, else the current engine
  projects.json                    registry of projects for the hub and switcher

your-project/
  AGENTS.md                  shared agent contract (link index)
  axonloop.cmd              shim for .axonloop/axonloop.py
  .claude/                   Claude Code: CLAUDE.md, settings.json (hooks call axonloop.py), chosen agents/ and skills/
  .axonloop/
    axonloop.py                    launcher: runs the engine version pinned in VERSION
    VERSION                  pinned engine version
    source.json installed.json   where the install came from; hashes of managed files (safe updates)
    config/environment.json  editable policy: quotas, review quorum, health limits, git, build, logs
    project/plan.json        the single source of truth for tasks, decisions, tests, findings, commits
    project/history/         archived older events (JSON lines)
    docs/protocols/          short agent procedures, loaded one at a time
    docs/templates/          input examples (profile, tasks, test, browser)
    engine/axonloop/        optional vendored engine (`axonloop.py vendor`) for CI and cloud agents
    runtime/                 SQLite telemetry, locks, reports, scratch/ (ignored)
    logs/ artifacts/ backups/ archive/   generated and recoverable data (ignored)
```

Engine package (`src/axonloop/` in the repo): `cli.py` and `paths.py`; `core/` (task store, insights, quality gate, findings, registries); `scripts/` (one file per command); `dashboard/` (hub, server and a no-build frontend); `integrations/claude/` (hooks and permission profiles); `catalog/` (agents, skills, project AGENTS.md and CLAUDE.md); `docs/protocols/`, `templates/`, `launcher/`.

Installing into an existing project adds only `AGENTS.md`, `axonloop.cmd`, `.claude/` and `.axonloop/`. Existing files are never overwritten silently.

## How state is stored

- **One plan, one policy:** `project/plan.json` and `config/environment.json` are the only authoritative files.
  - All writes go through the CLI or the dashboard, as atomic replacements serialized by a SQLite lock.
  - A transaction that changes nothing writes nothing.
  - When the event log grows past 400 entries, older events move to `project/history/`.
- **Agents read views, not files:** `axonloop.py answer summary|next|task|search|health|critical`. Insights (stale work, review backlog, critical path, bottlenecks, duplicates) come from `core/insights.py`, shared by the CLI, the dashboard and the session-start brief.
- **Live agents are recorded as metadata only, in a separate SQLite database:**
  - Claude Code reports through hooks; other runtimes report through `axonloop.py agents`.
  - Raw prompts and tool inputs are never stored.
  - An agent that sends no events for 15 minutes is shown as "unconfirmed", not "running".
- **Many projects:** each dashboard registers itself in `~/.axonloop/projects.json`, so you can switch between projects on one machine.

## Limits

- Everything is local: it's not meant for shared network drives or distributed scheduling.
- Model labels come from agent definitions, not billing data.
- Token and cost totals, and process control, are not measured.
