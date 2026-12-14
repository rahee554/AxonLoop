---
name: project-setup
description: "MANDATORY first procedure for every new or newly installed AxonLoop project: install, register, analyse the owner's requirements, research online, install dependencies, tailor agents and skills, design, plan, record lessons. Gated: no task can be claimed and the runner cannot start until every step passes. Use whenever `axonloop.py project-setup status` is not complete, or the owner asks to set up, plan or start a project."
---

# Project setup: every step, in order, none skipped

AxonLoop refuses `project claim` and `runner start` until this procedure is finished. The gate checks your work, so a skipped step is not a shortcut. It just leaves the project unable to start.

**Absolute rules**
- Do the steps **in order**. Never skip, merge, reorder or "do later" a step. `record` refuses a step while an earlier one is open.
- Never write application code, scaffold features or start a task before step 11 and `project-setup complete` pass.
- Never fake evidence. Every record must describe work you actually did, with real command output or real URLs.
- Never edit `.axonloop/config/setup.json` or `plan.json`, and never set `AXONLOOP_SETUP_GATE` (test suites only).
- Do not ask the owner what you can find out yourself. Decide, record a `decision`, and continue. Ask only for things only the owner can provide (credentials, paid accounts, the trust dialog).
- Think before each step. Write down what the step needs, what you know and what you must verify, and then act.
- If a command fails, fix the cause (skill axonloop-setup), record a lesson, and retry the same step.

Start every session with:
```
python .axonloop/axonloop.py project-setup status
```
It lists every step, what is missing and the exact commands. Start immediately: do not wait for the owner to tell you to.

## What install already did (no commands needed)
`axonloop install DIR --apply` configures the mechanical part itself:
- it copies the protocols, the launcher and the catalog and stack agents and skills that match the detected stack;
- it writes `.claude/settings.json` hooks with a Python that really runs and `.mcp.json`;
- it creates or extends the root `CLAUDE.md`;
- it registers the project for the dashboard hub and starts this gate.

Steps 1 to 3 normally pass on their own. If one fails, run the `do` commands that `status` prints.

## How to run it: coordinator plus parallel agents
You are the coordinator (main session). Steps are **recorded** in order, but independent **work** runs in parallel. Launch sub-agents in one message so they run at the same time. Give each one its scope, the files it owns and the evidence to bring back.

| Wave | Agents in parallel (model) | Produces |
|---|---|---|
| A, after step 3 | repository-inspector (haiku): existing code and reference repos; research-agent (sonnet): online docs, versions, APIs and prior art for every stack item; a second research-agent for anything AxonLoop does not cover | inventory, `docs/REQUIREMENTS.md` input, research notes with URLs |
| B, after A | coordinator: steps 4 and 5 (requirements, research records); devops or stack engineer (sonnet): step 6 installs; agent auditor (sonnet, skill project-agents): prune and tailor `.claude/agents`; skill scout (haiku/sonnet, skill project-skill-scout): find, download and suggest skills, agents and MCP servers | installed toolchains, tailored agents, downloaded and adapted skills, `docs/SKILLS-SUGGESTED.md` |
| C, after B | architect (opus, skill project-architect) | `docs/ARCHITECTURE.md`, ADRs |
| D, after C | coordinator plus project-ponytail | the full DAG (step 10), lessons (step 11) |

Sub-agents do not record gate steps. The coordinator checks each result, does any missing part, and records the steps in order. If a sub-agent cannot do something (no spawn rights, missing tool), it hands it back; you do it or launch another agent.

## Step 0. Install (once per machine and per project)
- **Engine on the machine:** if `axonloop` is not found, clone the AxonLoop repo and run `axonloop.cmd setup --path` (Windows) or `./axonloop setup --path`.
- **Project:** run `axonloop install <project-dir>` first to preview. Read the `conflicts` and `merge_required` output, then run `axonloop install <project-dir> --apply`.
  - Install copies the catalog agents and skills, writes the root `CLAUDE.md` section and `.mcp.json`, registers the project, and starts this gate.
- **Python on Windows:** `python` may be the Microsoft Store stub, which prints "Python was not found". The launchers and hooks detect this. If a command still fails, run `py -3 .axonloop/axonloop.py ...` and `axonloop.py configure --apply`.

## Step 1. toolchain: working engine, Python and hooks
- Run `python .axonloop/axonloop.py doctor` and run every `fix` command it prints.
- Run `python .axonloop/axonloop.py configure --apply`. It writes `.claude/settings.json` hooks with an interpreter that really runs.

## Step 2. register: the dashboard hub can see the project
- Run `python .axonloop/axonloop.py projects register`.
- Check that `python .axonloop/axonloop.py projects` lists it. The hub at http://127.0.0.1:8765 picks up every registered project.

## Step 3. instructions: root CLAUDE.md, AGENTS.md, MCP
- Run `python .axonloop/axonloop.py project-setup fix`. It creates the root `CLAUDE.md`, or adds the AxonLoop section to an existing one without touching the rest, and repairs `.mcp.json` and the registration.
- If install staged `.axonloop/AGENTS.axonloop.md`, merge it into `AGENTS.md` with skill project-migrate. Keep the owner's rules.
- Add the project's own rules under the AxonLoop section in `CLAUDE.md`: build, test and run commands, and paths that must not be touched.

## Step 4. requirements: understand the owner (skill project-analyze)
- Follow **project-analyze**. Read the owner's whole request, not a summary of it. Number every requirement (R1, R2, ...), constraint, non-goal and acceptance test, and every reference path or repository named.
- For an existing codebase, inventory it first (`axonloop.py project scan`, manifests, README, CI, tests).
- Fill a copy of `.axonloop/docs/templates/profile.json`. The `scope` covers the full request. `acceptance` and `test_strategy` are mandatory.
- Run `python .axonloop/axonloop.py project onboard profile.json`.
- Record a `axonloop.py project decision "..."` for each assumption.
- Run `python .axonloop/axonloop.py project-setup record requirements "R1 ...; R2 ...; non-goals ...; assumptions ..."` (at least 200 characters).

## Step 5. research: verify online, never invent
- Search the web for the official documentation, the current stable version and the real API of every framework, library, crate or package in the profile. Read changelogs for breaking changes.
- Compare with existing projects that solve the same problem, and note what to reuse and what to avoid.
- Where AxonLoop has no skill, agent or protocol for something the project needs, search for the current best practice and record it: `axonloop.py learn add "..." --category tooling`.
- Save notes with `axonloop.py project decision "..." --topic research`, or in `docs/RESEARCH.md`.
- Run `python .axonloop/axonloop.py project-setup record research "Verified <thing> <version>: <finding> https://..."`. At least one real source URL is required.

## Step 6. environment: install what the project needs
- Run `python .axonloop/axonloop.py environment` and read `actions` and `unresolved`.
- Install the missing toolchains yourself, for example rustup/cargo, node, php/composer, go, docker images or database servers for tests. Follow skill **environment-setup**. Check each with `<tool> --version`.
- A greenfield project with no manifest yet: create the minimal manifest (`cargo init --lib`, `npm init -y`, ...) so dependencies can be resolved. That is setup, not feature work.
- Run `python .axonloop/axonloop.py environment --apply --authorized` once the actions are approved (autonomy grant `install`, or the owner's yes). Repeat until no result fails.
- Something only the owner can install (admin rights, a paid licence) goes in the evidence as `owner-provisioned: <tool> - <why>`. It becomes a provisioning task in step 10. Everything else you install yourself.
- Run `python .axonloop/axonloop.py project-setup record environment "<tool> <version> (<command>) ..."`.

## Step 7. agents: tailor, do not just copy (skill project-agents)
- Read every copied `.claude/agents/*.md` and delete the ones the scope does not use.
- Edit the ones you keep for this stack: real build and test commands, the docs they must read, the files they own, and a fitting model tier (haiku for inventory and mechanical work, sonnet for implementation, opus for architecture, concurrency and security).
- Write a new `.claude/agents/<name>.md` for every recurring domain area no copied agent covers. Use the frontmatter `name`, `description`, `tools`, `model`. Give each agent one clear job and link the docs it needs. Reviewers get no Write or Edit.
- Run `python .axonloop/axonloop.py project-setup record agents "wrote X.md for ...; adjusted Y.md: ...; removed Z.md"`.

## Step 8. skills: tailor the procedures
- Run skill **project-skill-scout** to find stack skills, plugins and MCP servers.
- Adapt the stack workflow skill (rust-workflow, laravel-workflow, ...) to this project's real commands, features and test layout.
- Write a project skill in `.claude/skills/<name>/SKILL.md` for each procedure the project repeats that no skill covers, such as release, migrations or a benchmark run.
- Run `python .axonloop/axonloop.py project-setup record skills "..."`.

## Step 9. architecture and project docs
- Run skill **project-architect** (architect agent, Opus), based on the step 5 research. It writes:
  - `docs/ARCHITECTURE.md`: components, data flow (mermaid), main sequence, dependencies, trust boundaries;
  - `docs/FILESTRUCTURE.md`: every folder and key file with what it holds and when you touch it;
  - `docs/LOGIC.md`: each core flow as numbered steps plus a mermaid diagram, rules and invariants, states, errors, concurrency, and the files that implement each;
  - `docs/DECISIONS/ADR-*.md` and `docs/BEST-PRACTICES.md`.
- Run skill **project-docs** for the reader-facing docs, from `.claude/skills/project-docs/templates/`:
  - `docs/GUIDE.md`: an easy user guide covering what it does, features (planned ones marked), install, first steps, configuration, FAQ and glossary;
  - `README.md`: links every doc.
- The gate checks that every file exists with real content, that ARCHITECTURE and LOGIC have diagrams, and that no template placeholder is left.
- Add one docs task per feature to the plan (step 10). Docs are kept current after every feature task.

## Step 10. plan: the full DAG
- Draft every task: implementation, tests, security, integration, docs and release readiness. Each task has a why, acceptance criteria, explicit files, model, risk and priority.
- Run skill **project-ponytail** on the draft and apply its verdicts.
- Run `python .axonloop/axonloop.py project import tasks.json`, then `python .axonloop/axonloop.py project validate`.

## Step 11. lessons: make the next setup easier
- For each thing that was missing, wrong or slow in this setup, run `python .axonloop/axonloop.py learn add "..." --category tooling|workflow|project|structure`.

## Finish
```
python .axonloop/axonloop.py project-setup complete
python .axonloop/axonloop.py doctor
```
`complete` exits 1 and names the open step until everything passes. When it succeeds, continue straight into skill **project-run**.

## Updating AxonLoop later
Use skill **project-update**. It never resets this gate.
