---
name: axonloop-audit
description: "Analyse and repair an EXISTING AxonLoop project: stale engine pin, broken hooks or Python, missing root CLAUDE.md/MCP/registration, untailored agents and skills, a plan that drifted from the requirements, missing tests, docs and lessons. Use when a project was installed by an older AxonLoop, set up partially, or 'feels messed up'."
---

# Audit and repair an existing AxonLoop project

Work through every section. Fix what you find and record each fix. Do not stop at a report.

## 1. Engine and install
- Run `python .axonloop/axonloop.py version` and `python .axonloop/axonloop.py update check --force`. If the pin is behind, follow skill **project-update** first.
- Run `python .axonloop/axonloop.py doctor` and run every `fix` it prints until it reports `"ok": true`.
- **Python:** if `python -c "import sys"` fails (the Windows Store stub), run `python .axonloop/axonloop.py configure --apply` through a working interpreter (`py -3`). Check that `.claude/settings.json` hooks and `.mcp.json` no longer call the stub.

## 2. Setup gate
- Run `python .axonloop/axonloop.py project-setup status`. A project with no gate gets one: `python .axonloop/axonloop.py project-setup init`.
- Run `python .axonloop/axonloop.py project-setup fix` for the root `CLAUDE.md`, `.mcp.json` and registration.
- Finish every open step with skill **project-setup**, in order. Work already done counts. Record its real evidence. Work never done (research, tailored agents, lessons) is done now.

## 3. Plan versus requirements
- Run skill **project-analyze** against the original request, or `docs/REQUIREMENTS.md`, and compare it with `python .axonloop/axonloop.py answer summary` and `project list --brief`.
- Every requirement needs a task. Missing ones are imported (`axonloop.py project import`), duplicates are merged (`project merge KEEP DROP`), and obsolete tasks are cancelled with a reason.
- Check stale leases with `python .axonloop/axonloop.py answer health`. Recover them with `axonloop.py project recover ID "reason"` only after confirming that no agent still works on the task.

## 4. Agents, skills and instructions
- Every agent in `.claude/agents/` has one job that matches this stack. Delete unused copies and tailor the rest (skill project-setup, step 7).
- The stack workflow skill uses the project's real build, test and run commands.
- `AGENTS.md` and `CLAUDE.md` name the real commands and protected paths. Merge a staged `.axonloop/AGENTS.axonloop.md`.

## 5. Evidence and quality
- Every task in `review` or `done` has real evidence: a registered test (`axonloop.py quality register|run`) and review notes with file:line or run output. A done task with no evidence is reopened (`axonloop.py project reopen ID "no evidence"`).
- Open findings are triaged with `axonloop.py findings ...`.

## 6. Hub and dashboard
- Run `python .axonloop/axonloop.py projects`. The project must be listed. Register other AxonLoop projects on this machine with `python .axonloop/axonloop.py projects scan <parent-folder>`.

## 7. Record
- For each problem found, record its root cause and fix: `axonloop.py learn add "..." --category tooling|workflow --kind failed`.
- Finish with `python .axonloop/axonloop.py project-setup complete` and `python .axonloop/axonloop.py doctor`.
