---
name: project-testing
description: "Generate stack-aware test inventory and run actual verification commands."
---

Read testing.md. Detect current framework, CI and exact project commands. Baseline; map acceptance to unit/integration/e2e/security/performance/manual checks. Register actual argv and explicit test/source/config inputs, then use axonloop.py quality run. Record failures, unsupported/manual tests and evidence; fix and rerun. Do not report coverage without measured output. Keep tests focused and run full relevant regression after integration.

Run the project's own test command through `python .axonloop/axonloop.py commands run test` (it checks what is needed, keeps a log, and returns the cause of a failure); register that same argv with `quality register`. `commands check` first tells you when a database, `.env` or dependency is missing so a failure is a real failure.
