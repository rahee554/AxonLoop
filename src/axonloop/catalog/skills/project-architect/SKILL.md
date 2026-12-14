---
name: project-architect
description: "Analyse the code or goal, research current best practices, and write the project's design docs: ARCHITECTURE.md, FILESTRUCTURE.md, LOGIC.md, ADRs and BEST-PRACTICES.md, plus the first draft of the user GUIDE.md. Then turn gaps into plan tasks. Step 9 of project-setup; re-run after large changes."
---
Run this with the `architect` agent (Opus). Rules: `.axonloop/docs/protocols/design.md`. Templates: `.claude/skills/project-docs/templates/`.

1. **Evidence.**
   - Read `axonloop.py project scan`, `axonloop.py answer tree --limit 40`, the manifests, lockfiles, entry points and CI.
   - For a new project, read `docs/REQUIREMENTS.md` and the profile.
   - Note the exact language, framework and tool versions.
2. **Research.** For each core technology, search the web for the official docs, release notes and security advisories of the *locked* version. Prefer primary sources. Keep one line, a URL and a date per finding, at most 10 sources.
3. **Write the design docs.** Create them, or update them in place. Never describe code that does not exist; mark unbuilt parts `(planned)`. Each doc has a one-paragraph summary at the top that a newcomer can read in 30 seconds.

| File | Must contain |
|---|---|
| `docs/ARCHITECTURE.md` | purpose; components table (name, responsibility, path); one mermaid `flowchart` of the data flow; one `sequenceDiagram` of the main request or command; external dependencies with versions; trust boundaries and where secrets live; deployment shape |
| `docs/FILESTRUCTURE.md` | the file tree (2 to 3 levels) with **one line per folder and key file** saying what it holds and when you touch it; where tests, config, migrations and docs live; naming conventions; `current -> target` for planned moves. A project that already has `docs/STRUCTURE.md` keeps that name; do not create both |
| `docs/LOGIC.md` | how the project works inside, in plain language: each core flow as numbered steps plus a mermaid diagram (sequence or state); business rules and invariants (the "always" and "never" rules); state machines and lifecycles; error handling and retries; concurrency and ordering; the files that implement each flow |
| `docs/DECISIONS/ADR-NNN-slug.md` | one per significant choice: Status, Context, Decision, Alternatives (and why each was rejected), Consequences. Never rewrite an accepted ADR; supersede it |
| `docs/BEST-PRACTICES.md` | stack rules grouped as Must / Should / Avoid, each with the version it applies to and a source URL; covers build, test, security and performance |
| `docs/GUIDE.md` (first draft) | the user guide outline from the project-docs template: what it is, who it is for, the features (mark `(planned)`), install, first use. project-docs completes it as features land |

4. **Cross-link.** The README links every doc. Each doc links its neighbours instead of repeating them. Each doc stays under about 150 lines; split by topic (for example `docs/logic/billing.md`) instead of growing one file.
5. **Gaps to plan.** Diff the current code against the docs. Each gap becomes a task (why, acceptance, files, model, risk) in a JSON array.
   - Include a docs task per feature: "update GUIDE/LOGIC/API for X".
   - Run `/project-ponytail` on the array, then `axonloop.py project import gaps.json` and `axonloop.py project validate`.
   - Record each ADR with `axonloop.py project decision "ADR-NNN: ..."`.
6. Re-run after large changes and update only the affected sections.
