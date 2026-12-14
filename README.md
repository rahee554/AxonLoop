<p align="center"><img src="src/axonloop/dashboard/assets/logo.svg" alt="AxonLoop: plan, build, verify, improve" width="520"></p>

<p align="center">
<a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="License: MIT"></a>
<a href="https://github.com/rahee554/AxonLoop/actions/workflows/verify.yml"><img src="https://github.com/rahee554/AxonLoop/actions/workflows/verify.yml/badge.svg" alt="CI status"></a>
<img src="https://img.shields.io/badge/version-0.7.24-blue" alt="Version 0.7.24">
<img src="https://img.shields.io/badge/python-3.10%2B-blue?logo=python&logoColor=white" alt="Python 3.10+">
<img src="https://img.shields.io/badge/dependencies-none-brightgreen" alt="No third-party dependencies">
<img src="https://img.shields.io/badge/platforms-Windows%20%7C%20Linux%20%7C%20macOS-lightgrey" alt="Windows, Linux, macOS">
<img src="https://img.shields.io/badge/author-Raheel%20Ahmad-informational" alt="Author: Raheel Ahmad">
</p>

<p align="center">
<b>Your autonomous AI project team: it plans, architects, builds, tests and learns, for any stack.</b><br>
Point your coding agent at this repo and get research-backed docs, a critiqued plan and proven, reviewed commits.
</p>

<p align="center">
<a href="#quick-start">Quick start</a> ·
<a href="#how-it-works">How it works</a> ·
<a href="#the-dashboard">Dashboard</a> ·
<a href="#works-with-any-agent">Any agent</a> ·
<a href="docs/WORKFLOW.md">Docs</a>
</p>

---

AI agents are fast. On a real project they also lose track of work, mark things done without proof, start ten tasks and finish none, stop halfway with "blocked", and fill the repo with stray files and long instruction files.

**AxonLoop is the harness that stops that.** It gives your agent:
- a dependency-aware task plan it changes only through a CLI;
- strict rules for claiming, testing, reviewing and committing;
- cheap terminal views, so it never reads big files;
- a local dashboard where you watch everything live.

It works with any stack (Rust, Go, Laravel/PHP, TypeScript, Python, mixed) and any agent that can run shell commands.

## Built on MCP, with you in control

- **Native MCP server:** `axonloop` exposes 32 tools over stdio, so Claude Code (and other MCP clients) plan, claim, submit, review and search tasks through typed calls instead of shell parsing. See [docs/MCP.md](docs/MCP.md).
- **Same rules everywhere:** MCP writes go through the same validated commands as the CLI. Agents never edit `plan.json` directly.
- **Settings the AI can manage:** `doctor` detects drift and proposes fixes, `configure --apply` syncs quotas and permissions, and the agent can request more autonomy.
- **You keep the final say:** permission grants (`autonomy grant` / `revoke`), owner decisions and protected actions (push, deploy, anything destructive) always need your explicit approval. Every decision is recorded in the plan.

## Full control, always

| You control | How |
|---|---|
| What the agent may do | Permission profiles and `autonomy grant` / `revoke` |
| What is worked on and when | `answer next`, priorities, `project block` with an owner-decision |
| Who reviews | Reviewer counts per risk level; owners can't review their own work |
| What gets committed or pushed | Task-scoped commits only; no push without you |
| Every change | Full event history, decisions and backups in the dashboard

## Quick start

You need Python 3.10+ and Git. There are no other dependencies: no pip, no npm, no Docker.

**1. Install the engine once per machine** (versions sit side by side in `~/.axonloop/engines/`):
```sh
git clone <axonloop-repo-url> axonloop && cd axonloop
axonloop.cmd setup            # Linux/macOS: ./axonloop setup
axonloop.cmd setup --path     # also add ~/.axonloop/bin to your user PATH (otherwise it prints how)
```
Or with pip straight from this repository: `pip install git+https://github.com/rahee554/AxonLoop.git`, then `axonloop setup`. From a clone, `pip install .` works too.

The engine keeps itself current: `axonloop setup` records this repository as its source, and the daily automatic check fetches the release tags from it. Patch releases apply on their own; minor and major releases wait for `python .axonloop/axonloop.py update apply`. Turn it off with `update.auto` or `AXONLOOP_NO_AUTO_UPDATE=1`. See [docs/INSTALL.md](docs/INSTALL.md#automatic-updates).

If `axonloop.py` ever says the engine is missing, run `setup` again (or `python .axonloop/axonloop.py vendor` for CI). The full guide, with expected output and a troubleshooting table, is [docs/INSTALL.md](docs/INSTALL.md).

| Global, once per machine (`~/.axonloop/`) | Per project |
|---|---|
| `engines/<version>/` the engine; `engines/current.txt` | `.axonloop/`: `axonloop.py`, `VERSION`, `config/`, `project/` (plan), `runtime/`, `logs/` |
| `bin/` the `axonloop` shims | `.claude/` (agents, skills, settings), `AGENTS.md`, `CLAUDE.md` |
| `projects.json` registry used by the hub | `.mcp.json` (the `axonloop` MCP server) |

**2. Add AxonLoop to a project** (new or existing; preview first, nothing is overwritten silently):
```sh
axonloop.cmd install /path/to/project            # preview
axonloop.cmd install /path/to/project --apply
```
The project gets only its data, a 30-line launcher (`.axonloop/axonloop.py`) pinned to the engine version, and the agent instructions. No engine code. For CI or cloud agents without the global engine, run `python .axonloop/axonloop.py vendor` and commit `.axonloop/engine/`.

**3. Open your agent in the project folder** and say:

> Read AGENTS.md and run /project-setup.

The agent then works through the **gated setup**: every step, in order, none skipped. `python .axonloop/axonloop.py project-setup status` shows where it is.

| # | Step | Checked by AxonLoop |
|---|---|---|
| 1 | toolchain: working Python, engine pin, hooks | settings hooks use an interpreter that really runs (not the Windows Store stub) |
| 2 | register on this machine | the dashboard hub lists the project |
| 3 | instructions: root `CLAUDE.md`, `AGENTS.md`, MCP | the files and the AxonLoop section exist |
| 4 | requirements analysed (`/project-analyze`) | profile with scope, acceptance and test strategy, plus recorded R#/C#/N# evidence |
| 5 | online research | evidence with real source URLs |
| 6 | toolchains and dependencies installed | environment report with no failed or unresolved item |
| 7 | agents tailored (`/project-agents`) | at least one project-specific or edited agent |
| 8 | skills tailored (`/project-skill-scout`) | at least one project-specific or edited skill |
| 9 | project docs (`/project-architect`, `/project-docs`) | `ARCHITECTURE.md`, `FILESTRUCTURE.md`, `LOGIC.md` (with diagrams), easy user `GUIDE.md`, and a README linking them, with no template placeholders |
| 10 | full task DAG | a valid plan whose tasks all have acceptance criteria |
| 11 | lessons recorded | at least one lesson from this setup |

Until `axonloop.py project-setup complete` succeeds, `project claim` and `runner start` are refused. Then the agent runs the plan with `project-run`.

**Repair an existing project:** `/axonloop-audit` analyses and fixes an older or half-finished AxonLoop install. **Update:** `/project-update`.

**Coming from 0.5?** Inside the project run `~/.axonloop/bin/axonloop update apply --mode global --dry-run`, then without `--dry-run`. Unedited engine copies in `.axonloop/` are removed, edited ones archived; plan, config and your edits stay.

Onboarding asks whether to keep, update or only audit your current AI setup. `project-migrate` archives stale instructions reversibly.

## How it works

```mermaid
flowchart LR
  A[Onboard: inspect, ask, plan] --> B[Claim a ready task]
  B --> C[Implement in owned files]
  C --> D[Run registered tests]
  D --> E{Independent review}
  E -- fail --> F[Finding, then fix task] --> C
  E -- pass --> G[Complete and scoped commit]
  G --> B
  C -. missing work .-> H[Create task, delegate, resume]
  H -.-> C
```

- **Thinks before planning:** an Opus `architect` researches current best practices and writes `docs/ARCHITECTURE.md` (mermaid), `STRUCTURE.md`, ADRs and `BEST-PRACTICES.md` with sources.
- **Ponytail pass:** every draft plan and large task is challenged (needed? simpler? CPU, memory, I/O cost?) and kept, simplified, merged, dropped or deferred.
- **Real user docs:** `/project-docs` keeps README, API, RUNBOOK and ONBOARDING true to the code.
- **Findings become fixes:** test failures and 5-10 critic roundtables feed fix tasks; backups and old logs are cleaned after verification.

| Principle | What enforces it |
|---|---|
| **One source of truth** | A JSON task DAG, changed only through `axonloop.py project`. Agents read small views (`axonloop.py answer next`, `task ID`, `search`, `health`), never the whole plan. Old history is archived automatically. |
| **Done means proven** | Completing a task requires recorded evidence, passing registered tests and independent reviewers: 1 normally, 5 for high risk, 8 for critical. Owners can't review their own work. Security findings can't be outvoted. |
| **Never stop halfway** | "Not built yet" is work, not a blocker. A task can only be blocked as a dependency on an existing fix task, or with a recorded owner-decision, credentials, capacity or external reason. |
| **No duplicates, no chaos** | Imports reject duplicate tasks. Claims enforce model quotas, file ownership and a review-backlog limit. Leases reveal abandoned work. |
| **Safe by default** | Standard permission mode asks before sensitive actions. Commits are task-scoped: no `git add -A`, no force push, no automatic push. A Bash guard catches unquoted redirects and mangled Windows paths before they litter your repo. |
| **Fully autonomous** | The owner grants permissions once. Agents never ask: they decide, record decisions, block owner-only items and keep working until the plan is done. |
| **Self-healing autonomy** | Agents cannot read `.env`, so AxonLoop keeps it in step with `.env.example` and reports key names only. A command runner for Laravel, Rust, Node, Go and Python names the cause of a failure, applies a safe fix and retries once; a missing secret becomes one owner request and lifts by itself when it is filled in. Includes speed-ups for Laravel and Rust, exact file edits and file manifests. |
| **Autopilot** | Owner questions can be decided automatically (recommended option) or by a **decision-supervisor** agent. Cleared blockers unblock themselves and the runner continues. Toggles are on the Owner decisions and Blockers pages, or use `axonloop.py autopilot set`. |
| **Fits the project** | Only the agents and skills that match the detected stack are installed. The setup gate makes the agent tailor them and write project-specific ones; plain copies do not pass. |
| **Setup before work** | `project-setup` steps are ordered and verified. No task starts until requirements, research, dependencies, agents, skills, architecture, plan and lessons are done. |
| **Stays current** | Each project knows its AxonLoop version, checks for updates once a day, and `axonloop.py update apply` upgrades it without touching files you changed. |
| **Many projects** | One switcher (Ctrl+K) lists every project on the machine with progress, version and mode, and starts its dashboard. |
| **Low token use** | Instruction files are short indexes of links. Agents load one protocol or skill at a time. Screenshot review goes to the cheapest model. |
| **Self-checking setup** | `doctor` flags oversized or contradictory instructions, broad permissions, invalid hooks, reviewers with write access, personal paths and root clutter. |

## The dashboard

Screenshots of every page are in [docs/SCREENSHOTS.md](docs/SCREENSHOTS.md).

![Overview of RustPanel in the AxonLoop dashboard](docs/screenshots/hub-rustpanel-overview-v0.6.10.png)

`axonloop.cmd dashboard` serves a local page on 127.0.0.1. It needs no build step, and it can't run commands on your machine.

- **Overview:** progress, health warnings (stale work, review backlog, bottlenecks, critical path), live agents and recent activity.
- **Board:** a kanban of planned, running, review, blocked and done. Status changes still go through the agent CLI with evidence.
- **Timeline:** a Gantt chart of task timing and a dependency graph with the critical path highlighted.
- **Agents:** live sessions grouped by runtime (Claude, Codex, …), capacity per model tier, and the full role and skill roster.
- **Quality:** tests, coverage gaps and findings. **History:** events, commits, backups and decisions.
- **Workspace:** every AxonLoop project on this machine, AI runtime integrations, and editable policy.

Light theme by default, with a dark toggle.

## Works with any agent

| Runtime | Entry point |
|---|---|
| Claude Code | `.claude/CLAUDE.md` (imports `AGENTS.md`), plus role agents and skills chosen for the project's stack, lifecycle hooks and permission profiles |
| Codex · Cursor · Copilot · Jules · Amp · Aider | `AGENTS.md` |
| Gemini CLI | set `contextFileName` to `AGENTS.md` |

- **Skills and roles** are plain Markdown, so any agent can follow them.
- **Non-Claude runtimes** report their sessions with `axonloop.py agents`, and show up on the dashboard next to Claude.
- **Many agents** can share one plan safely through claims and file ownership.
- **Many projects** each keep their own state and port, and appear together in the Workspace view.

## Everyday commands

```sh
axonloop.cmd                   # menu
axonloop.cmd status            # one-line project summary
axonloop.cmd answer next       # what's ready
axonloop.cmd answer health     # stale work, backlog, duplicates, critical path
axonloop.cmd doctor            # check the setup
axonloop.cmd projects          # all AxonLoop projects on this machine
axonloop.cmd configure --apply # sync quotas and permissions into Claude settings
```

On Linux and macOS, replace `axonloop.cmd` with `python .axonloop/axonloop.py`.

## What gets added to your project

```text
your-project/
  AGENTS.md          shared agent contract (short index of links)
  axonloop.cmd      shim for .axonloop/axonloop.py
  .mcp.json          registers the axonloop MCP server
  .claude/           Claude Code instructions, chosen agents and skills, settings with hooks
  .axonloop/
    axonloop.py  VERSION   launcher, pinned engine version
    config/ project/ policy and the plan (yours)
    docs/            protocols and input examples agents read
    runtime/ logs/   generated, ignored
```

The engine (CLI, dashboard, hub, runner) lives once per machine in `~/.axonloop/engines/<version>/`. That's all. Your code, README and CI stay yours. Read the [structure](docs/STRUCTURE.md) and [configuration](docs/CONFIGURATION.md) docs for details.

## Docs

| Doc | Covers |
|---|---|
| [INSTALL](docs/INSTALL.md) | global setup, adding a project, migrating, troubleshooting |
| [FEATURES](docs/FEATURES.md) | every feature: agent command, MCP tool, dashboard page, data location |
| [MCP](docs/MCP.md) | registering the MCP server, verifying it, all 32 tools |


## Honest limits

- **AxonLoop coordinates; your agent executes.** Native sub-agents, concurrency and hooks depend on your agent's CLI version.
- **Quotas are policy.** Model quotas and token budgets are enforced on task claims, not at the API level.
- **The dashboard shows only what was reported.** Live agents come from hooks or the `axonloop.py agents` CLI; AxonLoop never infers them.
- **No automatic installs.** The Playwright browser runner and external skills need your approval before anything is installed.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and the maintainer contract in [AGENTS.md](AGENTS.md). Engine code is in `src/axonloop/`. Run the tests with:
```sh
python -m unittest discover -s tests -v
```
Changes are listed in the [CHANGELOG](CHANGELOG.md).

By submitting a contribution you agree that it is licensed under the MIT License below, the same terms as the project.

## License

AxonLoop is released under the [MIT License](LICENSE). You may use, copy, modify, merge, publish, distribute, sublicense and sell it, including commercially, provided the copyright notice and license text are kept.

Copyright (c) 2026 Raheel Ahmad. The software is provided "as is", without warranty of any kind.

## Author

**Raheel Ahmad**
- GitHub: [github.com/rahee554](https://github.com/rahee554/)
- Website: [artflow.pk](https://artflow.pk)
