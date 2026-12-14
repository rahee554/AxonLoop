# Developing AxonLoop

This repo is the AxonLoop **engine**, not a project template. Engine code: `src/axonloop/` ([layout](docs/STRUCTURE.md)).

## Always
1. Start with `python .axonloop/axonloop.py answer summary`. The plan is local and ignored. If `.axonloop/` is missing, run `axonloop.cmd install . --apply`.
2. Change the plan only through `axonloop.py project`. Never open or edit any `plan.json`.
3. Run tests: `python -m unittest discover -s tests`. For frontend changes, also run `node --check` on the changed JS.
4. Release rule: every change batch bumps the patch version (0.7.x) in `src/axonloop/VERSION`, `pyproject.toml` and `CHANGELOG.md`.
5. Before committing:
   - run `axonloop.cmd clean-stray --delete`;
   - `git add` explicit paths, never `-A`;
   - never push without the owner.
6. Never touch real user projects. Test in temp folders with `AXONLOOP_HOME` set to a temp dir.

## Commands
| Need | Run |
|---|---|
| engine from source | `axonloop.cmd <cmd>` (sh: `./axonloop`) = `python -m axonloop` with `src` on the path |
| install engine globally | `axonloop.cmd setup` |
| add AxonLoop to a project | `axonloop.cmd install DIR [--apply] [--vendored]` |
| everything else | `axonloop.cmd help`; the protocols are in [commands.md](src/axonloop/docs/protocols/commands.md) |

Project protocols for agents using AxonLoop: `src/axonloop/docs/protocols/`. Roles for this repo: `.claude/agents/`.
