# Minimal command index
Prefer the MCP tools (server `axonloop`, registered in .mcp.json): plan_goal, split_task, estimate, critical_path, forecast, prioritize, merge_duplicates, rephase, assign, review_backlog, triage_findings, resolve_blockers, recover_stale, doctor_fix, health, risks, bottlenecks, velocity, drift, report, search, research_note, runner, ask, answer, task_start, task_finish, learn_add/list/summary/distill. Fall back to `axonloop.py` below if MCP is unavailable.
All commands from repository root; `AX=python .axonloop/axonloop.py`, `P=AX project`, `Q=AX quality` (notation, not shell variables: type them out). `AX help` lists every command.

| Operation | Arguments |
|---|---|
| **setup gate (first, mandatory)** | AX project-setup [status] / next / record STEP "evidence" / fix / complete / init. Steps in order: toolchain, register, instructions, requirements, research (needs URLs), environment, agents, skills, architecture, plan, lessons. Claims and the runner are refused until `complete` passes. Skill: project-setup |
| autopilot (decisions, blockers) | AX autopilot [status] / run / questions / brief / set --decisions manual\|auto\|supervisor [--auto-after MIN] [--supervisor-timeout MIN] [--auto-unblock on\|off] [--auto-continue on\|off] (owner sets modes; agents never switch them). Supervisor mode: `answer next` lists `decide` items: launch the decision-supervisor agent (skill project-decide), which runs P answer Q --choice N --by supervisor --text "Why: ..." |
| machine registry | AX projects (list) / projects register [DIR] / projects scan DIR... (register every AxonLoop project found) / projects --prune |
| inspect | P status / ready / scan / list / show ID / validate |
| onboard | P onboard profile.json |
| add DAG | P import tasks.json (array, atomic validation) |
| priority | P priority ID 0..100 |
| take work | P claim ID AGENT (returns lease) |
| backup | Q snapshot ID path1 path2 |
| testing | Q register test.json; Q run TEST_ID; Q status |
| submit | P submit ID LEASE "evidence and test IDs" |
| review | P review ID REVIEWER pass/fail "evidence" |
| finish | P complete ID |
| blockers | P block ID LEASE "reason"; P import fixes.json; P attach-dep ID FIX; P unblock ID "resolution" |
| release | P release ID LEASE "reason" |
| recovery | P recover ID "verified agent stopped" (coordinator only); P reopen ID "failed review" |
| commit | Q commit ID[,ID] "type: meaningful message" |
| lessons | AX learn add "text" --category workflow/owner-style/project/structure/errors/testing/performance/tooling [--tags a,b --kind worked/failed/convention --task ID]; AX learn list [--category C --tags a,b]; AX learn summary; AX learn distill [--category C]; AX learn prune [--apply]; confirm/refute/delete ID |
| maintenance | AX maintenance; Q clean-logs [--apply]; Q cleanup-backups |
| cleaner | AX clean-stray [--delete] |
| owner questions | P ask "Q?" --option A --option B [--option C --option D] --recommend 0 (2-4 options; dashboard adds "Other") --task ID --context "..."; P answer Q-0001 --choice 1 --text "..." (dashboard: Owner decisions); P withdraw Q-0001 "reason"; P decision "text" [--task ID] [--by owner] |
| autonomy | AX autonomy request / grant NAME... [--all] / revoke NAME / status; then AX configure --mode autonomous --apply |
| runner | AX runner start [--runtime claude/codex] [--focus ID,ID] / stop / status (autonomous mode only; also on the dashboard) |
| update | AX update check [--force] (writes runtime/update.json with the changelog) / adapt (print the update-adapter instruction, write adapt-request.json) / apply [--to VERSION] [--dry-run] / apply --mode global (0.5 project) / adopt / status / auto off\|install\|patch / rollback (automatic engine updates: install.md) / all [apply options] (apply in every project in ~/.axonloop/projects.json) / any cmd --project PATH (run it in that project) |
| engine | AX version / AX vendor (copy the engine into .axonloop/engine for CI); machine install: `axonloop.cmd setup` in the AxonLoop repo |
| reshape plan | P split ID parts.json; P merge KEEP DROP; P rephase ID PHASE; P assign ID haiku/sonnet/opus; P priorities map.json |
| supersede (replace a task, even a claimed one) | P supersede OLD NEW --reason "why"; releases OLD's lease, moves its dependents to NEW; a late submit from OLD's lease is refused |
| follow-up (non-blocking review note) | P followup ID "note" creates a planned task ID-F1 that inherits the files |
| test lock and background runs | Q run ID --background starts detached; one test run at a time across agents (`Q status` shows `running_test`); Q stop ends only the run AxonLoop recorded |
| MCP | AX mcp (stdio server; registered by install/update) |
| fileops | AX fileops read/write/replace/regex/ensure-line/insert-after/insert-before/json-set/toml-set/batch SPEC.json/diff/move/delete PATH ... [--dry-run]: exact, atomic edits that keep a file's line ending, inside the project only (never .git), backed up; `batch` is all or nothing; .env and key files are never printed |
| envfile | AX envfile status / list / sync / set KEY (--generate KIND or --stdin or --from-env NAME) / unset KEY / need KEY --note "why" / example: work with .env without ever printing a value. `sync` creates .env from .env.example (a Laravel APP_KEY is generated) and adds new keys, never changing a value; in autonomous mode it also runs at every session start and the result is in the session context |
| manifest | AX manifest create [PATH ...] / check [--within PATH ...] / compare A B [--text] / diff A B: file manifests (size, sha256, line ending) to see exactly what a task changed; exit 1 when something differs; secret files are hashed, never diffed |
| commands | AX commands list / check / fix [--authorized] / run NAME [--unit DIR] [-- ARGS] / diagnose [LOG] / speed [--apply] / playbook: the Laravel, PHP, Rust, Node, Go and Python commands found in the project, what each still needs, safe speed-ups, and a runner that names the cause of a failure, applies a safe fix and retries once |
| setup-agent | AX setup-agent [DIR] [--model M]: a separate full-autonomy Claude Code session that chooses, copies, merges, tailors and builds the agents, then finishes project-setup |
| project-setup skip | AX project-setup skip STEP "why": research, environment, agents or skills the project does not need |
| project heal | AX project heal: review tasks whose review failed go back to rework (3 failures open a question for the supervisor: one more round, split, change the acceptance or cancel) |
| perms | AX perms [show] / allow|ask|deny RULE / remove RULE / default-mode MODE / preset autonomous|standard / force / reset: edit this project's permissions; force rewrites locked settings files. Owner only: agents are denied it |
| ecosystem | AX ecosystem scan [--offline] / research [--top N] / search TEXT / adjust [--apply] / footprint: languages, tools, dependency repositories, issues to help with, similar projects ranked, feature ideas |
| recommend | AX recommend [--apply]: what to do next on the owner's behalf (dependency clearance and unblockers first, reviews last); --apply runs the safe ones |
| mode | AX mode [autonomous\|standard]: one-click mode change, settings rewritten and read back |
| config | AX configure --full (autonomous, all grants, no prompts) / --bypass on|off / --mode standard --total 8 --haiku 4 --sonnet 3 --opus 1 --apply |

Input examples: `.axonloop/docs/templates/*.json`. State updates are atomic. `ready` is not a reservation: claim handles races. Preserve lease privately. Inspect exact status before changes. A task may be done but not committed; do not release its backups until verified commit. Never manually remove stale locks until PID verified stopped. Tests run executable argv without shell; select trusted local commands only. Log output may contain secrets; redact at source and never upload logs.

Compact answers: `AX answer next`, `task ID`, `blockers`, `testing [ID]`, `policy`, `tree --limit 30`, `summary`.
Environment: `AX environment` (detect), then `--apply --authorized` after approval. Optional browser assertions: `AX browser spec.json` in the Playwright-enabled interpreter. See environment-setup, fast-browser-testing, build-optimization skills.

Migration: `AX migrate audit --save`; approved archive: `AX migrate archive manifest.json --approved`; restore: `AX migrate restore ID --approved`. Manifest contains exact paths, SHA256 and reasons. Only explicit docs/agent/skill/hook/command/rule files, no source files or protected root configs.

Changelog discipline: every release lists, under its `## X.Y.Z` heading, the user-visible changes that projects must act on (docs, settings, agents) as bullets. `update check` copies the sections between the pinned and the latest version into `runtime/update.json`, and the `update-adapter` agent (`update adapt`, also written by `update auto-run` after a patch or minor re-pin) applies only what those bullets require and records each change in `.axonloop/runtime/update/adaptation-report.md`.
