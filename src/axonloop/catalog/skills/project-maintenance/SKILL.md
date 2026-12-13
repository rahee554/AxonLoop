---
name: project-maintenance
description: "Inspect logs, clean generated artifacts and detect stray empty files safely."
---

Run fl.py maintenance to evaluate retention policy. Default stray report, explicit opt-in delete. Review candidate names; preserve legitimate empty markers, Gittracked/ignored files, active tasks, snapshots, symlinks. Use fl.py clean-stray for explicit check. Never clean unrelated artifacts or production data. Inspect recent failure logs selectively, avoid secret exposure. Verify that only intended files were deleted. No detached process installed. Also: `fl.py learn distill` then fold repeated lessons into skills/agents/AGENTS.md, `fl.py learn prune --apply`, and every 30 days `/project-skill-scout` re-scout.
