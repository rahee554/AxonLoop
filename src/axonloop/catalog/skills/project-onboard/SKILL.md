---
name: project-onboard
description: "Onboard a new or existing project. Since 0.7.3 this is the gated project-setup procedure: follow skill project-setup step by step, then run."
---

Onboarding is the **project-setup** skill. Open `.claude/skills/project-setup/SKILL.md` and follow it from the first open step:

```
python .axonloop/axonloop.py project-setup status
```

Every step is mandatory and runs in order. AxonLoop refuses `project claim` and `runner start` until `python .axonloop/axonloop.py project-setup complete` succeeds. In autonomous mode, ask nothing. Decide, record a `decision`, and continue (`.axonloop/docs/protocols/autonomy.md`). When setup is complete, continue straight into **project-run**.
