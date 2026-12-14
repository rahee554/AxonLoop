# AxonLoop features, per project

`AX` = `python .axonloop/axonloop.py` (run in the project). `P` = `AX project`, `Q` = `AX quality`. MCP tool names are for server `axonloop` ([MCP.md](MCP.md)). Dashboard pages are in the left nav (`AX dashboard`). All project data lives under `.axonloop/` in that project; the engine is global ([INSTALL.md](INSTALL.md)). Never edit `plan.json`; change it only through `P` or the MCP tools.

| Data | Path (per project) |
|---|---|
| plan, tasks, events, decisions, questions, tests, backups, findings | `.axonloop/project/plan.json` (local, git-ignored) |
| lessons | `.axonloop/project/lessons.json`, `lessons-summary.json` |
| settings, quotas, grants | `.axonloop/config/environment.json` |
| logs, test logs | `.axonloop/logs/` |
| runner state and logs | `.axonloop/runtime/runner/` |
| runtime caches, plan lock | `.axonloop/runtime/` |
| backups | `.axonloop/backups/` |
| skills, agents | `.claude/skills/`, `.claude/agents/` |
| MCP registration | `.mcp.json` |
| setup gate | `.axonloop/config/setup.json` |

## 0. Setup gate (0.7.3)
| | |
|---|---|
| What | Eleven ordered steps every project finishes before any work starts: toolchain, register, instructions, requirements, research, environment, agents, skills, architecture, plan, lessons. Each step is checked automatically. Requirements, research, environment, agents and skills also need recorded evidence (research needs source URLs). A step cannot pass while an earlier one is open. Install creates the gate, writes the root `CLAUDE.md` AxonLoop section and registers the project. `update apply` adds the gate to older projects. |
| Agent | `AX project-setup status` / `next` / `record STEP "evidence"` / `fix` / `complete` / `init`. Skills: `project-setup` (the procedure), `project-analyze`, `project-agents`, `project-update`, `axonloop-audit` (repair an existing install). The session-start hook prints the next step while the gate is open. |
| Enforced | `P claim` and `AX runner start` are refused until `complete` passes. |
| Data | `.axonloop/config/setup.json` (records, `completed_at`) |

## 0b. Autopilot: decisions, auto-unblock, auto-continue (0.7.4)
| | |
|---|---|
| What | `decisions.mode`: `manual`, `auto` (answer with the recommended option after N minutes) or `supervisor` (the decision-supervisor agent, Opus, decides and gives a rationale, escalating money, credentials, legal and production questions; falls back to the recommendation after a timeout). `blockers.auto_unblock` frees tasks whose blockers are cleared (never credentials or external). `blockers.auto_continue` restarts the runner when work is freed (autonomous mode, setup complete). |
| Agent | `AX autopilot status/run/questions/brief` (`brief` is what the supervisor reads: intent, principles, questions, earlier decisions); in supervisor mode `answer next` shows `decide` items: launch `decision-supervisor` (skill `project-decide`). Agents never change the modes. |
| Owner | **Owner decisions** page: Autopilot card (mode, delay or timeout, auto-unblock, Run now). **Blockers** page: auto-unblock and auto-continue toggles. CLI: `AX autopilot set ...` |
| Runs | session hooks, every runner cycle, every minute while the dashboard is open |
| Data | `environment.json` `decisions`, `blockers`; `runtime/autopilot.json`; `logs/autopilot.log`; answers are recorded with `by: auto` or `by: supervisor` |

## 1. Plan, tasks, DAG
| | |
|---|---|
| What | The plan is a DAG of tasks (`id`, `title`, `acceptance[]`, `files[]`, `deps[]`, phase, model tier, risk, priority). Import is atomic and validated; a task is ready when its deps are done. |
| Agent | `P import tasks.json`, `P ready`, `P status`, `P show ID`, `P validate`, `P split ID parts.json`, `P merge KEEP DROP`, `P rephase ID PHASE`, `P assign ID haiku/sonnet/opus`, `P priority ID 0..100`. MCP: `plan_goal`, `split_task`, `merge_duplicates`, `rephase`, `assign`, `prioritize`, `critical_path`, `estimate`, `forecast`, `bottlenecks`, `health`, `search` |
| Owner | Overview, Board, Tasks, Timeline, History pages |
| Data | `plan.json` (`tasks`, `events`) |

## 2. Claim, review, complete
| | |
|---|---|
| What | A task moves planned, running (lease), review, done. Review must be by someone other than the owner; completion needs a passing registered required test. A review fails only for a defect that matters (everything else is a follow-up); after three failed reviews the engine asks the supervisor what next (one more round, split, change the acceptance, cancel). |
| Agent | `P claim ID AGENT` (returns a lease; keep it private), `P submit ID LEASE "evidence"`, `P review ID REVIEWER pass/fail "evidence"`, `P complete ID`, `P release ID LEASE "reason"`, `P reopen ID "why"`. MCP: `task_start`, `task_finish` (outcome submit/release/block), `review_backlog` |
| Owner | Board and Tasks pages show status; Quality shows open findings |
| Data | `plan.json` (`tasks[].lease`, reviews, events). Verified failure: `P complete` without a test prints `No required test registered` |

## 3. next_work and self-unblocking
| | |
|---|---|
| What | One queue of what to do next without asking the owner: reviews (first when over the review cap), stale recovery, self-fixable blockers, then ready tasks, each with a reason and a parallel batch size. |
| Agent | `AX answer next` (also `answer summary`, `blockers`, `task ID`, `testing`, `policy`, `tree --limit 30`). MCP: `next_work`, `resolve_blockers`, `recover_stale`, `triage_findings`. Stale running task: `P recover ID "agent stopped"` |
| Owner | Overview and Autonomous pages |
| Data | computed from `plan.json`; nothing stored |

## 4. Quotas
| | |
|---|---|
| What | Limits on parallel agents: total 8, haiku 4, sonnet 3, opus 1, spawn depth 2, one slot reserved for blockers (defaults; `answer summary` shows `limits`). Review cap 10. |
| Agent | `AX configure --mode standard --total 8 --haiku 4 --sonnet 3 --opus 1 --apply`; claim enforces them |
| Owner | Settings form on the Workspace page; Agents page shows running agents |
| Data | `config/environment.json` |

## 5. Autonomous mode and grants
| | |
|---|---|
| What | Unattended work needs explicit grants (`edit`, `shell`, `agents`), then autonomous mode. Hooks (`bash-guard`) still block dangerous commands. |
| Agent | `AX autonomy request`, `AX autonomy grant NAME... [--all]`, `AX autonomy revoke NAME`, `AX autonomy status`, then `AX configure --mode autonomous --apply`; start a new session |
| Owner | Autonomous page; Workspace settings |
| Data | `config/environment.json`; `.claude/settings.json` (regenerated) |

## 6. The runner
| | |
|---|---|
| What | A supervised unattended loop that runs the agent runtime (Claude or Codex) until no work is left or owner-blocked work remains. Refuses outside autonomous mode and in untrusted Claude folders. |
| Agent | `AX runner start [--runtime claude/codex] [--focus ID,ID]`, `stop`, `status`. MCP: `runner` |
| Owner | Autonomous page: **Start working** (whole plan), per-task **Start**, **Start next**, and the **Startable now** panel (planned tasks with all deps done) |
| Data | `.axonloop/runtime/runner/` (state and logs; Logs page, Runner tab). Verified: outside autonomous mode `runner start` prints the autonomy fix |

## 7. Owner questions and decisions
| | |
|---|---|
| What | Agents ask structured questions (2-4 options plus a recommendation; the dashboard adds "Other"). The answer is recorded as a decision and unblocks linked tasks. Question text must be long enough (`Question too short` otherwise). |
| Agent | `P ask "Question text" --option A --option B --recommend 0 --task ID --context "..."`, `P answer Q-0001 --choice 1 --text "..."`, `P withdraw Q-0001 "reason"`, `P decision "text" [--task ID]`. MCP: `ask`, `answer` |
| Owner | Owner decisions page (answer open questions, record and search decisions); the nav badge counts open questions |
| Data | `plan.json` (`questions`, `decisions`) |

## 8. Blockers
| | |
|---|---|
| What | A running task is blocked with a kind: dependency, owner-decision, credentials, capacity, external. Owner-only kinds wait for the owner; others are self-fixable. A credentials or external blocker that names a key or a tool lifts by itself once the key has a value or the tool is installed (section 22). Failed commands are matched against a playbook of known blockers. |
| Agent | `P block ID LEASE "reason"`, `P import fixes.json`, `P attach-dep ID FIX`, `P unblock ID "resolution"`. MCP: `task_finish outcome=block`, `resolve_blockers` |
| Owner | Blockers page |
| Data | `plan.json` (`tasks[].blocker`) |

## 9. Lessons
| | |
|---|---|
| What | Short lessons (max 300 chars) in categories workflow, owner-style, project, structure, errors, testing, performance, tooling. Repeating one raises confidence. `task_start` returns the relevant ones. `distill` lists candidates to fold into skills, agents or AGENTS.md. |
| Agent | `AX learn add "text" --category testing [--tags a,b --kind worked/failed/convention --task ID]`, `learn list [--category C --tags a,b]`, `learn summary`, `learn distill [--category C]`, `learn prune [--apply]`, `learn confirm/refute/delete ID`. MCP: `learn_add`, `learn_list`, `learn_summary`, `learn_distill` |
| Owner | Lessons page |
| Data | `project/lessons.json`, `project/lessons-summary.json` |

## 10. Design skills
| Skill | Use | Output |
|---|---|---|
| `project-architect` (Opus) | research and design before planning | `docs/ARCHITECTURE.md`, `STRUCTURE.md`, ADRs, `BEST-PRACTICES.md` with sources; ADRs recorded via `P decision` |
| `project-ponytail` | critique the draft plan | verdict per task: keep, simplify, merge, drop, defer; applied only through `P` |
| `project-docs` | write and update docs against verified behavior | concise docs |
| `project-skill-scout` | find and vet third-party skills | notes via `project-research` (MCP `research_note`) |

Agents: `.claude/skills/<name>/SKILL.md`, invoked by name (`/project-architect`) or by the onboarding order in [design.md](../src/axonloop/docs/protocols/design.md). Owner: the Workspace page lists installed skills and agents. Data: `.claude/skills/`, project docs under `docs/`.

## 11. Roundtable and critique
| | |
|---|---|
| What | Independent reviewers (not the task owner) challenge a plan or change; findings are triaged and verified. |
| Agent | Skill `project-roundtable`; `AX findings ...` (list, triage, verify); MCP `triage_findings`; protocol [review.md](../src/axonloop/docs/protocols/review.md) |
| Owner | Quality page (open findings) |
| Data | `plan.json` (`findings`) |

## 12. Testing and the Tests page
| | |
|---|---|
| What | Tests are registered as executable argv (no shell) with task ids and fingerprint paths. A change to a fingerprinted file makes a test stale. Failing or stale required tests block completion. |
| Agent | `Q register test.json` (template `.axonloop/docs/templates/test.json`), `Q run TEST_ID`, `Q status`, `AX answer testing [ID]`, `AX browser spec.json` |
| Owner | Tests page (runs, status, live run indicator); Quality page |
| Data | `plan.json` (`tests`); run logs `.axonloop/logs/test-<id>.log` |

## 13. Logs
| | |
|---|---|
| What | Hook, test, maintenance and runner logs, redacted at source. Old generated logs are pruned by policy. |
| Agent | `Q clean-logs [--apply]`, `AX maintenance` |
| Owner | Logs page (tabs incl. Hooks and Runner) |
| Data | `.axonloop/logs/`, `.axonloop/runtime/runner/` |

## 14. Status (MCP, Claude Code, Codex)
| | |
|---|---|
| What | One page showing whether the MCP server is registered and answers `initialize`, Claude Code and Codex are installed, the folder is trusted, hooks work, and the runner state. |
| Agent | `AX doctor` for the same checks with fixes; MCP `doctor_fix` |
| Owner | Status page |
| Data | read from `.mcp.json`, `.claude/settings.json`, `runtime/runner/` |

## 15. WebSocket live updates
| | |
|---|---|
| What | The dashboard connects to `/api/ws` (full snapshot, then deltas, resumable with `?since=`), reconnects with backoff and falls back to SSE. The header shows Live, Reconnecting or Offline and the transport. |
| Agent | none needed |
| Owner | automatic; no refresh needed |
| Data | none (derived from plan and runtime state) |

## 16. Hub and project switcher
| | |
|---|---|
| What | One hub port (8765) serves every project at `/p/<key>/`; each project runs its own dashboard process on a free port. |
| Agent | `AX dashboard` (opens the project in the hub), `AX projects` (registry), `AX hub` (starts the hub: it runs in the foreground) |
| Owner | project switcher in the header |
| Data | global `~/.axonloop/projects.json` (set `AXONLOOP_HOME` to move it); port override `dashboard.preferred_port` in `config/environment.json` |

## 17. Versions, update, global engine, vendor
| | |
|---|---|
| What | The engine lives once per machine in `~/.axonloop/engines/<version>/`; each project pins a version. Update is safe: your edits are kept. |
| Agent | `AX version`, `AX update check [--force]`, `AX update apply [--to VERSION] [--dry-run]`, `AX update apply --mode global` (0.5 projects), `AX update adopt`, `AX vendor` (copy into `.axonloop/engine` for CI; delete it to go back), machine: `axonloop setup` |
| Owner | update notice and Status page |
| Data | `.axonloop/VERSION`, `installed.json`, `source.json`, `runtime/update.json`; global `~/.axonloop/` |

## 18. Doctor
| | |
|---|---|
| What | Checks Python, git, runtimes, engine pin, MCP registration, PATH, hooks and trust; each problem prints its fix. |
| Agent | `AX doctor`; MCP `doctor_fix apply=true` for safe repairs |
| Owner | Status page |
| Data | none |

## 19. Stray clean
| | |
|---|---|
| What | Finds files changed outside any task or plan (strays). Preview by default; deletes only with `--delete`. |
| Agent | `AX clean-stray [--delete]` (prints `N candidate(s); N deleted; N skipped`). Run before committing. MCP `drift` |
| Owner | Overview and Quality pages |
| Data | none |

## 20. Backups
| | |
|---|---|
| What | Snapshot of files before a risky edit, tied to a claimed task; kept until the commit is verified. |
| Agent | `Q snapshot ID path1 path2` (task must be claimed), `Q commit ID[,ID] "type: message"` (cleans verified backups), `Q cleanup-backups` |
| Owner | Quality page |
| Data | `.axonloop/backups/`; entries in `plan.json` (`backups`) |

## 21. The changelog
| | |
|---|---|
| What | `CHANGELOG.md` in the engine repo lists every change per version; each batch bumps the patch version. |
| Agent | `AX update check` shows current and latest; `AX update apply --dry-run` previews what changes in the project |
| Owner | read `CHANGELOG.md` before updating |
| Data | engine repo `CHANGELOG.md` |

## 22. Files, env and commands for autonomous work (0.7.24)
| | |
|---|---|
| What | Agents in autonomous mode cannot read or edit `.env`, and they stall on the same few failures: a missing tool, no dependencies, a stale config cache, a database that is down, a secret nobody supplied. AxonLoop handles these itself. **`envfile`** reads and updates `.env` without printing a value and, at every autonomous session start, creates it from `.env.example`, adds new keys, generates a Laravel `APP_KEY` and tells the agent what is missing. **`commands`** finds the project's Laravel, PHP, Rust, Node, Go and Python commands, checks what each needs, applies safe speed-ups and runs them: on failure it names the cause from a playbook of known blockers, applies a safe fix and retries once. **`fileops`** edits files exactly (regex, insert, TOML, many files at once) keeping CRLF. **`manifest`** records and compares file hashes. A credentials blocker lifts by itself once the key has a value. |
| Agent | `AX envfile status|sync|set|need|example`, `AX commands list|check|fix|run NAME|diagnose|speed [--apply]|playbook`, `AX fileops replace|regex|ensure-line|insert-after|toml-set|batch ... [--dry-run]`, `AX manifest create|check --within|compare` |
| Owner | fills in the secrets listed as `env_needs_owner_value` (the keys are in `.env`, empty); `.axonloop/config/commands.json` overrides a detected command (`{"commands": {"test": ["php", "artisan", "test", "--compact"]}}`) |
| Dashboard | the **Environment** page (0.7.25) shows every `.env` (key names and statuses only), the commands and what each needs, the speed-ups and the blocker playbook, with buttons to complete `.env` files, fix what can be fixed and apply the safe speed-ups (`GET/POST /api/envcmds`) |
| Data | `.axonloop/backups/envfile` and `fileops` (previous versions), `.axonloop/logs/cmd-*.log`, `.axonloop/runtime/command-times.json`, `.axonloop/runtime/manifest.json` |
