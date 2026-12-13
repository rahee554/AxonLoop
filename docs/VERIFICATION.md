# Verification for v0.2.0

Run `python -m unittest discover -s tests -v` and `node --check src/axonloop/dashboard/frontend/js/main.js` (Node optional; only for the syntax check).

The inherited suite verifies dependency DAGs, task quotas, ownership, test/review/commit gates, backup cleanup, maintenance, dashboard settings API, adoption and permission profiles. New tests exercise native hook payload ingestion, separate sessions, agent stop/session-end reconciliation, sensitive payload exclusion, SSE, clean installation with exactly three entries, conflict preservation and legacy plan migration.

Not end-to-end verified: authenticated Claude execution, Windows launchers, live Playwright screenshots, VM/Docker/WSL cross-compilation, hosted GitHub CI and remote agent controls. Agent definitions are workflow instructions; they do not prove model availability or enforce API-level budget limits.
