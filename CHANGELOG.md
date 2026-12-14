# Changelog

## 0.8.0

The first minor release since 0.7.22. It rolls up 0.7.23 to 0.7.25, which are listed below.

- **Phase 0 of the roadmap and the package restructure** (0.7.23): light-by-default process, review by risk, a regular `axonloop.*` package layout, faster hooks and automatic engine updates.
- **Autonomous env, file and command tools** (0.7.24): `envfile`, `commands`, `manifest`, a stronger `fileops`, the blocker playbook, blockers that clear themselves, and a review cap that asks instead of waiting.
- **The Environment page in the dashboard** (0.7.25).

## 0.7.25

- **An Environment page in the dashboard** (sidebar, between Ecosystem and Permissions). One screen for what 0.7.24 added to the terminal: each `.env` file (present, key count, git-ignored, missing / empty / placeholder key names, keys that need an owner value, stale Laravel config cache), the project's commands with what each still needs, the "still needed" list marked auto-fixable or owner, the speed-ups with their risk, and the blocker playbook. Names and statuses only: no `.env` value is ever sent to the page.
- **Three owner actions**, each behind the dashboard token: *Complete .env files* (adds missing keys from `.env.example`, generates `APP_KEY`, never changes a value), *Fix what can be fixed* (installs dependencies, clears a stale cache) and *Apply the safe ones* for speed-ups. A speed-up that benchmarks or changes behaviour has its own button and asks first.
- **New routes** `GET` and `POST /api/envcmds`, served by `dashboard/envview.py`. The report is read-only: it runs no command.
- Tests: `tests/test_dashboard_env.py` (no value in any response, existing values kept, a UTF-16 `.env` is reported instead of raising, bad actions refused, token required).

## 0.7.24

Autonomous file, env and command work: agents are denied `.env`, and they stall on the same few failures. These tools handle both.

- **`axonloop envfile`.** Reads and updates `.env` files without printing a value. `status` and `list` name keys (missing, empty, placeholder, needs an owner value); `sync` creates `.env` from `.env.example` or adds the keys it lacks (never changing a value, keeping comments and line endings; a Laravel `APP_KEY` is generated); `set KEY --generate|--stdin|--from-env` (a secret-looking key refuses `--value`); `need KEY --note` for a new variable; `example` writes an example with secrets blanked.
- **In autonomous mode this runs by itself** at every session start: `.env` is created or completed, kept out of git, and the session context lists what changed, placeholders, a stale config cache and `env_needs_owner_value`. Standard mode does not touch `.env`.
- **`axonloop commands`.** Finds the project's commands (Laravel, PHP, Rust, Node, Go, Python, with `.axonloop/config/commands.json` overrides), `check` says what each needs (dependencies, `.env`, a local database that is down, tools not on PATH and where they were found, disk), `fix` does the auto-fixable part, `run NAME` runs a detected command with a log and non-interactive settings, `speed` lists speed-ups with their risk and `--apply` applies the safe ones.
- **Laravel and Rust speed-ups.** Laravel: optimised autoloader, clearing a stale config cache (it freezes `env()`), SQLite-in-memory tests, parallel tests. Rust: `cargo check` as the edit loop, nextest, sccache, a faster linker, smaller debug info. Only `safe` ones are applied without being asked; `measure` and `tradeoff` ones are listed with the exact change.
- **A playbook of blockers** (`commands playbook`, `commands diagnose`). A failed command is matched against about 20 known failures (missing tool, class not found, no `APP_KEY`, database down, PHP extension missing, linker missing, cargo file lock, locked file on Windows, network, out of memory, disk full, port taken, git lock, missing credentials ...). A safe fix is applied and the command retried once; anything else gets the cause, the fix and the blocker kind to record, so the agent parks the task and continues instead of looping.
- **Blockers that clear themselves.** A `credentials` or `external` blocker whose reason names a key or a tool is lifted by autopilot once the key has a value in `.env` or the tool is installed. A reason that names nothing checkable still waits for the owner.
- **`fileops` is stronger.** `regex`, `ensure-line`, `insert-after`, `insert-before`, `toml-set`, `diff`, `batch` (checked first, then written, all or nothing) and `--dry-run`; CRLF files stay CRLF; `.env` and key files are never printed.
- **`axonloop manifest`.** `create`, `check [--within PATH]` (what changed, and what changed outside the task's files) and `compare A B [--text]` for folders or saved manifests; line-ending-only changes are reported separately.
- **The review cap no longer waits for a person.** After three failed reviews the engine opens a question itself (reopen for one more round, split, change the acceptance, cancel; the first is recommended) and the decision supervisor answers it; answering unblocks the task. After two such rounds the question is owner-only. The review protocol now says to fail only for a defect that matters (acceptance, leak, unsafe write, wrong automatic action, missing tests), to turn everything else into follow-up tasks, and to check earlier findings first when re-reviewing.
- **Docs and skills updated:** autonomy and command protocols, `docs/FEATURES.md`, the README, the agent contract, and the skills `laravel-workflow`, `rust-workflow`, `build-optimization`, `environment-setup`, `project-blocker`, `project-testing`, `project-run`, `project-commit`.

## 0.7.23

Roadmap items R-01 to R-12 and R-47 to R-49 (see [ROADMAP.md](ROADMAP.md); the research behind it is in [docs/top-10.md](docs/top-10.md)).

- **Light by default.** Process is proportional to risk and agents ask far less.
  - **Decisions.** New projects use `decisions.mode: supervisor`: the Opus decision supervisor answers questions, and the recommended option is the fallback after 10 minutes (it was `manual`, or `auto` with no supervisor). The supervisor reads the project's scope and principles first.
  - **Question budget.** `decisions.max_open_questions` (default 3): questions beyond it take their recommended option at once. Questions about money, credentials, legal or production, and any `project ask --owner-only`, are never answered for the owner and never counted.
  - **Review by risk.** `review_quorum` is now low 0, normal 1, high 2, critical 3 (it was normal 1, high 5, critical 8). A new `low` risk level needs no reviewer; a registered test is required only for `testing.test_risks` (default normal, high, critical).
  - **Finished work completes.** `recommend --apply` (and the runner each cycle) completes any task in review whose evidence, reviews, dependencies and tests already satisfy the rules.
  - **Blockers and continuation** (`auto_unblock`, `auto_continue`) are on by default.
  - **Existing projects** keep their settings. Run `python .axonloop/axonloop.py configure --light --apply` to take the new defaults.
- **The launcher is `.axonloop/axonloop.py`** (it was `fl.py`). The first command in an old project renames it, rewrites every reference (hooks, MCP entry, instructions, agents, skills, docs, shims; originals saved under `.axonloop/backups/launcher-<time>/`) and updates the hash record. `fl.py` stays as a small shim, so hooks in an open session and old habits keep working. The `perms` self-edit protection covers both names. The launcher drops its own folder from `sys.path` so it cannot shadow the package. The documentation shorthand `FL` is now `AX`.
- **The plan is a SQLite database** (`.axonloop/project/plan.db`, standard library). Every task, event and decision is a row and a transaction writes only what changed, so it no longer rewrites the whole file or needs a separate lock file; `BEGIN IMMEDIATE` is the lock and a crash cannot leave a half-written plan. An existing `plan.json` (and its event archive) is imported once and renamed `plan.json.imported`. New: `project export [--format json|md] [--out FILE]` writes a deterministic file for review and diffs.
- **Faster hooks.** The events that fire on every tool call (`PreToolUse`, `PostToolUse`, `PostToolUseFailure`, `UserPromptSubmit`, `PreCompact`) take a fast path: no plan-engine import, no pruning, schema work once, and `hook` is dispatched before the migration checks. Measured on Windows, 15 runs each: `PostToolUse` median 141 to 119 ms, `PreToolUse` 135 to 108 ms; overhead above the bare interpreter about 85 to 54 ms.
- **Version tool.** `python tools/bump_version.py` updates VERSION, pyproject, the README badge and the CHANGELOG heading together (`--check` verifies); `tests/test_version_sync.py` fails when they drift.
- **Repository.** Removed a committed runtime `state.db`, a local transcript and an empty `index.html`; `*.db`, `-wal` and `-shm` are ignored. Scripts renamed to importable names (`clean_stray.py`, `mcp_server.py`, ...). `latest-ui/` moved to `docs/design/`. New `tools/`, `ROADMAP.md`, `docs/top-10.md`. The `axonloop` sh shim is tracked again.
- **Tests.** New `test_planstore.py`, `test_light_defaults.py`, `test_version_sync.py` and launcher-migration tests. The slow install, runner, update and hub tests (`AXONLOOP_FULL_TESTS=1`, which CI sets) were failing on the 0.7.22 commit and had never run locally; see Phase 0 R-06 in the roadmap.
- **Real package imports (R-09).** `axonloop.core`, `axonloop.scripts`, `axonloop.dashboard` and `axonloop.integrations` are regular packages and every module imports its neighbours by full name (`from axonloop.core.task_manager import read`). The 60-odd `sys.path` edits and the bare imports are gone; `cli.py` no longer adds folders to the path. Where the same module name existed in `scripts/` and `core/` (`autonomy`, `autopilot`, `perms`, `mcp_server`, `setup_agent`), `scripts/` holds the command and `core/` the library. `dashboard/hub.py` still starts when run as a file.
- **Update flow keeps the engine it can roll back to.** The automatic update installs with `setup --keep-current --prune`, so the engine a project is pinned to and the rollback target stay for 14 days even though a plain `setup` keeps only one engine; the rollback target is also kept in single-engine mode. The full-mode run is now free of `ResourceWarning` and tar deprecation warnings (the detached hub started by `hub restart` keeps its process handle). Pruning an old engine with a read-only file (Windows) used to raise and make the whole setup fail, so a good new version was marked rejected; it now clears the flag and retries, and keeps the engine with a reason if it still cannot remove it. Before this, an automatic update deleted the engine it was leaving, and rollback and the busy check failed ("plan could not be read").
- **Supervisor brief (R-49).** `autopilot brief` gives the decision supervisor the project's scope, constraints, acceptance and assumptions, `docs/PRINCIPLES.md` when present, each open question and the earlier decisions on the same topic. A supervisor decision whose text names its intent is marked `intent_cited` (advisory, never blocks).
- **CI quality gates (R-08).** A `lint` job runs `ruff check` (syntax errors, undefined names, unused imports, redefinitions; blocks), a `mypy` step (advisory) and a `coverage` job (report). All three are CI-only tools; the engine stays dependency-free. Fixed 53 unused imports.
- **Hook latency, stage 2 (R-11).** Measured on this Windows machine, 15 runs each, `PostToolUse` median: 330 ms to 111 ms from one fix and to 89-94 ms with the rest, against an interpreter floor of 55-65 ms (overhead above the floor 56 to 27 ms; the 0.7.22 overhead was about 85 ms). The big one: the telemetry database committed with `synchronous=NORMAL`, which on a project drive cost 20-160 ms per call (checkpoint fsync when the process exits) against about 2 ms with `OFF`; telemetry is disposable, so it no longer fsyncs (the plan database keeps its durable settings). Then `hook lifecycle` has a minimal entry (`axonloop/hookfast.py`, used by the launcher and `__main__.py`) that does not import the CLI, and the shipped profiles register the lifecycle hook before a tool call only for `Agent|Task` (it was every tool; the call after it records the rest). Crash policy: both hooks are advisory and never break a session. `lifecycle` swallows every error and never exits 2; `bash-guard` returns 0 (allow) on malformed input, as before, and keeps the normal path. A launcher on an older engine falls back to the normal path. `tests/test_hook_fast.py`.
- **Readable dashboard server (R-10).** `dashboard/server.py` is formatted (four lines over 140 characters remain, was seventeen over 200), `build_state` is split into `_plan_section` and `_runtime_section`, and `do_GET` is a table of route families (`GET_070`, `GET_BASE`) with small handlers for identity, the event stream and JSON routes. Responses are unchanged.
- **Tests grouped by feature (R-08).** `test_v061.py` and the other release-named files are now `test_dashboard_live_and_mcp.py`, `test_global_engine.py`, `test_setup_gate.py` and so on. Two `ResourceWarning`s fixed (an unclosed pipe in the workspace chat pump, which was a real leak, and tests that did not wait for a killed process).
- **The repo's own plan (R-12).** The profile is AxonLoop, not ForgeLoop; the roadmap's open items are plan tasks; FL-061 passed an independent review, FL-062 failed one (its acceptance needs the owner) and is blocked as an owner decision.
- **Green full-mode CI (R-06).** The 12 failing slow tests were four causes: a bare import in the busy check, the single-engine prune deleting pinned engines, test homes outside the `axonloop-tests-` naming (setup-gate bypass and hub guards), and `hub restart` refusing any test home. The hub guard now protects only the default port 8765. A default local run prints how many slow tests it skipped, so a green local run is not mistaken for green CI.

## 0.7.22

- **ForgeLoop is now AxonLoop.** Everything else stays the same. The project folder is `.axonloop/`, the launcher `.axonloop/fl.py`, the shim `axonloop.cmd`, the machine folder `~/.axonloop`, the command `axonloop`, the Python package `axonloop` (PyPI `axonloop`), the environment variables `AXONLOOP_*`, the MCP server `axonloop`, the skills `axonloop-setup` and `axonloop-audit`. New logo and icon (a neuron node inside the loop arrow). Older entries below keep the old name, because that is what those versions were called.
- **Nothing to redo.** The first command in an old project (`axonloop ...` or `python .axonloop/fl.py ...`) moves it: `.axonloop/` becomes `.axonloop/`, the launcher, shim, hooks, MCP entry, `.gitignore` and the docs are renamed, and every rewritten text file is saved under `.axonloop/backups/rename-<time>/`. The plan and other project data files are moved, never edited. A running runner must be stopped first (the command says so). `axonloop setup` moves `~/.axonloop` to `~/.axonloop`, replaces the old PATH entry, and leaves a small `axonloop` command and a hand-over stub engine so old launchers and habits keep working. The old `AXONLOOP_*` variables are still read.
- **GitHub:** the repository is `rahee554/AxonLoop`. **Not done by this release:** publishing the PyPI project `axonloop` (trusted publishing must be set up for the new name).
## 0.7.21

- **Permissions editor.** `perms` shows every Claude settings layer (project, local, user), adds or removes rules (`perms allow|ask|deny|remove RULE`), sets the default mode, applies presets (`perms preset autonomous|standard`) and forces the files to change (`perms force`). Your rules live in `environment.json` (`permissions_extra`) and are applied again on every `configure`, so an update or mode switch never drops them. Agents are denied the command, so a session cannot widen its own rights.
- **Force write.** A settings file the system refuses to write (read-only attribute, ACL, locked or replaced file) is unlocked and rewritten (replace, clear attribute, in place, move aside, Windows `icacls`), then read back. A `settings.local.json` that overrides the project's mode is made to agree.
- **Visual permissions page.** Dashboard page **Permissions**: presets, add or remove a rule, default mode, a table of the three settings layers with conflict warnings, and a Force settings button (`GET/POST /api/perms`). The hub project card has force settings and permissions links.
- **Ecosystem.** `ecosystem scan` detects languages and installed tools, lists direct dependencies, finds each one's source repository and the open "good first issue" / "help wanted" issues there. `ecosystem search TEXT` checks whether an issue or PR already exists. `ecosystem research` finds and ranks the closest open source projects, reads their READMEs and suggests features this project lacks. `ecosystem adjust --apply` allows the detected toolchains. New dashboard **Ecosystem** page. One capped cache file under `.axonloop/runtime`, nothing in the project folder; only public package names and scope keywords are sent.
- **Spend cap.** `runner.max_cost_usd` in `environment.json` pauses the runner when one start has cost that much; the runner state shows `cost_usd` and `cost_this_run_usd`.
## 0.7.20

- **Failed reviews no longer loop.** A task whose review fails goes back to planned for rework instead of sitting in review, where the runner kept "reviewing" it. After 3 failed rounds it is blocked for the owner (`owner-decision`). New `project heal` sends tasks already stuck that way back, and the runner runs it before every cycle.
- **Work comes first.** An open project setup no longer blocks a project whose plan already has done, running or review tasks. The runner prompt puts building and verifying tasks first.
- **Agents stop asking questions that nobody answers.** `AskUserQuestion` is denied in autonomous mode and the agent contract says a refused write is retried through `fileops`, not repeated.
- **Mode switch in the UI is applied for real.** The Autonomous page has Switch to autonomous / standard buttons (`POST /api/mode`). They rewrite `environment.json` and `.claude/settings.json` together (`configure --full` or `--mode standard --bypass off`) and read the result back.
- **Full autonomy by default.** A new install grants every permission, sets autonomous mode and writes `permissions.defaultMode: bypassPermissions`, so no prompt can stall a project. The deny list (force push, push to main, secrets, publish) still applies. `install --standard` keeps the prompts; `configure --full` / `--bypass on|off` do it on an existing project. Hub "Start agent" now defaults to full autonomy.
- **Setup agent.** `setup-agent [DIR]` (and the hub's Add project with setup) runs a separate Claude Code CLI session with every permission and all sub-agents. It decides which agents and skills the project needs before copying them (`install --minimal --agents ... --skills ...`), merges them into the agents the project already has, tailors them, builds custom agents, and finishes the setup steps.
- **Install keeps your agents.** A project's own agent, skill or `CLAUDE.md` that differs from the catalog is no longer a conflict that stops the install, and is never replaced or removed. AxonLoop's version is staged in `.axonloop/merge/` for the setup agent to merge in.
- **Setup steps can be skipped when not needed.** `project-setup skip STEP "why"` for research, environment, agents and skills; the step then passes.
- **Reviews are due last.** A task whose dependency is in review can start now; `complete` still needs every dependency done. The review-backlog claim limit is off by default. Set `review.defer: false` in `environment.json` to wait for reviews again.
- **Recommender.** `recommend [--apply]` and the new `recommender` agent: dependency clearance and unblockers first (answer a question with its recommended option, unblock a cleared task, recover a stale lease, send a failed review back), the open task that frees the most work first, reviews last. The runner applies the safe ones every cycle. Full autonomy now also turns on automatic decisions, unblocking and continuing.
- **One-click mode.** `fl.py mode autonomous|standard`, a mode select on each hub card (`POST /hub/mode`), and the Autonomous page buttons. In an autonomous project the shell hygiene guard no longer asks.
- **`/hub/new` has full rights.** Its chat runs Claude with `bypassPermissions`, and the permission bridge allows every tool instead of denying all but questions (`AXONLOOP_CHAT_SAFE=1` restores the old behaviour).
- **The `axonloop` menu is a control panel.** It shows the current project, lets you pick another (`p`), and adds recommend, mode, runner start/stop, setup agent, doctor, configure, clean (housekeeping: stray files and old logs per the maintenance policy), clean-stray preview/delete and update. Project commands run outside a project now explain what to do instead of crashing (the `clean` crash from the home folder).
- **`fileops`** edits project files through Python (read, write, replace, json-set, move, delete) when an agent's own Edit tool is refused. It stays inside the project, never touches `.git`, and backs up what it changes.

## 0.7.19

- **Working agents are visible on the hub.** A Claude Code session that is working now (for example a VS Code session) shows on its project card with its subagents and what they are doing. Before, the hub listed only subagents, so a session without them was invisible.
- **Tests on the hub:** each card shows how many tests are registered, the last recorded run, whether a run is going, and a Run tests button.
- The summary each project publishes to the hub now carries `working` and `tests`, so the hub gets them without loading each project in full.

## 0.7.18

- **Main agent settings:** each project has a main agent (the runner that starts and supervises the work). Its model and thinking effort can be set from the hub card: model `haiku`, `sonnet` or `opus`, effort `low`, `medium` or `high`. The defaults are Haiku and low. Effort is passed to Claude Code as `--effort`. Changes apply the next time the runner starts.
- **Settings API:** `runner_effort` is added to `settings` (`GET`, and `POST` with the project token).
- **Single install:** the engine, the hub and its project workers all live in the one global install (`~/.axonloop`). A project keeps only its own data in `.axonloop/` and a small launcher that runs the global engine.

## 0.7.17

- **Only agents that are really working count as active.** An agent that was cut off without a stop event (its session crashed or was closed) used to stay "No recent signal" forever and count as active, for example "72 active" and an interactive session from 10 hours ago showing 19 running. Such an agent now shows as interrupted, in History, once it has been silent for an hour or its session is no longer running. This applies to the Agents page, the counts and the hub.

## 0.7.16

- **The hub behaves as one app.** It loads every registered project itself, so there is no Start dashboard server button and no Online counter any more. The small per-project workers it runs, which keep each project's plan, locks and agents separate, belong to the hub and stop with it.

## 0.7.15

- **Add projects from the hub.** **+ Add project** takes a folder path, installs AxonLoop there if it is missing (`install DIR --apply`) and registers it. If you choose, a setup agent then runs /project-setup unattended. It all runs as a job with a live log.
- **Projects found in Claude Code sessions.** The Add dialog lists the folders you have used Claude Code in, read from `~/.claude/projects/*/*.jsonl`. Temp, AppData and scratch folders and already-registered projects are left out. Each folder shows whether AxonLoop is installed and when you last used it, with a one-click Add or Install + add.
- **Start agents from the hub, no editor needed.** **Start agent** on each project card runs a headless Claude Code agent in that project with your prompt. Quick prompts are Analyze, Audit, Docs and Run plan. There are three permission levels: edit files and run safe commands (default), plan only, or full autonomy. The agent's messages, tool calls, report and cost stream into the job log, and it can be stopped.
- **`setup` no longer fails intermittently on Windows** (WinError 145) when it reinstalls the version the hub is running from. The old copy is moved aside before it is deleted.
- New local-only endpoints: `GET /hub/discover`, `POST /hub/add` and `POST /hub/agent`. Each requires the `X-AxonLoop` header and a loopback client. The Jobs panel now covers updates, agents and new projects.

## 0.7.14

- **Hub restart stops the right process:** a hub that does not report its pid is found through the process listening on the port, not through an older `hub.json` entry. Its child project servers are stopped with it (`taskkill /T`).
- **The updater agent ends when its update is done.** Hub update agents run with `AXONLOOP_UPDATER=1`, so an autonomous project's Stop hook no longer pushes them on into plan work. Their prompt also tells them to add tasks to the plan instead of claiming them.

## 0.7.13

- **One hub, one engine.** `dashboard` or `hub` run from any project, or from outside any project, opens the single hub at http://127.0.0.1:8765/ on the global current engine.
  - A hub running an older engine is replaced, never duplicated.
  - The project launcher (`fl.py`) sends `dashboard` to the global engine whatever the project pins.
  - The hub starts every project server on its own engine and restarts any server still on another one. A project no longer runs its own copy.
- **All projects link:** every project dashboard opened through the hub has an All projects link in the top bar, which goes back to the hub home. The project switcher still moves between projects.
- **Old engines are deleted.**
  - `axonloop setup` keeps only the current engine, the one just installed and the one running. Use `--prune` for the old behaviour (also keep pinned and rollback engines) or `--keep-old` to delete nothing.
  - `update apply` deletes the engine the project moved off.
  - A project pinned to a deleted version runs the newest installed engine until it is updated, which the launcher already did.

## 0.7.12

- **Hub update jobs can no longer hang.** A watchdog stops a step after 10 minutes without output (`AXONLOOP_UPDATE_IDLE` changes this) or when it passes its time limit: 1 hour for the agent, 15 minutes for apply. It ends the whole process tree and records why in the log.
- **The verify step reports the setup gate clearly:** complete; grandfathered with N of 11 steps meeting the standard (run /axonloop-audit for the rest); or in progress, which blocks work.

## 0.7.11

- **Updates from the hub run as jobs.** Update and Full update on http://127.0.0.1:8765/ start one background job per project, so several projects update at once.
  - Each job has five named steps: apply the update, repair setup and CLAUDE.md, doctor check, updater agent, verify.
  - The updater agent is a separate headless Claude Code session in that project. It follows skill /project-update: it merges staged files, adapts CLAUDE.md, AGENTS.md, agents, skills and docs to the changelog, fixes open setup steps, and adds missing work through `project import`. It runs with `acceptEdits` and a fixed tool list, and announces each step with a `STEP:` line.
  - A live log window shows the steps with their state, duration and a summary, plus every command's output and the agent's activity: messages, tool calls, and the final report and cost. Jobs can be stopped.
  - Logs and job files are kept in `.axonloop/runtime/update/hub-jobs/` and survive a hub restart.
  - The **updater agent** checkbox turns the agent step off.
  - New endpoints: `GET /hub/job?key=` and `POST /hub/job/stop`.
- **Hub redesign:**
  - Stats now include Updating and Agents working.
  - New panels: an Updates panel with a progress bar for each job, and an Agents working now panel covering every project.
  - Project cards show a live dot, version drift, task progress, update progress, runner Start and Stop, the agents working in the project, and actions.
  - The page works in light and dark themes and on phones.

## 0.7.10

- **Hub cards:** agents that are interrupted, failed or cancelled are no longer counted as running.

## 0.7.9

- **Hub cards:** each online project shows its runner state with Start runner and Stop runner buttons, the agents running now (with tool and model), the number of ready tasks and open questions, and an action menu that runs any dashboard action and shows its output. An offline project has a Start dashboard server button.
- **Fixes:**
  - The Actions page failed to render because it passed styles as strings. Fixed, along with the same bug in the autopilot settings.
  - The runner chat jumped to the top on every live update. It now stays at the bottom, or where you scrolled to.
  - A test or temporary `AXONLOOP_HOME` can no longer restart the owner's real hub on port 8765. `AXONLOOP_NO_HUB_RESTART` now also stops `update` and `setup` from restarting it.

## 0.7.8

- **Hub home page:** http://127.0.0.1:8765/ now lists every registered project instead of opening the first one. It shows the global engine and installed versions, and for each project its pinned version (outdated ones are marked), whether it is online, setup state, mode and task progress. Each project has Open, Update and Full update buttons, and the page has Update all outdated and Full update all. Updates run in the background through each project's own launcher (`POST /hub/update`, local browser only), and the result of each one is shown.

## 0.7.7

- **Updates from the UI:** the Actions page has an Update project button (`update apply` and `project-setup fix`), a Full update button (`--full`, with backups), and Update and adapt, which asks the agent to run the project-update skill. The dashboard restarts on the new version afterwards. Reload the page.

## 0.7.6

- **Dashboard Actions page:** one-click buttons grouped into four sets.
  - Analyze: project, plan (validate, audit and health), critical path, next work, resources, blockers.
  - Setup: setup status and fix, doctor, repair hooks, environment.
  - Maintain: update check, autopilot, maintenance, stray files, lessons summary and distill.
  - Ask the agent: audit, plan review, docs, and skill scouting, each queued to the runner chat.
- **Actions API:** `POST /api/actions/run` runs only actions from the whitelist, shows the output of each step, and logs an `owner-action` event. The hub allows 400 seconds for action requests.
- **Updating every project:** every project is recorded in the global registry, `~/.axonloop/projects.json`, when it is installed, updated or opened.
  - `axonloop update all` runs `update apply` inside each registered project and reports the result for each one.
  - `axonloop update <cmd> --project PATH` runs any update command inside the project at PATH, from any folder.
- **The analyzer and updater work on the plan:** project-analyze and project-update can claim and run ready tasks. When they find work the plan is missing, they search for it first and then add it with `project import`, supersede outdated tasks, and record why with `project decision`. They never edit `plan.json` directly.
- **Full update:** `update apply --full` (also works with `update all --full`) replaces managed files the project edited and deletes the files the engine no longer ships. It backs up every replaced or deleted file first, under `.axonloop/runtime/update/backup/<time>/`. The project-update skill tells the agent to re-tailor those files from the backup and run `project-setup fix`.

## 0.7.5

- **Project docs:** project-architect now writes `docs/ARCHITECTURE.md`, `docs/FILESTRUCTURE.md` (every folder and key file with its purpose), `docs/LOGIC.md` (core flows as steps plus diagrams, rules, states, errors, concurrency), ADRs and `BEST-PRACTICES.md`. project-docs writes an easy-language `docs/GUIDE.md` for users (features, install, first steps, everyday tasks, configuration, troubleshooting, FAQ, glossary) and a README that links every doc. Templates are in `.claude/skills/project-docs/templates/` (`GUIDE.md`, `LOGIC.md`, `FILESTRUCTURE.md`, `README.md`).
- **Setup gate:** the architecture step now checks the whole doc set: each file exists with real content, ARCHITECTURE and LOGIC contain mermaid diagrams, no template placeholder is left, and the README links GUIDE. An existing `docs/STRUCTURE.md` counts as the file-structure doc.
- **Dashboard restarts on upgrade:**
  - `axonloop setup` restarts a running hub (port 8765) that is older than the newly installed engine, on the same port, host and project. A hub from before 0.7.5 is found through the listening port.
  - The hub also watches `engines/current.txt` and restarts itself when an automatic update installs a newer engine.
  - `update apply` stops the project's own dashboard server, and the hub starts it again on the new pin the next time the project is opened.
  - `/api/identity` reports `engine`, plus `pid` and `root` to local callers. The hub records itself in `~/.axonloop/hub.json`. Opt out with `AXONLOOP_NO_HUB_RESTART=1`.
- **Keeping docs current:** project-run makes each feature task update the docs it affects (GUIDE, LOGIC, FILESTRUCTURE, API, CHANGELOG) or file a follow-up, and reviewers fail undocumented user-visible changes. Projects receive the skills and templates through `update apply`.

## 0.7.4

- **Autopilot decisions:** `decisions.mode` is `manual` (default), `auto` or `supervisor`.
  - `auto` answers an open question with its recommended option after `auto_after_minutes`.
  - `supervisor` hands every open question to the new **decision-supervisor** agent (Opus). It weighs the requirements, ADRs, research and risk, answers with `--by supervisor` and a rationale, and escalates money, credentials, legal and production questions to the owner. A question still open after `supervisor_timeout_minutes` falls back to its recommended option.
  - In supervisor mode `answer next` lists `"do": "decide"` items, and the runner tells the coordinator to launch the supervisor before continuing.
- **Auto-unblock and auto-continue:** `blockers.auto_unblock` unblocks a task as soon as every blocker is cleared: its fix task is done, its dependencies are done, or the question it waited on is answered. Credentials and external blockers always stay with the owner. `blockers.auto_continue` restarts the runner in autonomous mode, once setup is complete, whenever autopilot frees work.
- **Where it runs:** autopilot runs on the session hooks, before every runner cycle and every minute while the dashboard is open. It changes the plan only through `fl.py project answer|unblock`, and logs to `logs/autopilot.log` and `runtime/autopilot.json`.
- **Dashboard:** **Owner decisions** has an Autopilot card (mode, delay or timeout, auto-unblock, Run now). **Blockers** has auto-unblock and auto-continue toggles. `POST /api/autopilot` saves the settings and runs one pass, and `/api/state` includes `autopilot`.
- **CLI and skill:** `fl.py autopilot [status|run|questions|set ...]` and skill `project-decide`. New `environment.json` keys `decisions` and `blockers` default to off. Projects receive the agent and skill through `update apply`.

## 0.7.3

- **Setup gate:** every project now goes through `fl.py project-setup`, 11 ordered and verified steps: toolchain, register, instructions, requirements, research, environment, agents, skills, architecture, plan, lessons. `project claim` and `runner start` are refused until `project-setup complete` passes, and a step cannot be recorded while an earlier one is open. Research evidence needs real source URLs. Agents and skills only pass when at least one is project-specific or edited (plain catalog copies fail). Lessons need at least one entry from this setup.
- **New skills:** `project-setup` (the mandatory procedure), `project-analyze` (requirements and reference analysis), `project-agents` (design and tailor the agent team), `project-update` (update and adapt), `axonloop-audit` (analyse and repair an existing install). `project-onboard` now points to `project-setup`. Projects receive them through `update apply`. Update `AGENTS.md` and `CLAUDE.md` to start with `fl.py project-setup status`.
- **Root CLAUDE.md:** install and `update apply` write a marked AxonLoop section into the root `CLAUDE.md`, creating the file if needed. Existing content is kept.
- **Registration:** install, `update apply` and the session-start hook register the project in `~/.axonloop/projects.json`, so the dashboard hub lists it without the dashboard having been started first. New `fl.py projects register [DIR]` and `fl.py projects scan DIR...` (registers every AxonLoop project under a folder).
- **Windows Python:** the launchers (`axonloop.cmd`, the global `bin/axonloop.cmd`) test that `python` really runs instead of trusting `where python`, because the Microsoft Store stub exists but does not run. The global shim uses the interpreter that ran `setup`. `configure` writes hooks, and install writes `.mcp.json`, with the real interpreter path when `python` is the stub. Run `fl.py configure --apply` and `fl.py project-setup fix` in existing projects.
- **Gate integrity:** `complete` seals `setup.json` with a hash, so a hand-edited `completed_at` is refused. `installed.json` carries a `setup_gate` marker, so a deleted `setup.json` blocks work instead of removing the gate. `AXONLOOP_SETUP_GATE=off` is honoured only under a test `AXONLOOP_HOME`. Recording evidence after completion never re-blocks running work.
- **Existing projects:** a project already in progress (onboarded or with tasks) when it gets the gate is **grandfathered**. It is not blocked, and the session hook asks for `/axonloop-audit`. `project-setup init --restart` reopens every step.
- **Gate checks:** library stack agents count as catalog copies. Research needs 2 distinct real URLs (not example or localhost). An owner-only tool passes the environment step when the evidence says `owner-provisioned: <tool> - <why>`. Lessons count deduplicated re-adds. Toolchain flags hooks or `.mcp.json` that point to a missing interpreter.
- **Stack agents:** install now copies `rust-engineer`, `go-engineer` and `laravel-engineer` from the agent library for matching projects. `projects scan` skips the engine repo and temp folders. The global `axonloop.cmd` now passes on the command's exit code; before, a failing command reported success.
- **Session start:** while setup is open, the hook names the next step, what is missing and the exact commands.

## 0.7.2

- **Superseding a claimed task:** `project supersede OLD NEW --reason "why"` cancels OLD even while it is claimed, releases its lease, and moves its dependents to NEW. A late submit from OLD's lease is refused. Projects that renamed or split work by re-creating tasks can now finish the swap without asking the agent to release it.
- **Follow-ups:** `project followup ID "note"` turns a non-blocking review note into a planned task (`ID-F1`), so it is not lost.
- **Test lock:** only one `quality run` executes at a time across agents. A second run is refused with the holder's name. `quality run ID --background` starts a long run detached; `quality status` shows `running_test`; `quality stop` ends only the run AxonLoop recorded.
- **Review evidence:** a review needs a file:line reference or raw run output (exit code or test counts). A bare verdict is refused.
- **Clearer error:** "Test predates task claim" now says to claim, run `quality run`, then complete.
- **Protocols:** `docs/protocols/review.md` and `testing.md` cover read-only reviewers, one test runner, background runs, follow-ups and not stopping other agents' processes. Projects receive these through the update adapter.
- **Runner chat:** the chat follows the newest message as text arrives, and stays at the bottom unless the owner scrolls up to read earlier messages.
- **Install and trust:** install no longer rewrites the owner's real `~/.claude.json` from tests, and a locked config is reported as a trust problem with the fix, instead of crashing the install.
- **Test suite:** the default run is fast unit tests (about 10 seconds). The slow end-to-end tests (install, runner, dashboard, update, hub) run only with `AXONLOOP_FULL_TESTS=1`.

## 0.7.1

- **CI:** the offline `pip install` test now installs `setuptools` and `wheel` before running. Windows 3.10 failed with `invalid command 'bdist_wheel'`. The test skips with a clear reason when `wheel` is missing, instead of failing.

## 0.7.0

- **Owner decisions:** every open question has an **Accept recommendation** button, and `fl.py project answer ID --recommended` records the recommended option without anyone picking it. The dashboard API accepts `recommended: true`. A question can only be answered once. Answered questions leave the open list at once and move into the history section; the decision is logged.
- **Tests:** the suite no longer starts the background update check in test projects (`AXONLOOP_NO_AUTO_UPDATE=1`), which had kept temp folders locked on Windows. The dashboard test helpers stop the whole server tree. New `tests/test_owner_answer.py` covers answering through the dashboard API.
- **Concurrency:** the plan allows 5 agents at a time (haiku 2, sonnet 2, opus 1), and the same limit is written to Claude's settings.
- **Docs:** `docs/SCREENSHOTS.md` (dashboard pages), README links to it, and the release notes for 0.6.10 remain below.

## 0.6.10

- **Automatic updates (FL-066):** `update auto-run` checks the recorded repo once a day and installs new engines side by side. Patch releases re-pin a project on its own, at a safe moment, with `previous` kept for rollback. Minor and major releases show as "available" until you run `update apply`. Off switches: `update.auto`, `AXONLOOP_NO_AUTO_UPDATE=1`, `CI`. Fixes the update check that read the wrong `source.json`.
- **Hub access:** this computer never needs the token. Other machines need the token from the hub, and the dashboard's switcher has "Share access with another machine" to show the LAN links (loopback only).
- **Pip install from git (FL-061):** `pip install .` from a clone or `pip install git+<repo>`, then `axonloop setup`. A test installs into a clean venv.
- **Tests:** dashboard test helpers now stop the whole server process tree, so Windows no longer keeps temp folders locked.
- **Project:** MIT license (`LICENSE`), README badges, MCP and control section, author details.

## 0.6.9

- **Hub shows engine versions:** the project switcher shows each project's pinned engine and the engine its server runs (`pin 0.6.7 · engine 0.6.8` when they differ, `0.5 legacy` for old servers). `/api/identity` reports `engine`. The hub now always starts a 0.6 project through its own `.axonloop/fl.py`, so its pin is honored even when the hub runs inside that project.
- **`axonloop setup --prune`:** removes installed engines that no registered project pins. Pinned, current, just-installed and running versions are always kept; output lists `pruned` and `kept` with reasons.
- **Linux launcher:** the `axonloop` sh shim is executable in git again, and CI runs `./axonloop setup`, a project install and `fl.py status` on Ubuntu.

## 0.6.8

- **Keep every slot full:** the runner prompt tells the coordinator to launch sub-agents in parallel and refill from `answer next` as each finishes, instead of waiting for a whole batch.

## 0.6.7

- **Network hub:** `fl.py hub --host 0.0.0.0 [--port N]` serves the dashboard on the LAN. Any non-loopback host requires a token on every request: the `?token=` link sets an HttpOnly cookie, or send `Authorization: Bearer`. The token is created once in `~/.axonloop/hub-token`, and the LAN URLs are printed at start.
- **Fix:** `fl.py hub --help` / `dashboard --help` print help instead of starting a server.

## 0.6.6

- **`runner start --bypass on|off`:** an owner opt-in, saved as `runner.bypass_permissions` in environment.json. Unattended Claude runs use `--permission-mode bypassPermissions`, and Codex runs `--dangerously-bypass-approvals-and-sandbox`. Deny rules and hooks still apply.

## 0.6.5

- **Self-unblocking work:** a refused claim returns `next_action` (review cap: the review tasks, oldest first; quota/file conflict: the running tasks; deps: the dependency tasks). `fl.py answer next` / MCP `next_work` give one prioritized queue (reviews, stale recovery, self-fixable blockers, ready tasks by critical path) with reasons and a parallel batch size within quotas.
- **Autonomy rules:** in autonomous mode agents never ask about plan matters. Over the review cap they run one reviewer per review task, which reruns the tests and then completes or reopens it. "Launch N" fills N agents from the queue. Owners are asked only about protected actions, and work continues meanwhile.
- **`project.py list --status --limit --brief --owner`.**
- **Docs:** `docs/FEATURES.md` (every feature: agent command, MCP tool, dashboard page, data location) and `docs/MCP.md` (registration, verification, tool table, troubleshooting). The repo registers its own MCP server in `.mcp.json`.

## 0.6.4

- **Task-based agent names:** sub-agents are named `<TASK-ID> <3-5 word title>`, never "Work AxonLoop task". The worker-<model>-<effort> agents are replaced by role names: implementer-quick and implementer (Sonnet) and implementer-deep (Opus). `update` deletes unedited old workers and archives edited ones. The dashboard shows `<ID> <title>` for generic labels.

## 0.6.3

- **Setup guide:** `docs/INSTALL.md` (also shipped to projects as `.axonloop/docs/protocols/install.md`): global setup on Windows, Linux and macOS, adding a project, migrating, and a symptom-to-fix troubleshooting table, with the expected output of every command.
- **axonloop-setup skill:** agents self-heal by following the guide. The catalog AGENTS.md says what to do when the engine is missing, and the README points to the guide and lists what is global and what is per project.
- **`doctor` prints the exact fix** for every problem, and checks the engine pin, the MCP registration, PATH and folder trust.
- **`setup --path`** adds `~/.axonloop/bin` to your user PATH (Windows: user-level registry only); without it, setup prints how.
- **Launcher:** a project pinned to an older version of the same major finds the newest installed engine (same major.minor first) and is told to run `update apply`. With no engine it says "no engine found" and names `axonloop setup` and `fl.py vendor`.

## 0.6.2

- **Learning loop:** `fl.py learn` with a required category (workflow, owner-style, project, structure, errors, testing, performance, tooling), `summary` (cached per-category lines, counts and trend), per-category `distill`, `confirm`/`refute`/`delete`. Failed tests, resolved blockers and owner answers or decisions are captured automatically; maintenance prunes expired lessons.
- **Lessons page** in the dashboard: category summary cards, filter chips, confirm/refute/delete and add, live over the WebSocket. MCP: `learn_add`, `learn_list`, `learn_summary`, `learn_distill`.
- **Skills and docs:** project-architect, project-ponytail, project-docs and project-skill-scout; design and skills protocols; `docs/COVERAGE.md`; README refresh. The lean-engineering and readme-maintenance skills are replaced.

## 0.6.1

- **Live updates over WebSocket:** `/api/ws` (RFC 6455, standard library): a full snapshot on connect, then small deltas with a sequence number; reconnect with `?since=SEQ&epoch=E` to replay what was missed. The hub proxies `/p/<key>/api/ws`. The UI reconnects with backoff, falls back to SSE after three failures, and shows a live/offline dot that says which transport is in use.
- **MCP server:** `axonloop mcp` (stdio JSON-RPC): plan (plan_goal, split_task, estimate, critical_path, forecast), organize (prioritize, merge_duplicates, rephase, assign, review_backlog), fix (triage_findings, resolve_blockers, recover_stale, doctor_fix), analyze (health, risks, bottlenecks, velocity, drift, report), search (plan, docs, code; `rg` or a Python walk), research_note, runner, ask/answer, task_start/task_finish. Writes run the same `project`, `findings` and `runner` commands as `fl.py`. Registered in `.mcp.json` and approved in settings by install, update and configure.
- **New plan commands:** `project split`, `merge`, `rephase`, `assign`, `priorities`.
- **Dashboard:** Status page (MCP registration and live probe, Claude Code, Codex, engine, update, runner), "Startable now" with a Start button per task and Start next (runner focus), Tests page (run the configured `testing.command`, keep runs, read output), Logs page (runner, maintenance, hooks; tail and filter).
- Hooks and maintenance write `logs/hooks.log` and `logs/maintenance.log`.
## 0.6.0

- **Global engine:** the engine is the `axonloop` package in `src/`. `axonloop.cmd setup` installs it to `~/.axonloop/engines/<version>/`, side by side with other versions, and writes `~/.axonloop/bin/axonloop`.
- **Projects hold only what they need:**
  - `.axonloop/fl.py` (a 30-line launcher), `VERSION` (the pin), config, plan, protocol docs and input examples;
  - `AGENTS.md`, `.claude/` and `axonloop.cmd`.
  - No engine code is copied, unless you pass `install --vendored` or run `fl.py vendor` (for CI and cloud agents).
- **Launcher:** it prefers the vendored engine, then the pinned engine, then the newest engine with the same major.minor (with a warning), then an importable package. Otherwise it prints a hint to run `setup`.
- **One CLI:** `python .axonloop/fl.py <command>` (`python -m axonloop` from the repo). Every `python .axonloop/scripts/X.py` is now `python .axonloop/fl.py X`. Claude hooks are `fl.py hook lifecycle|bash-guard`.
- **`update`:**
  - `update apply [--to VERSION] [--dry-run]` re-pins `VERSION` and refreshes only the managed files the project has not edited. The newer engine runs its own update.
  - `update apply --mode global` migrates a 0.5 project:
    - removes unedited engine folders from `.axonloop/` and archives edited ones to `.axonloop/archive/legacy-engine-<ts>/`;
    - rewrites old command paths in edited instruction files;
    - regenerates the settings hooks;
    - keeps the plan, config, docs and your agents.
- **Update check:** the daily check compares the pinned version with the newest installed engine and the source repo.
- **Repo:**
  - tests moved to `tests/` (33, including launcher, vendor and 0.5-migration tests built from the 0.5.1 tree);
  - `pyproject.toml` added;
  - maintainer `AGENTS.md`, `CLAUDE.md` and `.claude/` added;
  - AxonLoop manages its own development from a local, ignored `.axonloop/`.

**Migrating a 0.5 project:**
1. Stop its dashboard and runner.
2. In this repo, run `axonloop.cmd setup`.
3. In the project, run `~/.axonloop/bin/axonloop update apply --mode global --dry-run`. Review the output, then run it again without `--dry-run`.
4. Run `python .axonloop/fl.py doctor`.

## 0.5.1

- Runner: "Start working" on the dashboard, or `runner.py start`, runs the project unattended. A supervisor launches headless Claude Code or Codex sessions while ready or review work remains, pauses when there is no progress, and shows a live log. It can focus on chosen tasks.
- Action center on Overview: whether work is running and why not, what needs the owner, what is next, and start, stop and resolve buttons. New Blockers page, where owner decisions are resolved and recorded from the UI.
- Owner decisions: agents record questions with options and a recommendation (`project.py ask`). The owner answers on the new Owner decisions page. Answers are stored as owner decisions linked to the question and tasks, and unblock those tasks. Decisions carry who made them and the linked tasks.
- Responsive layout for every page; large plans render quickly.
- Autonomous page (run status, start and stop, live log, needs-you, next-up), a one-line run strip on Overview, and a compact agent hierarchy graph (session → agents → nested sub-agents, with labels, model tiers and durations).
- Runner fixes: refuses to start in a folder Claude Code has not trusted (exact path match), and runs with project settings only, so personal user-level hooks that wait for a person cannot stall unattended sessions.
- Telemetry: sub-agents record their parent, label and type; sessions record their kind and go idle after 10 min of silence. Live updates no longer refetch the full state every 2 s.
- Hub: works with projects still on older versions, and caches registry lookups (a stuck page was traced to this).

## 0.5.0

- Versioned installs: every project records where its AxonLoop came from (`.axonloop/source.json`) and a hash of each managed file (`.axonloop/installed.json`).
- Daily update check: runs in the background at session start, at most once a day. The session brief and the dashboard show when a newer version exists.
- Safe updates: `update.py apply` replaces only the files the project has not edited. Edited files are kept and the new version is staged for review. Plan, config, settings and AGENTS.md are never overwritten, and settings are regenerated afterwards. `update.py adopt` records installs made before 0.5, recognising any past AxonLoop version as unedited.
- One port for every project: `axonloop.cmd dashboard` opens the hub at http://127.0.0.1:8765/p/<project>/. The hub starts each project's own server on a private port when it is first opened, and proxies requests, including live updates, to it. Projects keep their own version, plan and token. Older dashboards still work behind the hub.
- Project switcher: every page has a searchable switcher (Ctrl+K) showing each project's progress, version, mode and updates. It can start offline dashboards. The Workspace project table supports sorting, start, copy path and forget.

## 0.4.0

- Fully autonomous mode: the owner grants permissions once (`autonomy.py request|grant`, `configure.py --mode autonomous`). After that nothing prompts. Ungranted actions are refused, not asked, and the agent records an owner-decision block and moves on. The Stop hook keeps the session working while ready or review tasks remain, with a no-progress guard.
- Scope-based install: only the agents and skills that match the project's detected stack are copied (`templates/catalog.json`, `--tags`, `--all-agents`). project-onboard writes project-specific agents for whatever is missing.
- project-onboard runs end to end without waiting: it infers and records assumptions as decisions instead of asking.
- `migrate-import` adopts an existing plan (tasks, findings, decisions) and relaxes dependencies of done tasks on unfinished ones, with a report. `import-markdown-tasks.py` converts markdown task folders.
- Many projects on one machine: dashboards bind their port exclusively (Windows let two share 8765), fall back to the next free port, and expose `/api/identity` so the project list shows each project's real URL. Deleted or temporary projects are hidden; tests no longer write to the real registry.
- doctor checks autonomous settings; shell guard denies instead of asking in autonomous mode.

## 0.3.0

- Works with any agent: `AGENTS.md` shared contract (Codex, Cursor, Copilot, Gemini and others). `agents.py` reports non-Claude sessions to the dashboard.
- Never stop halfway: `block` requires a kind; dependency blocks need an existing fix task. New execution, plan, hygiene and runtimes protocols.
- Short instructions: `AGENTS.md` and `.claude/CLAUDE.md` are link indexes; agents load one protocol at a time.
- Plan health: stale work, review backlog (enforced on claim), critical path, bottlenecks and duplicates via `answer.py health|search|critical`.
- Duplicate-task guard on import. Task timestamps for timelines. Events archived to keep the plan small. No-op transactions no longer rewrite the plan.
- `doctor` checks instruction size and drift, portability, permissions, hooks, agent tool hygiene and root clutter.
- Bash hygiene guard hook; session-start brief with health and next tasks; scratch area with expiry; commit size warning.
- Multi-project registry (`~/.axonloop/projects.json`, `axonloop.cmd projects`).
- New dashboard (light/dark, kanban board, Gantt timeline, dependency graph, live agents per runtime) and new logo.
- Stack-specific agents moved to `.axonloop/library/agents` for on-demand install.

## 0.2.0

- Moved AxonLoop internals to `.axonloop/`; retained minimal native Claude integration in `.claude/`.
- Added single `axonloop.cmd` launcher and cross-platform Python dispatcher.
- Added metadata-only SQLite agent/session telemetry with SSE dashboard notifications.
- Replaced manual plan file locks with SQLite-serialized JSON writes.
- Added conflict-aware clean install and explicit v0.1.0 migration with archival.
- Preserved the original planning, testing, findings, Git, backup and maintenance flows.
- Added lifecycle, SSE, install and migration regression tests.

## 0.1.0 — initial reusable harness
- Stack discovery, onboarding, dependency planning and collision-safe existing-project installation.
- JSON project state, scoped task claims, model quotas, blockers, test evidence, findings, review gates, commits and backups.
- Localhost dashboard with settings and priority editing; compact agent CLI.
- Specialist agents, low-token visual review, optional Playwright checks, toolchain provisioning and build guidance.
- Stray-file maintenance, log retention, reversible migration, starter CI and contribution workflow.

This records changes to AxonLoop itself. Each adopted project has its own live event-based changelog in the dashboard and `answer.py changelog`.
