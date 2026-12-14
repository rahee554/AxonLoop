# Requirement coverage (original vision)

Paths are under `src/axonloop/` unless they start with `docs/` or the repo root. `fl` = `axonloop.py`.

| Requirement | Status | Where |
|---|---|---|
| Any stack (Rust, Go, Laravel, PHP, ...), detected from the project | done | `templates/catalog.json` detect; `scripts/install.py`; `fl project scan` |
| CLAUDE.md, agents, hooks, settings, environment.json | done | `catalog/CLAUDE.md`, `catalog/agents/`, `integrations/claude/`, `templates/environment.json` |
| Dev mode (all permissions) vs standard (ask on sensitive) | done | `fl configure --mode standard/dev/autonomous`; `scripts/configure.py` |
| Fully autonomous mode | done | `fl autonomy`, `fl runner`; `docs/protocols/autonomy.md` |
| Plan entire project as a JSON DAG, edited by scripts only | done | `core/task_manager.py`; `fl project import/validate`; `docs/protocols/plan.md` |
| Tasks, blockers, dependencies, dependents | done | `fl project block/attach-dep/unblock`; `fl answer task ID` |
| GUI dashboard on a free port, one root launcher | done | `dashboard/`; root `axonloop.cmd` -> `fl dashboard` |
| Settings editable in the UI in realtime | done | `dashboard/server.py` (settings-update), `dashboard/frontend/js/pages/settings-form.js` |
| Task prioritization | done | `fl project priority`; dashboard |
| Real agents shown in the UI | done | hooks -> `fl answer agents/sessions`; dashboard Agents page |
| Specialized agents + security reviewer | done | `catalog/agents/*.md` |
| Roundtable of 5-10 critics | done | `catalog/skills/project-roundtable`; `docs/protocols/review.md`; 10 `critic-*` agents |
| Blocked agent spawns a sub-agent to fix its blocker | done | `catalog/skills/project-blocker`, `blocker-resolver` agent; `docs/protocols/execution.md` |
| User quotas (total / haiku / sonnet / opus) | done | `fl configure --total --haiku --sonnet --opus`; enforced on claim (`core/agent_manager.py`) |
| AI picks agent/model per task by default | done | task `model` field; `project-run` skill |
| Questions to the owner | done | `fl project ask/answer`; dashboard Owner decisions |
| Commit per task or batch | done | `fl quality commit`; `docs/protocols/git.md` |
| Backups deleted after the next task passes | done | `core/quality_gate.py` `cleanup_backups` (auto after verified commit) |
| Testing tracked: tested / testable / untested | done | `fl quality register/run/status`; `fl answer testing`; `project-testing` skill |
| `.log` folder, old logs cleaned | done | `fl quality clean-logs`; `fl maintenance` (retention_days) |
| Stray-file cleaner every 10 min / before commit | done | `scripts/clean_stray.py`; `scripts/maintenance.py`; commit pre-step |
| Cheap-model screenshot testing (Playwright, low tokens) | done | `fast-browser-testing` skill, `visual-test-haiku` agent, `fl browser` |
| Terminal answers for the AI (low-level, cheap) | done | `fl answer next/task/summary/tree/...`; `scripts/answer.py` |
| Agents read low-level docs only | done | `docs/protocols/*.md` short, linked from CLAUDE.md |
| Rust incremental builds and free space | partial | `build-optimization`, `rust-workflow` skills (guidance; no disk-cleanup script) |
| VM / WSL / Docker / host compile strategy | partial | `build-optimization` skill; `scripts/analyze_resources.py` (no automatic benchmark) |
| Environment set up for the project | done | `fl environment [--apply --authorized]`; `environment-setup` skill |
| Test findings -> critique -> plan fixers | done | `core/findings_manager.py`; `fl findings`; `fl answer findings/fixers` |
| Run history | done | `fl answer runs`; test runs in state |
| Changelog for the AI | done | `fl answer changelog`; dashboard changelog; `project-docs` keeps CHANGELOG.md |
| Find skills online, create skills at runtime | done | `project-research` skill (vetted sources, `catalog/library/sources.json`, runtime SKILL.md) |
| Remove stale setup on existing projects (with approval) | done | `fl migrate audit/archive/restore`; `project-migrate` skill |
| Ponytail: needed? simpler? CPU/memory cost? web research | done | `catalog/skills/project-ponytail`; `docs/protocols/design.md`; onboarding + project-run hooks |
| Architecture, file structure, best practices, ADRs | done | `catalog/skills/project-architect`; `architect` agent (Opus) |
| Proper user docs in root `docs/` | done | `catalog/skills/project-docs` |
| Everything inside `.axonloop/`, one root file | done | `scripts/install.py`; `launcher/` |
| Name, logo, README, CONTRIBUTING, README workflow | done | `README.md`, `CONTRIBUTING.md`, `dashboard/assets/logo.svg`, `project-docs` |
| Current-state analyzers | done | `fl answer health`, `core/insights.py`, `fl doctor` |
| Skill scout: web search, roundtable pick, pinned install, custom fallback, re-scout | done | `catalog/skills/project-skill-scout`; `docs/protocols/skills.md`; onboarding + maintenance |
| Learning loop: lessons with dedupe, confidence, expiry; top-N at claim; distill; prune | done | `fl learn add/list/distill/prune/confirm/refute` (`scripts/learn.py`); project-run, project-maintenance |
| Lessons shown on the dashboard / MCP | missing | owned by the dashboard/MCP work; CLI is ready |

Summary: 38 done, 2 partial, 1 missing.
