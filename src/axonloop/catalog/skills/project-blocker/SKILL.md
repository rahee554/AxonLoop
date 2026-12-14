---
name: project-blocker
description: "Resolve task blockers through scoped delegation and dependency graph updates."
---

Read task status. Distinguish missing information, dependency, code defect, environment and permission denial. If fix is in scope, create a small fix task with independent file ownership and acceptance; mark original blocked and attach fix dependency. Launch nested blocker-resolver only if quota/depth and file ownership permit; otherwise tell coordinator. Continue independent work. Reclaim original only after verified fix done and unblock. Never fake dependency completion or circumvent permission denial. Escalate after retry cap.

Before blocking on a failed command, run `python .axonloop/axonloop.py commands diagnose LOG` (or let `commands run NAME` do it): it names the cause, the safe fix and the blocker kind. Order: diagnose, fix, retry once, park. Missing key or secret: `axonloop.py envfile need KEY --note "what for"`, block `--kind credentials` with the key name in the reason (the block lifts by itself once `.env` has a value), take another task. Missing tool, down service or network: `--kind external` with the tool or service name. Disk or memory: `--kind capacity`. Never loop on the same failure, never invent a secret, never kill a process you did not start.
