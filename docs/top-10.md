# Top 10 repositories for agent skills, planning and autonomous work

Date: 2026-12-13. Audience: the AxonLoop maintainer.

**Method.** I searched the web for public topics (agent skills, spec-driven development, Ralph loops, parallel agents with worktrees), built a candidate list of about 25 repos, then checked each shortlisted repo through its GitHub page and `api.github.com/repos/<owner>/<name>`. I ranked them by a mix of adoption (stars, recent activity) and relevance to planning, task management, autonomy and skills. For the ten finalists I read the README plus the files that carry the mechanism (SKILL.md files, templates, architecture docs).

**What was verified.** Owner/name, stars, license, archived flag and the push date come from the GitHub API, fetched on 2026-12-13. The rendered GitHub pages did not show commit dates, so "last commit" below is the API `pushed_at` (last push to any branch), not necessarily the default branch. Stars are exact as returned that day and will drift. Archived or abandoned repos were excluded (see "Excluded"). Mechanisms come from READMEs and docs as read through a page-summarising fetch tool, so a few details are second-hand; anything I could not see is marked "unverified" or "not documented".

## Ranked table

| # | Repo | Stars (2026-12-13) | Last push | License | What it is |
|---|---|---|---|---|---|
| 1 | [obra/superpowers](https://github.com/obra/superpowers) | 337,192 | 2026-12-12 | MIT | Skills framework plus a plan-first methodology: brainstorm, plan, worktree, subagent-per-task, two-stage review. |
| 2 | [github/spec-kit](https://github.com/github/spec-kit) | 155,413 | 2026-12-11 | MIT | Spec-driven development toolkit: constitution, specify, plan, tasks, implement, converge. |
| 3 | [mattpocock/skills](https://github.com/mattpocock/skills) | 346,195 | 2026-12-13 | MIT | Small composable skills: grill, spec, tracer-bullet tickets with blocking edges, `implement-spec` task-graph runner. |
| 4 | [anthropics/skills](https://github.com/anthropics/skills) | 207,688 | 2026-12-04 | none detected by API; README says Apache-2.0 for many skills, check per skill | Official skills repo and the reference for the SKILL.md format and plugin marketplace. |
| 5 | [addyosmani/agent-skills](https://github.com/addyosmani/agent-skills) | 124,502 | 2026-12-03 | MIT | 26 lifecycle skills and 10 slash commands (spec, plan, build, test, review, ship) for ~10 agent hosts. |
| 6 | [open-gsd/gsd-core](https://github.com/open-gsd/gsd-core) | 12,238 | 2026-12-13 | MIT | Successor to the archived get-shit-done (64k stars): phase loop, fresh-context executors, waves, verifier. |
| 7 | [eyaltoledano/claude-task-master](https://github.com/eyaltoledano/claude-task-master) | 28,619 | 2026-12-02 | MIT + Commons Clause (API: NOASSERTION) | Task-management system with a dependency-aware `tasks.json`, `next` selection, MCP with tool tiers. |
| 8 | [automazeio/ccpm](https://github.com/automazeio/ccpm) | 8,494 | 2026-11-04 | MIT | PRD to epic to task files to GitHub issues, with parallel streams, worktrees and LLM-free status scripts. |
| 9 | [frankbria/ralph-claude-code](https://github.com/frankbria/ralph-claude-code) | 9,751 | 2026-12-13 | MIT | Unattended Claude Code loop with dual-condition exit, circuit breaker, rate limits and session resume. Lineage: [snarktank/ralph](https://github.com/snarktank/ralph) (22,469 stars, MIT, last push 2026-02-02, so stale but not archived). |
| 10 | [OrchestratorInc/agent-orchestrator](https://github.com/OrchestratorInc/agent-orchestrator) | 15,811 | 2026-12-13 | Apache-2.0 | Fleet supervisor: one agent, branch and worktree per task, CI and review feedback routed back, kanban lanes. API redirected from ComposioHQ/agent-orchestrator, so it was renamed or moved. |

Required coverage: autonomous long-running loops are #9 and #10 (plus #1 subagent-driven development and #6 autonomous phases); spec/plan-first is #1, #2, #3, #5, #6, #8.

### Excluded or demoted (verified)

| Repo | Why |
|---|---|
| gsd-build/get-shit-done (64k stars) | Archived by the owner on 2026-06-26 (banner on the page). Replaced here by its successor open-gsd/gsd-core. |
| BloopAI/vibe-kanban (29.0k) | README says "Vibe Kanban is sunsetting". |
| Aider-AI/aider (50.5k) | Not archived, but last push 2026-05-22 (about 7 months). Pair-programming tool, not a planning or skills system. |
| ruvnet/claude-flow (now ruvnet/ruflo, 84.2k) | Active and MIT, but swarm and consensus orchestration; I did not read its mechanisms, so it is not ranked. |
| bmad-code-org/BMAD-METHOD (56.6k) | Active, README says MIT (API: NOASSERTION). Agile personas with a fast lane and a full lane. Read the README only; its mechanisms overlap with spec-kit and GSD. Worth a follow-up. |
| OpenHands/OpenHands (95.5k), SWE-agent/SWE-agent (21.0k) | Agent platforms and research agents, not skills or planning layers. The pages I read did not describe stuck detection or context condensing, so I cannot report them. |
| wshobson/agents (43.5k), hesreallyhim/awesome-claude-code (60.0k), smtg-ai/claude-squad (9.0k, AGPL-3.0) | Collection, list, and terminal session manager (AGPL, so ideas only). Not read in depth. |

---

## 1. obra/superpowers

**What it does.** A skill library that the agent must consult before acting, plus a fixed pipeline: `brainstorming` -> `writing-plans` -> `using-git-worktrees` -> `subagent-driven-development` (or `executing-plans`) -> `test-driven-development` -> `requesting-code-review` -> `finishing-a-development-branch`. Installs as a plugin on many hosts (Claude Code, Codex, Gemini CLI, Cursor, Copilot CLI and others); a `SessionStart` hook injects the `using-superpowers` bootstrap.

**Mechanisms worth learning.**
1. **Plan format as a contract.** Each plan has Goal, Architecture, Spec, Global Constraints (copied verbatim from the spec) and Review Focus (five likely failure inputs, each tied to a test). Each task lists exact Files (Create/Modify/Test), Interfaces (what it Consumes from earlier tasks and Produces for later ones, with signatures) and checkbox steps with expected command output. Placeholder lines ("TBD", "handle edge cases") are defined as defects. The author self-reviews for spec coverage, one-reasonable-implementation steps, type consistency across tasks and proportion ("a plan longer than the code it describes has written the code instead").
2. **Controller + fresh implementer per task.** The controller records a BASE commit, writes a task brief file (plan header + that task's text only), dispatches, and keeps a git-ignored ledger (`progress.md`) because "conversation memory does not survive compaction". After compaction it trusts the ledger and `git log`. A pre-flight conflict scan runs before task 1.
3. **Structured worker status.** Implementer writes a full report to a file and returns a short summary with one of four statuses: DONE, DONE_WITH_CONCERNS, NEEDS_CONTEXT, BLOCKED.
4. **Two verdicts plus a capped fix loop.** A task reviewer gets the brief, report and a scripted BASE..HEAD diff package; both spec compliance and quality are required. Fix rounds 1-3 resume the implementer, rounds 4-5 escalate to a stronger model tier, then findings are "parked" with a recorded ruling. A whole-branch review on the strongest model runs once at the end.
5. **"Rulings, not stalls".** Stop only for four cases: irreversible/destructive action, security-sensitive action, external side effect (merge, push), or a plan so broken every path is a guess. Everything else is logged as `Ruling: <decision> - <why> - <cost if wrong>`.
6. **Skill authoring is TDD.** `writing-skills`: run a pressure scenario without the skill, record rationalizations, write the minimal skill, re-run. `description` is at most 1024 characters, starts "Use when...", and must not summarise the workflow (agents follow the summary instead of reading the body). Model must always be set explicitly on dispatch, since omission inherits the expensive session default.

**Does worse than AxonLoop.** The plan lives in a markdown file the agent edits, so there is no schema validation, DAG check, lease, or machine-checked "passing registered test" gate. No quotas, no cost cap, no unattended runner or blocker/owner-decision loop. Its "invoke a skill if there is even a small chance it applies" rule maximises instruction weight. Skill behaviour tests live in a separate eval repo, so I could not inspect them. The visual companion pings the project website (opt-out env var); AxonLoop should not copy telemetry.

**Adapt for AxonLoop.**
- `core/task_manager.py` + `catalog/skills/project-run`: add the four worker statuses to `submit`/`task_finish` (MCP `task_finish` outcome already has submit/release/block). Map DONE_WITH_CONCERNS to submit with a finding, NEEDS_CONTEXT to a self-fixable blocker kind. Store the report path on the task.
- `scripts/runner.py` / review flow: fix-loop round counter per task; at round 4 escalate `model tier` by one step (haiku -> sonnet -> opus) before parking as a finding. AxonLoop already has retry policy; add the escalation and the "park with ruling" record via `P decision`.
- `catalog/skills/project-review` (or `quality.py`): pass reviewers a scripted diff package (`git diff BASE..HEAD` plus brief) and require two verdicts (spec, quality) in `P review`.
- Plan validation (`P validate`): reject acceptance text matching a placeholder list (TBD, "handle edge cases", "add appropriate").
- `catalog/skills/*`: add a skills lint (see roadmap) for the `description` rule and body-size budget.
- Always pass `model` explicitly when the runner or `project-run` spawns a worker; assert it in tests.

---

## 2. github/spec-kit

**What it does.** Python CLI (`specify`) that installs templates and slash commands into many agents: `/speckit-constitution`, `-specify`, `-plan`, `-tasks`, `-implement`, `-converge`, plus bundled extensions for bug fixing (`-bug-assess/-fix/-test`) and idea assessment (`-assess-*`). Artifacts live in `.specify/`.

**Mechanisms worth learning.**
1. **Templates constrain the model.** The spec template says "WHAT users need and WHY", forbidding tech stack and APIs; implementation detail goes to plan files. This keeps each artifact at one abstraction level.
2. **`[NEEDS CLARIFICATION]` markers.** "Don't guess": any unstated requirement is flagged instead of assumed, and a checklist ("unit tests for the spec") requires zero markers left, testable requirements and measurable success criteria before planning.
3. **Constitution + gates.** `memory/constitution.md` has nine articles. The plan template runs pre-implementation gates (e.g. Simplicity Gate); a failed gate needs a justification in a "Complexity Tracking" section. Article III requires tests written and failing before implementation.
4. **`tasks.md` format.** `- [ ] T010 [P] [US1] description with file path`; `[P]` means different files and no dependencies; phases Setup -> Foundational (blocks everything) -> one phase per user story by priority (P1 = MVP) -> Polish; each story phase ends in an independent-test checkpoint.
5. **Converge loop.** README says repeat implement and converge until it reports `Converged`. The `/speckit-converge` internals were not visible to me (unverified).

**Does worse than AxonLoop.** Tests are optional ("only when the spec requests them") and nothing enforces test-first; the template itself says so. Tasks are checkbox lines in markdown, so there is no claim/lease, no independent review, no quotas, no runner. Python 3.11+ and `uv` required.

**Adapt for AxonLoop.**
- New skill `catalog/skills/project-spec` between `project-analyze` and `project-architect`: write `docs/SPEC.md` from a template, mark gaps `[NEEDS CLARIFICATION: ...]`, and convert each marker into `P ask` with options and a recommendation (autonomous mode: `P decision`). Setup-gate step 4 (`core/setup_gate.py`) can then check "no open markers".
- A "constitution" already exists as AGENTS.md rules. Add machine-checkable gates to `P validate`: a task over N files or with a new dependency needs a `justification` field (ties to `project-ponytail`).
- Task export in the `[P]`/story style (see roadmap, team sharing) for people who read plans in markdown.
- Spec checklist skill: "unit tests for the spec" as a pre-plan gate in `project-setup` step 10.

---

## 3. mattpocock/skills

**What it does.** About 25 small skills. User-invoked ones orchestrate (`grill-with-docs`, `to-spec`, `to-tickets`, `implement`, `implement-spec`, `triage`, `handoff`, `retro`); model-invoked ones hold reusable discipline (`tdd`, `diagnosing-bugs`, `code-review`, `research`). Installed as plugins (Claude Code, Codex) or copied editable files via `skills.sh`; `setup-matt-pocock-skills` configures tracker, labels and doc location once per repo.

**Mechanisms worth learning.**
1. **Align first.** `grill-with-docs` interviews the user and updates a `GLOSSARY.md` and ADRs, so later skills share vocabulary.
2. **Tracer-bullet tickets.** `to-tickets` cuts vertical slices ("narrow but COMPLETE path through every layer"), each demoable alone, sized to fit one fresh context window, with acceptance-criteria checkboxes and a "Blocked by" field. Wide refactors use expand-contract. It tells the author not to put file paths or snippets in tickets because they go stale.
3. **Frontier execution.** `implement-spec` treats tickets as a graph: start implementers for the frontier of unblocked tickets, re-check after every merge, one worktree and branch per ticket, a separate merger subagent merges **one at a time** into an integration branch, then one `code-review` pass and one fixer. Subagents get pointers (spec, tickets, commits), not pasted history.
4. **Two skill kinds** (orchestrating vs discipline) keep the always-loaded surface small.

**Does worse than AxonLoop.** `implement-spec` defines no failure handling: nothing on failed implementer, failed merge, retry or stop (I read the file; this is the gap). No leases, quotas, cost cap, or gate that a test exists. Final report only, no status stream.

**Adapt for AxonLoop.**
- `core/task_manager.py` `ready`: already a frontier. Add the **serial merge** idea to worktree support (roadmap P0): completed task branches merge into a per-run integration branch one at a time, and the merge result is a task event; a failed merge opens a fix task attached as a dep.
- `project-architect`/`project-run`: sizing rule "task must fit one fresh context window" enforced in `P validate` as a warning (file count, acceptance count) and fed to `P split`.
- Glossary: add `docs/GLOSSARY.md` to the setup-gate docs step (step 9) so workers share terms cheaply.
- Split `catalog/skills/` into `user-invoked` vs `model-invoked` in frontmatter metadata so the dashboard and loader can hide the former from model-side listings.

---

## 4. anthropics/skills

**What it does.** The official reference: `skills/` examples (document skills docx/pdf/pptx/xlsx, creative, development, enterprise), `spec/` (the Agent Skills specification, also at agentskills.io), `template/`, and `.claude-plugin/` for `/plugin marketplace add anthropics/skills`. Stated as "for demonstration and educational purposes". Licensing is mixed and the API shows no repo license: check each skill folder.

**Mechanisms worth learning.**
1. **Minimal format.** A folder with `SKILL.md`; frontmatter requires only `name` and `description`.
2. **Progressive disclosure** (from Anthropic's engineering post): level 1 loads only name+description of every installed skill into the system prompt; level 2 reads the SKILL.md body when relevant; level 3 opens linked files only on demand. Bundled scripts are executed, not read into context, which is cheaper and deterministic.
3. **Author from evaluation.** Run the agent on representative tasks, find where it fails, write skills for those gaps, observe real use, and have the agent record successes and mistakes into the skill. Vet third-party skills (bundled files, dependencies, network instructions).
4. **Marketplace/plugin distribution** with versioned self-updating installs.

**Does worse than AxonLoop.** It is a catalog, not a workflow: no plan, tasks, gates or autonomy. The README admits limited detail on loading mechanics.

**Adapt for AxonLoop.**
- `catalog/skills/*/SKILL.md`: keep the 56 KB of skill bodies out of default context by making sure each body is under a budget and long procedures move to `references/*.md` (level 3) or bundled scripts calling `axonloop.py`. Add the budget check to tests.
- Make skill frontmatter spec-compliant (`name` matches directory, only documented fields) so the same catalog installs to Gemini CLI and other agents that read `.agents/skills` (roadmap, runtimes).
- `project-skill-scout` already vets third-party skills; add the Anthropic vetting checklist (scripts, dependencies, network calls) to it.
- Prefer shipping bundled scripts over prose for deterministic steps (they already exist as `axonloop.py` commands; point skills at them rather than restating procedures).

---

## 5. addyosmani/agent-skills

**What it does.** 26 skills (25 lifecycle + `using-agent-skills`) grouped Define, Plan, Build, Verify, Review, Ship, with 10 slash commands (`/spec`, `/plan`, `/build`, `/test`, `/review`, `/ship`, ...). `/build auto` generates the plan and implements all tasks after one approval, still testing and committing per task and pausing on failures or risky steps. Targets Claude Code, Codex, Gemini CLI, Cursor, Copilot and others; an open `skills` CLI installs into 70+ agents.

**Mechanisms worth learning.**
1. **Skill anatomy.** Every SKILL.md has Overview/When to Use, Process (steps with checkpoints and exit criteria), **Rationalizations** (table of agent excuses with rebuttals), **Red Flags**, and **Verification** ("'Seems right' is never sufficient").
2. **Process, not prose.** Skills are workflows, not reference docs.
3. **One-approval autonomy.** `/build auto` is the same pattern as AxonLoop autonomous mode but scoped to one command.
4. **Cross-host install.** Plain Markdown means any agent accepting instruction files can use it; some hosts lack slash commands, so skills are invoked by name.

**Does worse than AxonLoop.** No persistent plan, DAG, review separation, or runner. Verification is instruction text, not enforced by a gate. "Supporting references load only when needed" is stated, not detailed.

**Adapt for AxonLoop.**
- Skill template for `catalog/skills/` and `project-skill-scout`: required sections Process, Rationalizations, Red Flags, Verification (evidence command). Add them first to the skills agents skip most (use `learn list --category workflow` to pick; for example `project-testing`, `project-commit`, `project-run`).
- `core/quality_gate.py`: Verification section for a skill should name a command whose output AxonLoop can record as evidence on `P submit`.
- Add a `/spec`-`/plan`-`/build`-style alias table to `docs/WORKFLOW.md` mapping to `project-analyze`/`project-architect`/`project-run`, to help users coming from other tools.

---

## 6. open-gsd/gsd-core (successor of the archived gsd-build/get-shit-done)

**What it does.** Context-engineering and spec-driven framework. Per phase: Discuss (`CONTEXT.md` decisions) -> Plan (`RESEARCH.md`, `PLAN.md` files, plan-checker) -> Execute (parallel waves, fresh 200k-token executor per plan) -> Verify (`VERIFICATION.md`, fix plans) -> Ship (PR, archive). State is plain Markdown/JSON in `.planning/` (PROJECT, REQUIREMENTS, ROADMAP, STATE, config.json, phases/). 33 agent definitions and ~66 skills behind one CLI, `gsd-tools.cjs` (Node, so not portable to us as code).

**Mechanisms worth learning.**
1. **Plan-checker loop, capped at three passes,** plus gates: research gate (planning blocked while RESEARCH.md has open questions), requirements coverage (REQ-IDs mapped to plans), decision coverage (CONTEXT.md decisions mapped to plans, blocking), a **plan drift guard** that checks symbol names in plans against live source, and a package-legitimacy gate (registry check; installs need a human-verify checkpoint and are outside executor auto-fix).
2. **Goal-backward verifier.** Verifier checks requirement coverage, decision coverage and phase-goal alignment from artifacts, "not only a test run", then emits targeted fix plans.
3. **Waves.** Plans are grouped into dependency waves; executors in a wave must touch non-overlapping concerns; one atomic commit per task; parallel executors skip pre-commit hooks and the orchestrator validates once per wave; a lockfile serialises STATE.md writes. How wave membership is computed was not documented (unverified).
4. **Token-cost controls.** Two-stage skill routing (six namespace router skills over ~66 concrete skills cut the eager listing from ~72 entries to ~6), hard byte budgets per workflow (DEFAULT 38,000, LARGE 54,000, XL 90,000; ceilings only tighten), lazy loading of oversized workflow bodies, per-agent model resolution, lazy module loading in the CLI (32 modules loaded instead of ~220).
5. **Hook discipline.** Every enforcement hook must declare ALLOW or DENY for crash; advisory hooks wrap in try/catch and exit silently; a context-monitor hook reads a statusline bridge file and warns at configurable thresholds (advisory only).
6. **State write safety.** STATE.md facts are in frontmatter and body; each write re-derives frontmatter, per-field preservation policies, and `state.*` returns only the changed fields.

**Does worse than AxonLoop.** State is Markdown edited by LLMs and a Node CLI, so no single validated store, no lease/claim, no independent review gate and no registered-test completion gate. No retry or escalation policy documented for failures. Heavy: 33 agents and ~66 skills (it needed router skills to survive its own weight, a symptom AxonLoop is also heading toward with 35 agents and 29 skills).

**Adapt for AxonLoop.**
- `core/setup_gate.py` / `P validate`: **requirement coverage** check. Requirements recorded in setup step 4 (R#/C#/N# evidence) must each map to at least one task (`covers: [R3]` field); report uncovered ones. Cheap and stdlib.
- `P validate --strict` plan-checker pass with a 3-iteration cap inside `project-ponytail`/`project-setup` step 10.
- Plan drift guard: extend validation to flag `files[]` that do not exist (and are not marked Create) and identifiers in acceptance text not found by grep.
- Byte budgets: a test in `tests/` that fails if any `catalog/agents/*.md` or `skills/*/SKILL.md` exceeds a budget and records the sum; two-stage routing for the 29 skills (router skills for setup, plan, run, quality, docs) if the eager listing stays large.
- `integrations/claude/hooks/lifecycle.py` and `bash_guard.py`: explicit crash policy (bash-guard fail-closed on crash for dangerous matchers; advisory hooks fail-silent and capped in time), and a context-monitor advisory.
- Per-wave validation: when worktrees land, run the required test once per integration step, not once per worker.

---

## 7. eyaltoledano/claude-task-master

**What it does.** Task management for Cursor, Windsurf, Roo, Claude Code and others, as CLI and MCP server. `parse_prd` turns a PRD into tasks; `expand_task` splits into subtasks; `next_task` picks work. License is MIT with Commons Clause (no selling or hosting the software as a competing product), so use ideas, not code.

**Mechanisms worth learning.**
1. **Task schema.** `id, title, description, status, dependencies, priority, details, testStrategy, subtasks`; statuses pending, in-progress, done, review, deferred, cancelled; circular dependencies detected on write; `validate-dependencies` command.
2. **`next` ranking.** Among pending/in-progress tasks with all dependencies done, rank by priority, then dependency count, then ID (documented, simple, explainable).
3. **Tags as contexts.** Separate task lists per branch/feature/phase, each with IDs from 1; active tag in `.taskmaster/state.json`.
4. **MCP tool tiers for token cost.** `TASK_MASTER_TOOLS=all` (36 tools, ~21,000 tokens), `standard` (15, ~10,000), `core`/`lean` (7: get_tasks, next_task, get_task, set_task_status, update_subtask, parse_prd, expand_task; ~5,000), or `custom`. README claims about 70% reduction for core.
5. Complexity analysis (`analyze_project_complexity`, `complexity_report`) feeds expand decisions; I could not see the scoring method (unverified).

**Does worse than AxonLoop.** One `tasks.json` with no claim/lease, no independent reviewer, no required test, no quotas, no runner, no blockers or owner-decision queue. Dependencies are checked per tag only. License restricts reuse.

**Adapt for AxonLoop.**
- `core/mcp_server.py` (32 tools, ~570 lines): add `AXONLOOP_MCP_TOOLS=core|standard|all` (env or `environment.json`). Core set suggestion: `next_work`, `task_start`, `task_finish`, `answer`, `ask`, `learn_add`, `search`. Measure schema bytes and fail a test when core exceeds a budget. Largest per-session saving of any item in this report for MCP users.
- `P ready` ranking: document and expose the tie-break order (priority, critical path, then ID) in `answer next` reasons. AxonLoop has priority and critical_path; add an explicit explanation line per queue item.
- Complexity-triggered split: use `estimate` plus file count to auto-suggest `split_task` in `answer next` for tasks over a threshold.
- Plan "tags" equivalent: AxonLoop has phases; consider a per-branch view filter instead of separate lists (avoids duplicate IDs).

---

## 8. automazeio/ccpm (Claude Code PM)

**What it does.** "No vibe coding": PRD (`.claude/prds/`) -> epic (`.claude/epics/<feature>/epic.md`) -> one file per task (`001.md`, default cap 10 per epic) -> sync to GitHub issues and sub-issues -> one worktree per epic with parallel agents. Files are the source of truth; the GitHub step is explicit.

**Mechanisms worth learning.**
1. **Task frontmatter** with `depends_on`, `parallel`, `conflicts_with` (exact syntax is in `references/conventions.md`, which I did not open: unverified), plus acceptance criteria and an effort estimate.
2. **Stream analysis.** On start, the agent writes `<N>-analysis.md`: independent work streams, each agent scoped to its own files.
3. **LLM-free status.** `status.sh`, `standup.sh`, `epic-list.sh`, `search.sh` (about 15 scripts) scan the files and print in-progress, next, blocked, so reporting costs no tokens.
4. **Commit traceability.** `Issue #N: description`; "every line of code must trace back to a specification".
5. Warning that agents sharing a worktree share a database; gives a Neon branch-per-writer script.

**Does worse than AxonLoop.** Shell scripts and GitHub dependence; no validated store, no claim/lease or independent review, no required test gate, no quotas. Its performance figures (3x faster, 75% fewer bugs) are team-reported with no method, and the 100% vs 27.7% benchmark is the vendor's own. I treat them as unverified.

**Adapt for AxonLoop.**
- **`conflicts_with` / file overlap at claim** (the biggest known gap): in `core/task_manager.py` `claim`, compare the candidate's `files[]` (path and directory-prefix match) against files of tasks in `running`/`review`; refuse with `next_action: wait/choose another` and surface the overlap in `answer next` ("disjoint batch" computed, not guessed). Add an optional task field `conflicts_with[]` for non-file conflicts (shared DB, lockfile, migrations).
- Commit trailer `Task: T-0042` written by `quality.py` commit helper; `P show` lists commits for a task. Gives traceability from plan to history.
- `answer standup`: one-screen LLM-free digest (done since last standup, running with lease age, blocked with kind, next) for the dashboard and for the agent at session start. Check if `answer summary` already covers it before adding.
- Per-writer DB isolation guidance in `project-run` for tasks that touch migrations (mark `conflicts_with: ["db"]`).

---

## 9. frankbria/ralph-claude-code (and the original snarktank/ralph pattern)

**What it does.** A bash loop that re-runs Claude Code on `PROMPT.md` with `fix_plan.md` (prioritised checklist), `AGENT.md` (build/run commands) and `specs/`, until done or a safety limit trips. State in `.ralph/`. README reports 784 BATS tests (vendor figure) and that the bash loop is "Ralph Classic" moving to a plugin; v0.11.5.

**Mechanisms worth learning.**
1. **Dual-condition exit.** Needs at least two natural-language completion indicators **and** an explicit `EXIT_SIGNAL: true` in a `RALPH_STATUS` block; also exits when all `fix_plan.md` items are checked, on repeated "done" signals, too many test-only loops, or the 5-hour API limit.
2. **Circuit breaker.** Opens after 3 loops with no progress, 5 loops with the same error, or output size dropping over 70%; states open -> half-open -> closed with a 30-minute cooldown. Multi-line error matching to detect "same error".
3. **Rate limits.** 100 calls/hour default; optional hourly token budget; API usage-limit detection in three layers, then wait 60 minutes or exit (auto-wait in unattended mode).
4. **Session continuity.** Resume by session ID (not "most recent"), 24 h expiry, reset on circuit open, interrupt or completion.
5. **Original pattern (snarktank/ralph).** Fresh context per iteration; only git history, `progress.txt` (append-only learnings) and `prd.json` (`passes: true/false` per story) carry over; one story per iteration; each story must fit one context window; after each iteration patterns go into the nearest `AGENTS.md`; UI stories require a browser check; archive on branch change.

**Does worse than AxonLoop.** Completion is heuristic text matching plus a self-reported flag, whereas AxonLoop completes only on a registered passing test and independent review. One task stream, no DAG, no model tiers, no quotas by tier, no owner questions. Bash and tmux (poor on Windows). Plan is a file the agent edits.

**Adapt for AxonLoop.**
- `scripts/runner.py` (343 lines): today the pause rule is two cycles with no plan progress (lines near 275 and 322). Add: (a) **same-error detection** (hash of the last failing test or error line across cycles) that opens a breaker earlier than two idle cycles; (b) **half-open state**: after cooldown, allow one probe cycle on a different task (`focus` the next ready task) before resuming fully; (c) **API-limit wait** detection in the runtime wrapper (`core/runnersession.py`) with a bounded sleep instead of burning idle cycles; (d) optional hourly token or call budget next to the existing cost cap. Keep plan progress as the truth (never trust a self-declared exit).
- `catalog/skills/project-run`: when a task is released after a failed attempt, write a one-line lesson with the error signature (AxonLoop already requires a lesson after failures); make the runner surface the last signature in `runner status`.
- Story-size rule: see roadmap item 8. Per-iteration fresh context is already how the headless runner behaves; document that state is the plan, lessons and git.
- Session resume by ID: confirm `runnersession.py` resumes by stored ID and expires old sessions; add a test.

---

## 10. OrchestratorInc/agent-orchestrator

**What it does.** Desktop and CLI supervisor ("plan, run and supervise fleets of agents from task to merged PR"). A project's main agent plans, starts a worker per piece, and returns only when a person is needed. Each task gets its own agent, branch and git worktree. Supports 35+ agents including Claude Code and Codex; Apache-2.0; 15.8k stars. API redirected from `ComposioHQ/agent-orchestrator`; I could not confirm the ownership change from the page.

**Mechanisms worth learning.**
1. **Reactions.** Failed CI checks, review comments and merge conflicts are routed back to the worker that owns the branch, which iterates until the PR is approved; an optional reviewer agent reads PRs before a human.
2. **Derived board lanes.** Sessions sort into Working, Needs you, In review, Ready to merge, computed from agent state, PR, CI and reviews, not stored by hand.
3. **Per-task agent/model choice** with mid-session switching of agent, model or reasoning effort.
4. **Notifier.** Push notification when an agent asks a question or needs approval.

Not documented on the page: stuck detection, retry limits, state storage format, plugin interface (all unverified). I would not claim it handles runaway loops.

**Does worse than AxonLoop.** No visible quota system, cost cap, setup gate, plan DAG with acceptance gates, or lessons loop. Core value is PR and CI plumbing that needs a hosted Git provider; it is a desktop app, not a stdlib harness.

**Adapt for AxonLoop.**
- Dashboard (`src/axonloop/dashboard/`): a lane view derived from existing fields: **Working** (leased), **Needs you** (open owner questions, owner blockers), **In review**, **Ready** (ready now), **Done**. No new state.
- CI/review reactions, scaled down: when the registered test fails after submit, `core/testruns.py` already records logs; add an automatic "failure routes back to the owning task" event (reopen to the same owner with the log tail) instead of a new generic fix task, when the owner agent is still alive. For optional GitHub use, `gh` CLI calls behind a config flag only; never a required dependency.
- Notifier: optional webhook URL in `environment.json` (stdlib `urllib`), fired on new owner question, blocked-on-owner and runner pause. Low effort, high value for unattended runs.

---

## What the best ones agree on

1. **Fresh context per unit of work, state on disk.** superpowers (ledger), GSD (fresh 200k executor), Ralph (git + progress + PRD file), mattpocock (pointers not history), task-master/ccpm (files as truth). AxonLoop already matches this with plan-as-state; the lesson is the **brief**: give workers one task, pointers, and no history.
2. **Tasks small enough for one context window, with explicit blocking edges.** Ralph "story must fit one context", mattpocock "fits a fresh context window", GSD "when in doubt, split", ccpm 10 tasks per epic, superpowers smallest unit with its own test cycle.
3. **Plan quality is checked before execution.** superpowers self-review, GSD plan-checker (3 passes, requirements and decisions coverage, drift guard), spec-kit `[NEEDS CLARIFICATION]` and spec checklists. The cheap time to catch an ambiguity is before code.
4. **Ask only about decisions, mark gaps instead of guessing.** spec-kit markers, superpowers "rulings, not stalls" with four stop conditions, GSD early `CONTEXT.md` decisions. This matches AxonLoop's autonomy rules; the new part is recording the ruling with cost-if-wrong.
5. **Isolation by git worktree and serial integration.** superpowers, mattpocock, ccpm, agent-orchestrator, all one branch/worktree per task; mattpocock and superpowers add a single merge point.
6. **Disjoint files decide parallelism.** GSD waves (non-overlapping concerns), ccpm streams and `conflicts_with`, superpowers pre-flight conflict scan, mattpocock frontier. No one does it purely by agent count.
7. **Verification is evidence, not assertion.** superpowers "evidence over claims", addyosmani "seems right is never sufficient", GSD goal-backward verifier, Ralph typecheck/test gating. Only AxonLoop makes it a hard gate (registered passing test + separate reviewer); keep that edge.
8. **Bound the loop.** Ralph breaker (3 no-progress, 5 same-error), superpowers capped fix rounds with tier escalation, GSD plan-checker cap of 3. Caps plus an escalation path beat open-ended retries.
9. **Token cost is managed structurally.** Progressive disclosure (anthropics), router skills and byte budgets (GSD), MCP tool tiers (task-master), LLM-free status scripts (ccpm), explicit model per dispatch (superpowers).
10. **Skills are small, trigger-described, and tested.** "Use when..." descriptions, anti-rationalization tables, verification sections, pressure-test authoring (superpowers, addyosmani, anthropics). Instruction weight is a known failure mode: GSD needed routers, superpowers' "any chance" trigger invites bloat.
11. **Cross-agent portability via plain Markdown skills** (anthropics spec, addyosmani 70+ agents, mattpocock plugins and `skills.sh`).
12. **Nobody measures the learning loop.** None of the ten shows a before/after metric for learned rules; Ralph writes `progress.txt`/`AGENTS.md`, Anthropic says "have the agent capture mistakes", GSD has extract-learnings. A measured loop would be a real differentiator.

## Adoption roadmap for AxonLoop

Effort: S = under a day, M = a few days, L = a week or more. All items stay stdlib-only and change the plan only through the CLI.

### P0 (do next)

| # | Item | Area | Effort | Benefit | From | How to test |
|---|---|---|---|---|---|---|
| 1 | **File-overlap check at claim**: refuse a claim when `files[]` overlaps a `running`/`review` task; add optional `conflicts_with[]`; `answer next` computes a disjoint batch instead of a count. | parallelism | S-M (`core/task_manager.py`, `answer`) | Removes the main parallel-merge hazard with no new infrastructure; also prerequisite for worktrees. | ccpm, GSD, superpowers | Unit test: two tasks sharing a file; second claim returns `next_action`; disjoint tasks claim in parallel; directory-prefix case; case-insensitive Windows paths. |
| 2 | **Optional git-worktree isolation per task**: `isolation: worktree` in `environment.json`; claim creates `.axonloop/runtime/worktrees/<id>` on branch `task/<id>`; submit records BASE..HEAD; a serial integration step merges one task at a time; failed merge becomes a fix task with a dep; cleanup on complete/release; `recover` prunes orphans. | parallelism, verification | L (`task_manager.py`, `scripts/runner.py`, `git.md` protocol, hooks cwd handling) | Real isolation; enables reviewers to diff exact BASE..HEAD; same pattern in four repos. | superpowers, mattpocock, ccpm, agent-orchestrator | Temp git repo + `AXONLOOP_HOME` temp dir: claim two disjoint tasks, edit in both, merge serially, force a conflict, kill a runner and run recover; assert no stray worktrees (`clean-stray`). Windows long-path and CRLF cases. |
| 3 | **MCP tool tiers** `core` (about 7) / `standard` / `all` via config; plus a test that records schema bytes per tier. | context/token cost | S (`core/mcp_server.py`) | Cuts per-turn tool-schema tokens for every MCP session; task-master reports 21k -> 5k for its tiers. | claude-task-master | Test: `tools/list` under each tier returns the expected names and a byte budget; `AXONLOOP_MCP_TOOLS` env override; ensure `task_start`/`task_finish` always present. |
| 4 | **Runner breaker upgrade**: same-error signature, half-open probe on a different task, API/usage-limit wait, optional hourly token or call budget; keep "plan progress" as truth. | autonomous work | M (`scripts/runner.py`, `core/runnersession.py`) | Fewer burned cycles and earlier, more precise pauses than "two idle cycles"; handles quota limits unattended. | ralph-claude-code, superpowers (caps) | Fake runtime script that fails with the same error N times, one that emits a rate-limit message, one that makes progress; assert state transitions and `runner status` reasons. |
| 5 | **Worker status protocol and capped fix loop**: DONE / DONE_WITH_CONCERNS / NEEDS_CONTEXT / BLOCKED on `task_finish`; report-file path stored; round counter; tier escalation at round 4; park with `P decision` ruling at the cap. | verification, autonomous work | M (`task_manager.py`, `mcp_server.py`, `project-run`, `review.md`) | Turns vague worker output into machine-routable states; cheap model first, strong model only when needed. | superpowers | Unit tests per status path; fix-loop round 1..5 asserts tier and parked ruling; MCP and CLI parity test. |
| 6 | **Hook latency**: matcher filters so irrelevant events do not spawn; lazy imports in `lifecycle.py`/`bash_guard.py`; explicit crash policy (fail-closed for bash-guard, silent for advisory); never exit 2. | hooks, Windows | S-M | Directly addresses the known per-event process cost; GSD reduced a CLI from ~220 to 32 loaded modules by lazy loading. | gsd-core | Benchmark script: cold-start time for `lifecycle.py` per event on Windows before/after; test each hook returns allow/deny correctly on injected exceptions. |

### P1

| # | Item | Area | Effort | Benefit | From | How to test |
|---|---|---|---|---|---|---|
| 7 | **Plan checker** in `P validate --strict`: requirement coverage (`covers: [R3]` per task vs setup-step-4 evidence), placeholder ban in acceptance, file existence/Create marker, interface Consumes/Produces consistency, max 3 check-and-fix passes in setup step 10. | planning | M (`task_manager.py`, `setup_gate.py`, `project-ponytail`) | Catches uncovered requirements and vague tasks before any code runs. | GSD, superpowers, spec-kit | Fixtures with an uncovered requirement, a "TBD" acceptance, a dangling interface; assert errors and that a clean plan passes. |
| 8 | **Task sizing and decomposition rules**: warn when a task exceeds N files or M acceptance items; `answer next` suggests `split_task`; tracer-bullet rule (vertical slice, independently verifiable) in `project-architect`; "no paths or snippets in descriptions that go stale" only for narrative fields. | task decomposition | S | Tasks that fit a fresh context finish first time; fewer reopen cycles. | Ralph, mattpocock, GSD, superpowers | Validation test for oversize; measure reopen rate on the repo's own plan before/after. |
| 9 | **Spec stage**: `project-spec` skill with `[NEEDS CLARIFICATION]` markers converted to `P ask`, spec checklist gate, optional `docs/GLOSSARY.md` in setup step 9. | planning | M (`catalog/skills/`, `setup_gate.py`) | Ambiguity becomes owner questions at setup, not mid-run blockers. | spec-kit, mattpocock | Setup-gate test: open markers block step 4/10; marker creates a question; answer clears it. |
| 10 | **Skills lint and budget**: `axonloop.py skills lint` checks frontmatter (`name` matches folder, only spec fields), description starts "Use when/ ..." and is at most 1024 chars, body byte budget, required sections (Process, Rationalizations, Red Flags, Verification) for workflow skills; move long text into `references/`. Add to the unit test run. | skills packaging, token cost | S-M | Controls instruction weight and keeps skills portable. | anthropics/skills, superpowers, addyosmani, GSD budgets | The lint runs in `tests/`; seed a bad skill and assert failure; track total eager bytes per release in the CHANGELOG. |
| 11 | **Two-stage skill routing and agent consolidation**: router skills (setup, plan, run, quality, docs) over the 29 skills and a review of which of the 35 agents are loaded by default; `project-agents` tailors a smaller default set. | instruction weight | M | Reduces eager listing; GSD cut ~72 to ~6 entries. | gsd-core, mattpocock (user vs model-invoked) | Count eager entries and bytes before/after; run the setup flow in a temp project and check all skills still resolve. |
| 12 | **Two-verdict review with scripted diff package**: `P review` takes spec and quality verdicts; `review_backlog` ships a `diff package` (BASE..HEAD, brief, test log tail); final whole-run review on opus. | verification | M | Smaller reviewer prompts; fewer missed spec deviations. | superpowers | Tests that a single-verdict review is refused when the task is high risk; package size capped. |
| 13 | **Learning loop measurement**: record per lesson `shown` count (when returned by `task_start`) and per task `retries`, `review_fails`, `blocked`; `learn summary` reports outcome deltas for tasks that received a lesson vs not, lessons never shown, and lessons contradicted (`refute`). Promote or prune on data. | learning loop | M (`core/lessons.py`, `learning.py`) | First measured loop among comparable tools. Expect small samples; report confidence honestly. | (gap in all ten) ralph progress.txt, anthropics "capture mistakes" | Synthetic event history with known outcomes; assert counters and that low-sample comparisons are labelled as such. |
| 14 | **Derived lanes and notifier**: dashboard board lanes (Working, Needs you, In review, Ready, Done) from existing state; optional webhook on new question, owner-blocked, runner paused. | observability | S-M (`dashboard/`, `autopilot.py`) | Owner sees what needs them in one glance; unattended runs reach a human when needed. | agent-orchestrator | Dashboard test with a seeded plan; webhook test against a local `http.server`; `node --check` on changed JS. |
| 15 | **Skill authoring by evaluation**: for each workflow skill, a short pressure scenario (what a rushed agent would skip) kept next to the skill and run when the skill changes; start with `project-run`, `project-commit`, `project-testing`. | skills quality | M-L | Skills that hold under pressure instead of being aspirational. | superpowers `writing-skills`, anthropics (evals first) | A test harness that runs scenarios against a fake runtime script is hard to make deterministic; start by listing the scenarios and have the `improvement-agent` run them manually, then automate if a cheap runtime exists. |

### P2

| # | Item | Area | Effort | Benefit | From | How to test |
|---|---|---|---|---|---|---|
| 16 | **Plan export/import for teams**: `P export --format md|json|github-issues` (ticket per task with acceptance and "Blocked by"); `P import` of the same; optional `gh` call behind config (not required). With SQLite, export is the sharing channel. | team use | M-L | Teammates and trackers can read the plan without the dashboard. | ccpm, mattpocock `to-tickets` | Round-trip test (export, import in a temp project, plans equal); issue body snapshot tests. |
| 17 | **More runtimes**: generate Gemini CLI `GEMINI.md`/agent files and `.agents/skills` from the catalog; keep the runner interface (`claude`, `codex`) pluggable by command template. | portability | M | Reaches Gemini CLI users with the same skills. | addyosmani, anthropics spec, mattpocock | Snapshot tests of generated files; runner dry-run with a fake Gemini command. |
| 18 | **Commit trailer and task traceability**: `Task: ID` trailer from the commit helper; `P show` lists commits. | observability | S | Plan-to-history audit. | ccpm | Commit in temp repo; assert trailer and `show` output. |
| 19 | **LLM-free standup**: `answer standup` digest for session start and dashboard. | context cost | S | Cheap state recovery after compaction. | ccpm, superpowers ledger | Seeded plan, assert output and max length. |
| 20 | **Context monitor advisory** hook that warns at configurable usage thresholds (advisory only, cannot block). | autonomous work | S-M | Prompts a handoff before context rot. | gsd-core | Hook test with a fake status file; assert silent when absent. |
| 21 | **Package-legitimacy check** for dependency-install tasks: verify the package exists on its registry before an agent installs it, otherwise create an owner-decision. | security | M | Blocks hallucinated or typosquatted packages in autonomous runs. | gsd-core | Fake registry responses; assert block and question creation. Network use must be off by default and via stdlib `urllib`. |

## Do not copy

| Idea | Why it breaks AxonLoop |
|---|---|
| Plan or state as Markdown/JSON the agent edits directly (GSD `STATE.md`, ccpm epics, Ralph `prd.json`, superpowers plan files) | Rule: the plan changes only through the CLI. A direct edit bypasses validation, leases and events. Use exports for readability, not as writable truth. |
| Node/TypeScript CLIs (`gsd-tools.cjs`, task-master npm) or Bash/tmux loops (Ralph, ccpm scripts) | Runtime must be stdlib Python and work on Windows. Re-implement the idea, never the dependency. |
| claude-task-master code | Commons Clause license restricts reuse. Ideas only. |
| claude-squad code | AGPL-3.0. Ideas only. |
| Completion by heuristic text or a self-declared flag (Ralph indicators, `EXIT_SIGNAL`) | AxonLoop completes only on a passing registered test plus independent review. Keep plan progress as the loop's truth. |
| Optional tests (spec-kit) | AxonLoop requires a registered test at completion. |
| "Invoke a skill if there is even a small chance" (superpowers) | Raises instruction weight, which is already a known weakness (35 agents, 29 skills). Prefer precise descriptions plus routers. |
| Skipping pre-commit hooks in parallel executors (GSD) | Only acceptable if one validation runs per integration step and the hook is covered by a gate; otherwise it hides failures. |
| Required GitHub Issues, GitHub Copilot or hosted dashboards (ccpm sync, agent-orchestrator desktop/mobile/cloud) | Local-first and no required third-party service. Keep any GitHub use optional via the `gh` CLI. |
| Telemetry or phone-home logos (superpowers visual companion), auto-installing third-party skills or packages without a vetting step | Privacy and supply-chain rules. Follow the GSD package-legitimacy and Anthropic vetting practices instead. |
| Neon-style external database branching (ccpm) | External service. For DB conflicts use `conflicts_with` and temp databases. |
| Swarm/consensus orchestration (claude-flow/ruflo) | I did not read it, and it adds agent-to-agent complexity that works against quotas and review ownership. Evaluate separately before any adoption. |
| Vendor performance claims (ccpm 3x, 75% fewer bugs; Ralph 784-test counts as quality evidence) | Unverified marketing figures. Do not cite them in AxonLoop docs. |

## Unverified or not read

- Exact last-commit dates: API `pushed_at` only. Page-rendered commit dates were not available.
- spec-kit `/speckit-converge` internals, ccpm frontmatter syntax, task-master complexity scoring and GSD wave-assignment logic: not documented in what I read.
- agent-orchestrator stuck detection, state storage and the ComposioHQ rename: not visible.
- OpenHands, SWE-agent, claude-flow/ruflo, BMAD, wshobson/agents, awesome-claude-code mechanisms: not read in depth, so not claimed.
- Fetches were summarised by a small model; star counts and license strings were cross-checked against both the repo page and the API where I opened both (superpowers, spec-kit, task-master, GSD).

## Sources (opened)

Repository pages and raw files:
- https://github.com/obra/superpowers
- https://raw.githubusercontent.com/obra/superpowers/main/skills/subagent-driven-development/SKILL.md
- https://raw.githubusercontent.com/obra/superpowers/main/skills/writing-plans/SKILL.md
- https://raw.githubusercontent.com/obra/superpowers/main/skills/using-superpowers/SKILL.md
- https://raw.githubusercontent.com/obra/superpowers/main/skills/writing-skills/SKILL.md
- https://github.com/github/spec-kit
- https://raw.githubusercontent.com/github/spec-kit/main/templates/tasks-template.md
- https://github.com/github/spec-kit/blob/main/spec-driven.md
- https://github.com/mattpocock/skills
- https://raw.githubusercontent.com/mattpocock/skills/main/skills/engineering/implement-spec/SKILL.md
- https://raw.githubusercontent.com/mattpocock/skills/main/skills/engineering/to-tickets/SKILL.md
- https://github.com/mattpocock/skills/tree/main/skills/engineering/implement-spec
- https://github.com/mattpocock/skills/tree/main/skills/engineering/to-tickets
- https://github.com/anthropics/skills
- https://anthropic.com/engineering/equipping-agents-for-the-real-world-with-agent-skills
- https://github.com/addyosmani/agent-skills
- https://github.com/open-gsd/gsd-core
- https://raw.githubusercontent.com/open-gsd/gsd-core/main/README.md
- https://raw.githubusercontent.com/open-gsd/gsd-core/main/docs/explanation/the-phase-loop.md
- https://raw.githubusercontent.com/open-gsd/gsd-core/main/docs/ARCHITECTURE.md
- https://github.com/gsd-build/get-shit-done (archived banner)
- https://github.com/eyaltoledano/claude-task-master
- https://raw.githubusercontent.com/eyaltoledano/claude-task-master/main/docs/task-structure.md
- https://github.com/automazeio/ccpm
- https://raw.githubusercontent.com/automazeio/ccpm/main/README.md
- https://github.com/frankbria/ralph-claude-code
- https://github.com/snarktank/ralph
- https://github.com/OrchestratorInc/agent-orchestrator
- https://raw.githubusercontent.com/OrchestratorInc/agent-orchestrator/main/README.md
- https://github.com/bmad-code-org/BMAD-METHOD
- https://github.com/OpenHands/OpenHands
- https://github.com/BloopAI/vibe-kanban

GitHub API (stars, push date, license, archived):
- https://api.github.com/repos/obra/superpowers
- https://api.github.com/repos/github/spec-kit
- https://api.github.com/repos/eyaltoledano/claude-task-master
- https://api.github.com/repos/bmad-code-org/BMAD-METHOD
- https://api.github.com/repos/anthropics/skills
- https://api.github.com/repos/automazeio/ccpm
- https://api.github.com/repos/ruvnet/claude-flow (redirected to ruvnet/ruflo)
- https://api.github.com/repos/gsd-build/get-shit-done
- https://api.github.com/repos/All-Hands-AI/OpenHands (now OpenHands/OpenHands)
- https://api.github.com/repos/Aider-AI/aider
- https://api.github.com/repos/wshobson/agents
- https://api.github.com/repos/hesreallyhim/awesome-claude-code
- https://api.github.com/repos/addyosmani/agent-skills
- https://api.github.com/repos/snarktank/ralph
- https://api.github.com/repos/frankbria/ralph-claude-code
- https://api.github.com/repos/open-gsd/gsd-core
- https://api.github.com/repos/mattpocock/skills
- https://api.github.com/repos/ComposioHQ/agent-orchestrator (now OrchestratorInc/agent-orchestrator)
- https://api.github.com/repos/BloopAI/vibe-kanban
- https://api.github.com/repos/smtg-ai/claude-squad
- https://api.github.com/repos/SWE-agent/SWE-agent

Web searches used to find candidates (result pages not opened): "Ralph loop autonomous coding agent ... fresh context each iteration"; "GitHub parallel coding agents git worktrees task board orchestrator ... 2026"; "best GitHub repos Claude Code skills workflows spec-driven development autonomous agents 2026".
