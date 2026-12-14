# Plan: read little, write through the CLI, no duplicates

Read when you plan, add, or look up tasks.

## Reading (cheap views only)
Never open `.axonloop/project/plan.json`. Ask for exactly what you need:

| Need | Command |
|---|---|
| Session overview | `python .axonloop/axonloop.py answer summary` |
| What to do next | `axonloop.py answer next --limit 5` |
| One task with deps, dependents and tests | `axonloop.py answer task FL-012` |
| Find a task by words or file | `axonloop.py answer search "login"` |
| Problems (stale, backlog, duplicates, bottlenecks) | `axonloop.py answer health` |
| Longest unfinished chain | `axonloop.py answer critical` |
| Blocked tasks / findings / tests | `axonloop.py answer blockers` / `findings` / `testing` |

## Writing
- All changes go through `axonloop.py project` (import, claim, submit, review, complete, block, decision...). See `commands.md`.
- One source of truth: the task store. Do not keep task lists, status pages or "WORKING_ON" files in Markdown. The dashboard and `axonloop.py answer` already show them.
- Older events are archived automatically to `project/history/*.jsonl`, so the plan stays small.

## No duplicate tasks
- **Before adding a task,** run `axonloop.py answer search` with its key words and files.
- **Import refuses** a task whose normalized title matches an open task, or whose title words and files match one. Merge it into the existing task instead. If two tasks are truly different, set `"allow_duplicate": true` and explain why in `why`.
- **Split by deliverable,** not by agent or by day. A follow-up is a new task only if it has its own acceptance criteria.

## Task quality
Every task needs:
- `title`;
- `acceptance` (testable);
- `files` (the ownership scope);
- `deps`;
- `model` tier;
- `risk`.

Optional fields: `why`, `phase` and `priority` (0–100). Record assumptions with `axonloop.py project decision`.
