---
name: project-testing
description: "Generate stack-aware test inventory and run actual verification commands."
---

Read testing.md. Detect current framework, CI and exact project commands. Baseline; map acceptance to unit/integration/e2e/security/performance/manual checks. Register actual argv and explicit test/source/config inputs, then use axonloop.py quality run. Record failures, unsupported/manual tests and evidence; fix and rerun. Do not report coverage without measured output. Keep tests focused and run full relevant regression after integration.
