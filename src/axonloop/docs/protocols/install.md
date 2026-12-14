# AxonLoop setup guide

Exact commands, each with its expected result in one line. `AX` means `python .axonloop/axonloop.py` (run inside a project). Commands use `axonloop` (the shim in `~/.axonloop/bin`); if it is not on PATH, use `python ~/.axonloop/bin/axonloop.py` instead, or `axonloop.cmd` / `./axonloop` from the AxonLoop repo.

## A. Global setup (once per machine)

Prerequisites: Python 3.10+ (`python --version` prints `Python 3.1x`), Git (`git --version`). Nothing else: no pip, npm or Docker. Claude Code (`claude --version`) and Codex are optional runtimes.

| Step | Windows | Linux / macOS | Expected |
|---|---|---|---|
| 1. Clone | `git clone <repo-url> axonloop` then `cd axonloop` | same | a `axonloop` folder with `src/axonloop/` |
| 2. Install the engine | `axonloop.cmd setup --path` | `./axonloop setup --path` | JSON with `"version"`, `"installed": [...]` and `"path": "Added to your user PATH..."` |
| 3. New terminal, verify | `axonloop version` | `axonloop version` | JSON with `"engine": "<version>"` |

- Without `--path`, setup prints how to add `~/.axonloop/bin` to PATH (`"on_path": false`). On Windows `--path` edits only your user-level PATH (registry), never the machine PATH. On Linux/macOS it prints `export PATH="$HOME/.axonloop/bin:$PATH"` for your shell profile.
- Global files: `~/.axonloop/engines/<version>/axonloop` (the engine, versions side by side), `engines/current.txt`, `bin/` (shims), `projects.json` (the hub registry). Set `AXONLOOP_HOME` to use another folder (tests do).
- **Update the engine:** `git pull` in the AxonLoop repo, then `axonloop setup` again: `"installed"` lists the new version next to the old one; `current.txt` points to it. Only the current engine is kept: older ones are deleted, and projects still pinned to them run the newest one until updated (`--keep-old` keeps them). A running hub (port 8765) is restarted on the new engine automatically (`"dashboard": {"hub": "restarted"}`); automatic updates restart it too. Opt out with `AXONLOOP_NO_HUB_RESTART=1`.
- **Remove an engine:** delete `~/.axonloop/engines/<version>/`. Projects pinned to it then fall back to the newest installed engine of the same major version, or print the fix (section D).
- **Remove everything:** delete `~/.axonloop/` (and the PATH entry). Projects keep their `.axonloop/` data.

## B. Add AxonLoop to a project

| Step | Command | Expected |
|---|---|---|
| 1. Preview | `axonloop install /path/to/project` | JSON with `"apply": false`, `"conflicts": []` |
| 2. Apply | `axonloop install /path/to/project --apply` | `Installed AxonLoop <version>`, `MCP server: added in .mcp.json`, and `Project setup: created CLAUDE.md; registered in the machine registry` |
| 2b. CI / cloud (no global engine) | `axonloop install /path/to/project --apply --vendored` | `.axonloop/engine/axonloop/cli.py` exists |
| 3. Verify | `cd /path/to/project` then `AX doctor` | `"ok": true`; each problem prints a `fix` command |
| 4. Version | `AX version` | `"pinned"` equals `"engine"` |
| 5. Set up (mandatory, gated) | open your agent in the project: "Read AGENTS.md and run /project-setup". It works through every step in order: toolchain, register, instructions, requirements, research, environment, agents, skills, architecture, plan, lessons | `AX project-setup complete` exits 0. Until then `project claim` and `runner start` are refused |
| 6. Dashboard | `AX dashboard` | `AxonLoop hub: http://127.0.0.1:8765/p/<key>/` and the browser opens |
| 7. MCP check | `AX mcp` is the server; the dashboard **Status** page shows "Answers initialize: Yes"; or `claude mcp list` | `axonloop` listed; `.mcp.json` has `mcpServers.axonloop` |
| 8. Autonomous mode (optional) | `AX autonomy grant --all` then `AX configure --mode autonomous --apply` | `"applied": true`; start a new session |
| 9. Trust the folder (Claude, unattended runs) | run `claude` once in the project and accept the trust dialog | the Status page shows "Workspace trusted: Trusted" |

Existing `AGENTS.md`, `.claude/` or `.mcp.json` entries are never overwritten: AGENTS.md is staged for a merge at `.axonloop/AGENTS.axonloop.md`, other servers in `.mcp.json` are kept.

## C. Migrating

| From | Command | Expected |
|---|---|---|
| 0.6 | `axonloop setup` (in the new repo checkout), then in the project `AX update apply --dry-run`, then `AX update apply` | `"to": "<new version>"`, `"settings_regenerated": true`, `"mcp": "added"` |
| 0.5 (engine code inside `.axonloop/`) | `AX update apply --mode global --dry-run`, then without `--dry-run` | unedited engine folders removed, edited ones archived under `.axonloop/archive/legacy-engine-*` |
| 0.1 | `axonloop install /path --upgrade-v01` (preview first) | legacy files archived, plan and config kept |

A 0.6 project whose pinned engine is gone uses the newest installed engine of the same major version and prints `Run python .axonloop/axonloop.py update apply`. The plan, config and your edits are never touched.

### Automatic updates

Once a day (hourly while offline) the session-start hook runs `AX update auto-run` in the background, and the global `axonloop` command runs `update auto-run --machine` after a command (install only). Code comes only from the `repo` that `setup` recorded in `~/.axonloop/engines/<version>/source.json` (channel `git`, set when you run setup from a clone), and only from strict `vX.Y.Z` tags: the clone must match the tag commit and `src/axonloop/VERSION`, else nothing is installed.

| Mode (`AX update auto off\|install\|patch`, default `patch`) | Effect |
|---|---|
| `off` | nothing |
| `install` | new versions are installed side by side; the project keeps its pin |
| `patch` | also re-pins to a newer patch of the project's own `major.minor` through `update apply` (changes stay uncommitted); a new minor or major is installed, `AX update status` shows `needs_consent`, and you run `AX update apply` |

- Never automatic: vendored projects (`.axonloop/engine/`), the AxonLoop repo itself (engine run from `src/`), and the `pip-git` / `pypi` channels, which are not installed (not implemented; upgrade with pip). `current.txt` never moves across a minor.
- Opt out: `AX update auto off`, or `"auto_update": false` in `~/.axonloop/config.json`, or `AXONLOOP_NO_AUTO_UPDATE=1`. `CI` set means off.
- A re-pin waits (`pending_repin` in `AX update status`) while a task lease is live, the runner or a dashboard is running, or `~/.axonloop/update.lock` is held. State: `.axonloop/runtime/update.json` and `~/.axonloop/update-state.json`.
- `AX update rollback` returns to the previous pin and stops automatic updates from choosing the version you left. If `AX doctor` fails right after an automatic re-pin, it rolls back by itself and blocks that version. The previous engine is kept by `setup --prune` for 14 days.
- Offline or unreachable origin: git calls time out after 20 s, the error is recorded (`"offline": true`) and the command that triggered it is never affected.

## D. Troubleshooting

| Symptom | Cause | Fix (then expect) |
|---|---|---|
| `no engine` / `AxonLoop engine X is not installed` from `axonloop.py` | the pinned engine is not under `~/.axonloop/engines/` | in the AxonLoop repo: `axonloop setup` (or in the project: `python .axonloop/axonloop.py vendor` for CI), then retry: JSON with `"engine"` |
| `AxonLoop X is not installed; using Y` | pin differs from the installed engine | `AX update apply`: `"to": "Y"` and the warning stops |
| `doctor`: `engine-pin` | project pin differs from the running engine | `AX update apply` |
| `~/.axonloop/engines` keeps growing | every `setup` adds a version side by side | in the AxonLoop repo: `axonloop setup --prune`: JSON `"pruned"` lists removed versions, `"kept"` the pinned/current ones with reasons |
| `axonloop: command not found` | `~/.axonloop/bin` not on PATH | `axonloop setup --path` (Windows) or add the export line (Linux/macOS), open a new terminal; or use `python .axonloop/axonloop.py` |
| `Claude Code has not trusted this folder` (runner refuses, Status shows Not trusted) | no trust accepted | run `claude` in the folder once and accept the dialog; `AX runner start` then works |
| a hook fails or `logs/hooks.log` shows `ERROR` | engine missing, or settings point to a moved launcher | `AX doctor`; `AX configure --apply` rewrites the hooks; read **Logs > Hooks** in the dashboard. Hooks never block a session |
| `Dashboard did not start` / port in use | another process holds the port | the hub uses 8765; a project server picks a free port. Set `dashboard.preferred_port` in `.axonloop/config/environment.json`, or `AX dashboard --port 0 --internal` |
| MCP not connecting (`claude mcp list` shows failed) | `.mcp.json` missing, `python` not on PATH, or the server is not approved | `AX update apply` (registers it), `AX configure --apply` (approves it), `AX mcp` should wait on stdin without errors; Status page shows the probe error |
| `Invalid running lease` / plan write waits | a crashed process holds the plan lock (SQLite releases it on exit) | wait 15 s and retry; check no `python` process is still running `axonloop.py`; never delete `plan-lock.db` while one is; a stale task is `AX project recover ID "agent stopped"` |
| `Python was not found; run without arguments to install from the Microsoft Store` | `python` is the Windows Store stub | 0.7.3+ launchers detect it and use `py -3` or the real interpreter. Rerun `axonloop setup`, then `AX configure --apply` (hooks) and `AX project-setup fix` (`.mcp.json`) |
| `Project setup is not complete` on `project claim` or `runner start` | the setup gate is open | `AX project-setup status`, then follow skill project-setup from the `next` step |
| the project is missing from the dashboard hub | not registered | `AX projects register`; `AX projects scan <folder>` registers every AxonLoop project under a folder |
| `doctor` reports `autonomy` | grants missing or settings out of date | `AX autonomy grant --all`, then `AX configure --mode autonomous --apply` |
| `.mcp.json` is invalid JSON | hand edit | fix the JSON (or delete the file), then `AX update apply` |
| plan commands fail with `Dependency cycle` or `Invalid status` | bad input | read the message; fix the input; never edit `plan.json` |

Still stuck: `AX doctor` prints the exact fix for every problem it knows; `AX version` shows engine, path and pin.

## E. Related guides

[FEATURES.md](FEATURES.md) explains every feature per project; [MCP.md](MCP.md) covers MCP registration, verification, all tools and troubleshooting.

## Full autonomy and the setup agent (0.7.20)

`axonloop install DIR --apply` now starts a new project in full autonomy: every permission granted, autonomous mode, `bypassPermissions`. Use `--standard` to keep the prompts, or switch later on the Autonomous page (or `configure --full` / `configure --mode standard --bypass off --apply`). Start a new Claude Code session after a mode change.

To set a project up with an AI that decides what it needs first: `axonloop setup-agent DIR`. It installs the core, then runs a separate Claude Code CLI session that picks the agents and skills, merges them into the project's own, tailors them, builds custom agents and finishes `project-setup`. An existing agent, skill or `CLAUDE.md` of yours is never replaced: AxonLoop's version is staged in `.axonloop/merge/` for merging.

One-click mode change in an existing project: `python .axonloop/axonloop.py mode autonomous` (or `standard`), the select on each hub card, or the buttons on the Autonomous page. All three rewrite `environment.json` and `.claude/settings.json` together and read them back. In autonomous mode the shell hygiene guard refuses instead of asking, open questions take their recommended option, and the chat in `/hub/new` runs with full rights (`AXONLOOP_CHAT_SAFE=1` brings its prompts back).

`python .axonloop/axonloop.py recommend [--apply]` lists what to do next on your behalf: dependency clearance and unblockers first, reviews last. The runner applies the safe ones every cycle. Work that depends on a task in review is allowed to start; a task is completed only when everything it depends on is done (`review.defer: false` in `environment.json` waits for the review instead).

## Permissions editor and spend cap (0.7.21)

`python .axonloop/axonloop.py perms` shows the project, local and user settings layers and any conflict between them. `perms allow|ask|deny RULE`, `perms remove RULE`, `perms default-mode MODE`, `perms preset autonomous|standard`, `perms reset` change them; `perms force` rewrites the settings files even when the system refuses (read-only attribute, ACL, locked file) and reads them back. The same is on the dashboard **Permissions** page and on each hub card (force settings). Your rules are kept in `environment.json` (`permissions_extra`) and reapplied by every `configure`. Agents are denied the `perms` command.

To cap spend, set `runner.max_cost_usd` in `environment.json`: the runner pauses when one start has cost that much (`cost_usd` in `runner status`).

## Ecosystem, repositories and research (0.7.21)

`python .axonloop/axonloop.py ecosystem scan` detects the languages and tools in use (and which are installed), lists the direct dependencies (Cargo, npm, Composer, PyPI, Go), finds each one's source repository, and lists open unassigned "good first issue" and "help wanted" issues there (a PR check runs when `GITHUB_TOKEN` is set). `ecosystem search TEXT` tells you whether an issue or PR about TEXT already exists before you open one. `ecosystem research` searches GitHub for the closest projects to this one, ranks them (stars 25%, freshness 20%, keyword fit 45%, health 10%), reads their READMEs and lists features several of them share that this project does not describe. `ecosystem adjust --apply` allows the detected toolchains without prompts. All of it is on the dashboard **Ecosystem** page.

Only public package names and keywords from the project scope are sent (crates.io, npm, PyPI, Packagist, GitHub search). The single cache is `.axonloop/runtime/ecosystem.json` (ignored by git, capped at 60 KB); `ecosystem footprint` shows what AxonLoop leaves in the project folder.
