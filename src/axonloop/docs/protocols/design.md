# Design: architecture docs and the ponytail pass

Read when onboarding, planning, or before a large task.

- **Order at onboarding:** profile -> `/project-architect` (docs + ADRs) -> draft plan -> `/project-ponytail` on the draft -> import -> validate. No code before the docs and the critiqued plan exist.
- **Doc set:** `docs/ARCHITECTURE.md`, `docs/FILESTRUCTURE.md` (or an existing `STRUCTURE.md`), `docs/LOGIC.md`, ADRs, `docs/BEST-PRACTICES.md` (skill project-architect); `docs/GUIDE.md` and `README.md` for users (skill project-docs, which also has the templates). The setup gate checks them.
- **Docs are evidence-based.** Every component, path and version comes from the code, manifests or a cited source. Unbuilt parts say `(planned)`.
- **Docs stay current.** Every feature task updates GUIDE, LOGIC, FILESTRUCTURE, API and the CHANGELOG for what it changed, in the same task or as a follow-up.
- **Research** uses primary sources (official docs, release notes, advisories) for the locked version, with URL and date. Third-party skills follow `project-research`.
- **ADRs** are numbered, append-only; a change supersedes the old ADR. Each is recorded with `axonloop.py project decision`.
- **Ponytail verdicts:** keep / simplify / merge / drop / defer, one reason each, applied only through `axonloop.py project`. Cost notes cover complexity, memory, CPU, I/O and bundle size; unmeasured numbers say `unmeasured`.
- **Triggers in project-run:** risk high or critical, more than ~5 files, a new dependency, service, cache or queue.
- **Never** trade away acceptance, security, accessibility, error handling or tests for speed or size.
