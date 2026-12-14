---
name: project-decide
description: "Decisions and blockers on autopilot: choose how owner questions are decided (manual, auto-recommended, supervisor agent), turn on auto-unblock and auto-continue, and run the decision-supervisor. Use when answer next lists `decide`, the runner reports supervisor decisions pending, or the owner asks for automatic decisions or unblocking."
---

## Modes (the owner sets them on the dashboard's Owner decisions / Blockers pages, or with the CLI)
```
python .axonloop/axonloop.py autopilot status
python .axonloop/axonloop.py autopilot set --decisions manual|auto|supervisor [--auto-after 0] [--supervisor-timeout 30] [--auto-unblock on|off] [--auto-continue on|off]
python .axonloop/axonloop.py autopilot run
```
- `manual`: the owner answers every question.
- `auto`: a question is answered with its recommended option once it is `--auto-after` minutes old.
- `supervisor`: the **decision-supervisor** agent (Opus) decides every question. One still open after `--supervisor-timeout` minutes falls back to its recommended option.
- `--auto-unblock on`: a blocked task is unblocked as soon as all its blockers are cleared, meaning its fix task is done, its dependencies are done, or the question it waited on is answered. Credentials and external blockers always need the owner.
- `--auto-continue on`: in autonomous mode, the runner starts again whenever autopilot frees work.

Change modes only when the owner asked for it. Agents never switch the mode themselves.

## Supervisor mode: what the coordinator does
1. When `python .axonloop/axonloop.py answer next` lists items with `"do": "decide"`, launch the **decision-supervisor** agent once, with all those question IDs. Do not launch one per question.
2. When it returns, run `python .axonloop/axonloop.py autopilot run`. This unblocks the waiting tasks and continues if enabled. Then carry on with `answer next`.
3. Escalated questions stay open for the owner. Keep working on other ready tasks.

## Asking questions so autopilot can decide them
`axonloop.py project ask` always needs `--recommend N`, so give the option you would choose and a `--context` naming the trade-off. Auto and supervisor modes rely on both.
