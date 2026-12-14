# Autonomous mode

The owner grants permissions once; after that agents never ask questions and work until the plan is finished.

## Owner, once
1. `python .axonloop/axonloop.py autonomy request` writes `.axonloop/project/autonomy-request.md`: what is needed and why.
2. Grant: `python .axonloop/axonloop.py autonomy grant edit shell agents web git-commit install containers` (or `--all`).
3. `python .axonloop/axonloop.py configure --mode autonomous --apply`, then start a new session.

Run unattended: click **Start working** on the dashboard or run `python .axonloop/axonloop.py runner start`. The runner keeps starting headless sessions (Claude Code or Codex) while work remains. It pauses after two sessions without plan progress, and stops when only owner-blocked work is left. Resolve owner blockers on the dashboard's Blockers page.

Revoke with `axonloop.py autonomy revoke NAME`; leave with `axonloop.py configure --mode standard --apply`.

## What it does
- **No prompts.** Granted tools are allowed. Everything else is refused immediately: deny rules plus the PermissionRequest hook. Nothing waits for a person.
- **Never allowed:**
  - force push, push to main, merge, tag, release or publish
  - hard reset, sudo, deleting outside the project
  - reading `.env` or key files directly (`axonloop.py envfile` does it for you and never prints a value)
  - production changes
- **No early stop.** At Stop, while ready or review tasks remain, the hook sends the agent back to `project-run`. If three stops in a row make no plan progress, the session may end; that guard stops endless loops.

## Agent rules
1. **Never ask the owner a question.** Choose the option that best matches scope and existing code. Record it with `axonloop.py project decision "..."` and continue.
2. **A refused action or owner-only need:** record a question with options and a recommendation (`axonloop.py project ask`), and block the task with `--kind owner-decision` (or `credentials` or `external`). Then take the next ready task. See [execution.md](execution.md) step 4.
3. **Missing work** becomes a task you add, delegate or do, then you resume (see [execution.md](execution.md)).
4. **Never ask about the plan itself:** review drain, triage, reopen, ordering, batch size. Decide and act. `axonloop.py answer next` gives the queue and the batch size.
5. **A refused claim returns `next_action`.** Do it, then claim again. For `review` (backlog over the cap), launch one reviewer agent per listed task, in parallel. Each reviewer runs the tests itself, then completes the task or reopens it with a finding.
6. **"Continue" or "launch N"** from the owner means: fill up to N parallel agents from `answer next`.
7. **Ask the owner only for protected decisions** (push, release, secrets, prod, money, deleting real data), with `axonloop.py project ask`. Keep working on everything else meanwhile.
8. **Stop only when** every task is done, cancelled or blocked on the owner. End with one report: what was done, what was tested, and what needs the owner.

## Env files and project commands
Agents cannot read or edit `.env`, so AxonLoop does it for them and never prints a value.
- **At session start** (autonomous mode) it creates `.env` from `.env.example`, adds keys the example gained, generates a Laravel `APP_KEY`, keeps `.env` out of git and tells you in the session context: what was created or added, placeholder values, a stale config cache, and `env_needs_owner_value` (keys that need a real secret).
- **You change env with `axonloop.py envfile`:** `need KEY --note "what for"` when the code needs a new variable (it goes into `.env.example` and `.env`), `set KEY --generate hex32`, `--stdin` or `--from-env NAME`, `sync`, `status`. A secret-looking key refuses a value on the command line. Never invent a secret: leave it empty and mock the service in tests.
- **Commands:** `axonloop.py commands check` says what each command needs (dependencies, `.env`, a database that is down, a tool that is not on PATH); `commands fix` does the auto-fixable part (installing needs the `install` grant or `--authorized`); `commands run NAME` runs a detected command with a log and, on failure, a diagnosis; `commands speed` lists speed-ups with their risk.
- **Files:** `fileops` for exact edits (`--dry-run` first, `batch` for many files at once); `manifest create` before a task and `manifest check --within <task files>` after it shows what really changed.

## When something blocks you
Order: **diagnose, fix, retry once, park.** Never loop on the same failure, never fake success, never kill a process you did not start.

| What stops a run | What happens |
|---|---|
| tool missing or not on PATH (php, composer, cargo, node) | `commands check` finds it in Laragon, XAMPP, `~/.cargo/bin`, Program Files and runs it by full path; installing needs the `install` grant |
| dependencies missing, stale autoloader, cached config older than `.env` | fixed and retried automatically (`commands fix`, or on a failed `commands run`) |
| `.env` missing, `APP_KEY` empty, a new key | `envfile sync` |
| a real secret is missing | one request to the owner: `envfile need KEY`, block the task `--kind credentials`, take another task. **The block lifts by itself** once the key has a value in `.env` |
| database or cache server down | named by `commands check`; run tests on SQLite in memory if the project allows it (`commands speed`), else block `--kind external` |
| locked file (Windows), network blip, out of memory | one automatic retry after a pause, or with fewer parallel jobs |
| port taken, disk full, linker or admin rights missing, git lock | the cause and the fix are named; park the task with the right kind and continue |

`axonloop.py commands playbook` lists every known blocker; `commands diagnose LOG` matches any log against it. An unknown failure: read the last 30 lines of the log, fix the cause, and record what you learned with `axonloop.py learn add`.
