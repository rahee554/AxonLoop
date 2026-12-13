---
name: project-blocker
description: "Resolve task blockers through scoped delegation and dependency graph updates."
---

Read task status. Distinguish missing information, dependency, code defect, environment and permission denial. If fix is in scope, create a small fix task with independent file ownership and acceptance; mark original blocked and attach fix dependency. Launch nested blocker-resolver only if quota/depth and file ownership permit; otherwise tell coordinator. Continue independent work. Reclaim original only after verified fix done and unblock. Never fake dependency completion or circumvent permission denial. Escalate after retry cap.
