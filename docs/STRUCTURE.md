# Repository structure

```text
src/axonloop/        the engine package (installed per machine by `setup`; see HARNESS.md)
  cli.py paths.py     `python -m axonloop <cmd>`; engine and project discovery
  core/               plan engine and libraries (task manager, plan store, setup gate, perms, env files, project commands, blocker playbook, ...)
  scripts/            one module per command (`axonloop.py <cmd>` runs scripts/<cmd with - as _>.py)
  dashboard/          hub, per-project server, no-build frontend
  integrations/       Claude hooks and permission profiles
  catalog/            agents, skills, and the project AGENTS.md / CLAUDE.md templates
  docs/protocols/     agent procedures, copied into each project
  templates/ launcher/  config and input templates; the project launcher (axonloop.py) and shims
tests/                end-to-end tests: `python -m unittest discover -s tests`
tools/                maintainer scripts, not shipped (bump_version.py)
docs/                 user docs (this folder); docs/design/ holds UI design mockups, docs/top-10.md the research notes
axonloop.cmd axonloop   dev shims: run the engine from src/
AGENTS.md CLAUDE.md .claude/   maintainer setup for developing AxonLoop
pyproject.toml        package metadata (version mirrors src/axonloop/VERSION) and the CI-only ruff, mypy and coverage settings
```

**Imports.** `axonloop`, `axonloop.core`, `axonloop.scripts`, `axonloop.dashboard` and `axonloop.integrations` are regular packages. Modules import each other by full name (`from axonloop.core import registry`); nothing edits `sys.path` except the launchers and the `-c` bootstrap strings that start another engine. Each CLI command is a module in `scripts/` that `cli.py` runs as `__main__`.

The layout of an installed project, and how state is stored, is in [HARNESS.md](HARNESS.md). Only `src/axonloop/` ships; nothing else in this repo is installed into user projects. The repo's own `.axonloop/` (AxonLoop managing itself) is local and ignored.

A project's launcher is `.axonloop/axonloop.py`. Before 0.7.23 it was `.axonloop/fl.py`; that name stays as a small shim and the first command in an old project renames everything (originals saved under `.axonloop/backups/launcher-<time>/`).
