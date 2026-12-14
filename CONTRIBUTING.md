# Contributing to AxonLoop

AxonLoop favors small, measurable improvements over speculative features. Contributions should work for new and existing repositories without imposing a stack.

## Local workflow
1. Fork or branch from the current revision; install Python 3.10+ and Git.
2. Reproduce the issue or describe the proposed capability, including why existing behavior is insufficient. Check existing skills and scripts before adding another abstraction.
3. Run `python -m unittest discover -s tests -v` to establish a baseline. A default run skips the slow end-to-end tests and says how many; CI runs them with `AXONLOOP_FULL_TESTS=1`, so run that too before you push. `ruff check src tests tools` must pass (CI-only tool: `pip install ruff`).
4. Keep changes scoped. Add or update a test for behavior changes; cover invalid inputs, permission boundaries, concurrent writes and failure recovery where relevant. Never run destructive tests against a real user repository.
5. Update README, relevant user docs and the agent protocol/skill if the public contract changes. Use the README workflow below. Do not copy entire documentation into prompts.
6. Run the tests again, review `git diff`, and create a focused commit (`fix:`, `feat:`, `docs:`, `test:`, `refactor:`). Do not commit logs, local credentials, runtime backups or generated reports.
7. Open a pull request describing motivation, implementation, tests executed, unresolved gaps, compatibility and migration considerations. An independent reviewer should verify results; high-risk changes require security review.

## README maintenance workflow
- Treat CLI help, tests and actual implementation as the source of truth.
- When a change affects install, commands, agent behavior, settings, dashboard or permissions, update the matching README section and detailed docs in the same commit.
- Add new examples only if verified. Label optional capabilities and unverified integrations. Keep startup instructions short and put advanced material in `docs/`.
- Check that file paths and relative links exist, code samples run, and the limitations are still accurate. Update the changelog with user-facing changes and migration notes.

## Security and external skills
Do not submit secrets or exploit-ready details to a public issue. Report sensitive defects privately to the repository maintainer. External skills must have an identified upstream source, license, reviewed contents and exact version/revision; do not install unknown executable hooks automatically. Never weaken standard-mode permission boundaries for convenience.

## Code layout
Import by full package name (`from axonloop.core.task_manager import read`), never by bare module name, and never edit `sys.path` in engine code. `core/` holds libraries, `scripts/` one module per CLI command, `dashboard/` the hub and servers. See [docs/STRUCTURE.md](docs/STRUCTURE.md).

## Compatibility
Keep the Python dashboard dependency-free. Optional browser tooling must stay optional. Avoid OS-specific shell syntax in Python; validate changes on Windows and POSIX where practical. Core task management may use the standard library's embedded SQLite (a file, no server), but must not need a database server, a Node runtime, a third-party package or a background service.

Release: run `python tools/bump_version.py` (it updates `src/axonloop/VERSION`, `pyproject.toml`, the README badge and the CHANGELOG heading together; `tests/test_version_sync.py` fails if they drift), then fill in the CHANGELOG entry.

## License of contributions
AxonLoop is licensed under the MIT License (see [LICENSE](LICENSE)). By submitting a contribution you agree that it is licensed under the same MIT terms, and you confirm you have the right to do so. Do not submit code you do not have the right to contribute, or code under an incompatible license.
