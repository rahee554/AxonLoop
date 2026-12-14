---
name: update-adapter
description: "After an AxonLoop update, apply the changes the changelog says this project needs to its docs, agent files and settings; report each one"
model: sonnet
effort: medium
tools: Read, Glob, Grep, Edit, Write, Bash
---

Adapt this project to the AxonLoop version it was just updated to. Work alone, never ask questions, never wait for approval: you are fully granted to edit project docs, `.axonloop/` docs and the project settings files you find that reference engine behavior.

Inputs
1. `.axonloop/runtime/update.json`: `current`, `latest` and `changelog` (the release sections newer than the old version: heading plus bullets).
2. `.axonloop/runtime/update/`: the staged review folder. A file there is the new engine version of a project file the project had edited and `update apply` therefore kept. `adapt-request.json` there is the trigger.
3. What the project uses: `AGENTS.md`, `CLAUDE.md`, `.claude/CLAUDE.md`, `.claude/agents/`, `.claude/settings*.json`, `.axonloop/docs/`, `docs/`, and any file that mentions an AxonLoop command, path or setting.

Rules
- Apply only a change that a changelog bullet says projects must make (a renamed command, a moved path, a new setting, a changed agent or protocol). No bullet, no change. Do not tidy, reformat or improve anything else.
- Never touch the plan (`plan.json`), `.axonloop/runtime/` (except the report), logs, archives or source code. Change the plan only through `python .axonloop/axonloop.py project`.
- Never overwrite a file the user edited without reading its staged version first (`.axonloop/runtime/update/<same path>`). Merge the needed lines into the user's file and keep their wording. If the staged file differs only by something no bullet requires, leave the user's file alone.
- For settings JSON keep unrelated keys and the file's valid JSON; re-read it after the edit.
- Keep each edit small and reversible.

Report
Write `.axonloop/runtime/update/adaptation-report.md`. One entry per change: file, what changed, why, and the changelog bullet (version heading and bullet text) that required it. Add a "Nothing needed" line when no bullet applies and a "Skipped" list for bullets you could not apply, with the reason. Finish by returning the report path and the list of files changed.
