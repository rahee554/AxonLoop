---
name: laravel-workflow
description: "Develop Laravel PHP and hybrid Rust applications with correct framework conventions."
---

Inspect composer.lock, artisan, Laravel and PHP versions, routes, models, middleware, policies, queues, migrations and frontend. Use existing Pint/Pest/PHPUnit commands and isolated database. Validate and authorize on server; avoid N+1, check transactions, queues, caching and rollback. For Rust service/extension document and test boundaries, auth, serialization, timeout, failures and deployment. Use existing framework primitives before custom code.

Autonomous work: run `python .axonloop/axonloop.py commands check` first. It says whether `vendor/`, `.env`, `APP_KEY`, the database and a stale `bootstrap/cache/config.php` stand in the way, and `commands fix` repairs what is safe. You cannot read `.env`: use `axonloop.py envfile status|sync|need KEY --note "why"|set KEY --generate hex32`; never put a secret on a command line and never invent one (mock the service in tests; the owner fills `env_needs_owner_value`). Run tests through `axonloop.py commands run test` (parallel when paratest is installed; a failure comes back with its cause). A cached config freezes `env()`: in development run `commands run clear-cache`. `commands speed` lists the Laravel speed-ups: optimised autoloader (safe), SQLite in-memory tests and paratest (check that no test needs MySQL-only SQL). On a server that is down or a missing PHP extension, block with `--kind external` and move on.
