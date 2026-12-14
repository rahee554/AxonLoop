---
name: project-analyze
description: "Analyse the owner's request and the existing code before planning: extract every requirement, constraint, non-goal and acceptance test, inventory reference repositories, and find gaps. Step 4 of project-setup; also use when the owner changes the scope."
---

# Project analysis

Produce a complete, numbered understanding of what the owner wants. Every later step builds on it.

## 1. Read the request in full
- Read the owner's message, or any spec file they point to, from start to end. Long specs hide requirements in late sections.
- Extract each item into one of these lists:
  - **R#** requirement: a feature or behaviour that must exist.
  - **C#** constraint: a language, framework, performance target, security rule, path or "never" rule.
  - **N#** non-goal: something explicitly excluded.
  - **A#** acceptance test: how the owner will judge it done.
  - **REF#** reference: a repository, path, URL or document named. Note whether it is read-only.
- Record implied requirements as well. A spec that asks for "production-ready" implies tests, docs, CI and security review.

## 2. Inventory what exists
- Run `python .axonloop/axonloop.py project scan` and read the manifests, README, CI and tests.
- For each REF repository: list its modules, configuration, migrations, commands and tests, and its known weaknesses. Use a haiku repository-inspector agent for large trees. Treat references as read-only unless the owner says otherwise.

## 3. Find the gaps
- Compare R# and C# with what exists and with what the stack can actually do. Step 5 (research) verifies anything uncertain.
- List open questions. For each one, decide the most likely answer, record `axonloop.py project decision "..."`, and move on. Use `axonloop.py project ask` only for something only the owner can provide.

## 4. Write it down
- Save the lists in `docs/REQUIREMENTS.md`, numbered and with no prose padding.
- Fill the profile (`.axonloop/docs/templates/profile.json`): scope (the full request in your own words), stack, constraints, acceptance (from A#), test_strategy, platforms and exclusions (from N#).
- Run `python .axonloop/axonloop.py project onboard profile.json`.
- Record the evidence for the gate: `python .axonloop/axonloop.py project-setup record requirements "R1 ...; R2 ...; C1 ...; N1 ...; assumptions ..."`.

## Run the plan and add what is missing
This skill may work on the plan, not only report on it.
- **Find gaps:** before adding anything, run `python .axonloop/axonloop.py answer search "<topic>"` so you never add a duplicate. Look for work the plan misses: requirements with no task, changelog items to adapt, broken setup, missing docs or tests, findings from `project audit` and `answer health`.
- **Add tasks:** write the missing tasks to `tasks.json`. Use the format in `.axonloop/docs/templates/`, and give each task acceptance criteria and dependencies. Add them with `python .axonloop/axonloop.py project import tasks.json`, then check with `project validate`. Never edit any `plan.json`.
- **Change tasks:** use `project supersede OLD NEW --reason "..."` to replace a task that is outdated, and `project priority ID N` to change its priority. Use `axonloop.py project decision "..."` to record why.
- **Run tasks:** take `ready` work the same way the runner does: `project claim ID AGENT`, do the work, then `project submit ID LEASE "evidence"`. Review and completion follow skill **project-run**. Do not start feature work while `project-setup status` still blocks.
- **Report:** list the tasks you added, changed and finished.
