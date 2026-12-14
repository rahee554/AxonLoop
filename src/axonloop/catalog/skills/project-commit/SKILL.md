---
name: project-commit
description: "Create scoped task or batch commits and retain backups until verified."
---

Read git.md. Inspect status and diff before commit; confirm only approved task changes. Do not use blanket staging or force operations. Run axonloop.py quality commit with explicit IDs and message. Respect manual mode. Precommit maintenance protects retained snapshots. Verify commit SHA and tests; cleanup only after gate. On failure keep backups and report. Never push without separate authorization.

Before staging, `python .axonloop/axonloop.py manifest check --within <the task's files>` (after a `manifest create` at claim) lists files changed outside the task's scope; investigate them instead of staging. Line-ending-only changes are reported separately: revert those.
