# Repository structure

```text
src/axonloop/        the engine package (installed per machine by `setup`; see HARNESS.md)
  cli.py paths.py     `python -m axonloop <cmd>`; engine and project discovery
  core/ scripts/      plan engine and one script per command
  dashboard/          hub, per-project server, no-build frontend
  integrations/       Claude hooks and permission profiles
  catalog/            agents, skills, and the project AGENTS.md / CLAUDE.md templates
  docs/protocols/     agent procedures, copied into each project
  templates/ launcher/  config and input templates; fl.py and the project shim
tests/                end-to-end tests: `python -m unittest discover -s tests`
docs/                 user docs (this folder)
axonloop.cmd axonloop   dev shims: run the engine from src/
AGENTS.md CLAUDE.md .claude/   maintainer setup for developing AxonLoop
pyproject.toml        package metadata (version mirrors src/axonloop/VERSION)
```

The layout of an installed project, and how state is stored, is in [HARNESS.md](HARNESS.md). Only `src/axonloop/` ships; nothing else in this repo is installed into user projects. The repo's own `.axonloop/` (AxonLoop managing itself) is local and ignored.
