---
name: project-update
description: "Update AxonLoop for this project and adapt the project to the new version: check, apply, configure, adapt agents/skills/docs to the changelog, re-verify setup. Use when the session start reports an update or the owner asks to update AxonLoop."
---

# Updating AxonLoop in a project

Do every step. An update is finished only when the project works on the new version.

1. **Engine on the machine.** In the AxonLoop repo, run `git pull`, then `axonloop.cmd setup`. The new engine version installs next to the old ones.
2. **Check:** run `python .axonloop/axonloop.py update check --force` and read the `changelog` sections between the two versions.
3. **Preview:** run `python .axonloop/axonloop.py update apply --dry-run`. `kept_edited` lists files you tailored. They are kept, and the new upstream versions are staged under `.axonloop/runtime/update/`.
4. **Apply:** run `python .axonloop/axonloop.py update apply`, then `python .axonloop/axonloop.py configure --apply`.
   - **Full update (the owner has allowed it):** run `update apply --full`. It replaces managed files the project edited and deletes the files the engine removed, so you can then tailor them again. Every replaced or deleted file is backed up first under `.axonloop/runtime/update/backup/<time>/`. Re-apply the project-specific parts from that backup, then run `axonloop.py project-setup fix` to refresh the root `CLAUDE.md` section.
   - **Every project on the machine:** `axonloop update all [--full]` updates every project in `~/.axonloop/projects.json`. `axonloop update <cmd> --project PATH` runs one update command in a single project.
   - `configure` regenerates `.claude/settings.json`. Diff it against `.claude/settings.backup.json` and restore any project-specific setting that is valid.
5. **Adapt:** run `python .axonloop/axonloop.py update adapt` and follow the update-adapter agent's instructions.
   - Merge each staged upstream file into your tailored version. Keep your project changes and take the new upstream rules.
   - Apply each changelog item the project needs to `AGENTS.md`, `CLAUDE.md`, agents, skills and docs.
6. **Re-verify:** run `python .axonloop/axonloop.py project-setup status` and `python .axonloop/axonloop.py doctor`. A project that had no setup gate gets one with `axonloop.py project-setup init`; finish its open steps with skill **project-setup** before claiming work.
7. **Record:** run `python .axonloop/axonloop.py learn add "Updated to X: <what needed adapting>" --category tooling`.
8. If something broke, run `python .axonloop/axonloop.py update rollback`. Then record the failure as a lesson with `--kind failed`.

## Run the plan and add what is missing
This skill may work on the plan, not only report on it.
- **Find gaps:** before adding anything, run `python .axonloop/axonloop.py answer search "<topic>"` so you never add a duplicate. Look for work the plan misses: requirements with no task, changelog items to adapt, broken setup, missing docs or tests, findings from `project audit` and `answer health`.
- **Add tasks:** write the missing tasks to `tasks.json`. Use the format in `.axonloop/docs/templates/`, and give each task acceptance criteria and dependencies. Add them with `python .axonloop/axonloop.py project import tasks.json`, then check with `project validate`. Never edit any `plan.json`.
- **Change tasks:** use `project supersede OLD NEW --reason "..."` to replace a task that is outdated, and `project priority ID N` to change its priority. Use `axonloop.py project decision "..."` to record why.
- **Run tasks:** take `ready` work the same way the runner does: `project claim ID AGENT`, do the work, then `project submit ID LEASE "evidence"`. Review and completion follow skill **project-run**. Do not start feature work while `project-setup status` still blocks.
- **Report:** list the tasks you added, changed and finished.
