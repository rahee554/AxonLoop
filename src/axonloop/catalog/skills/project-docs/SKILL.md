---
name: project-docs
description: "Write and maintain the project's docs against verified code: README, an easy user GUIDE, ARCHITECTURE, FILESTRUCTURE, LOGIC, API, RUNBOOK, ONBOARDING, CHANGELOG. Use after every feature task, for docs tasks in the plan, and when the owner asks for documentation."
---
User docs live in `docs/` and in the root README. Agent docs stay in `.axonloop/`. Never document planned work as working, and never claim that unrun tests pass. Templates are in `templates/` next to this file: copy one, then fill it.

## The doc set every project has
| File | Reader | Template | Content |
|---|---|---|---|
| `README.md` | everyone | `README.md` | what it is in 2 sentences, a feature list, install, quick start, links to every doc below |
| `docs/GUIDE.md` | users, non-experts | `GUIDE.md` | **easy language**: what the project does and for whom; each feature with a real example; install and setup step by step; everyday tasks; configuration in a table; troubleshooting; FAQ; glossary |
| `docs/ARCHITECTURE.md` | developers | from project-architect | components, data flow, dependencies, trust boundaries |
| `docs/FILESTRUCTURE.md` | developers | `FILESTRUCTURE.md` | every folder and key file: what it holds and when you touch it |
| `docs/LOGIC.md` | developers, reviewers | `LOGIC.md` | each core flow as steps plus a diagram, business rules, states, errors, and the files that implement each |
| `docs/API.md` | integrators | - | each public endpoint, command or function: signature, parameters, errors, an example. Generate from code or OpenAPI where possible |
| `docs/RUNBOOK.md` | operators | - | start, stop, config, logs, health checks, backup and restore, common failures and fixes |
| `docs/ONBOARDING.md` | new contributors | - | dev setup, test commands, workflow, where things live |
| `CHANGELOG.md` | everyone | - | a Keep a Changelog entry in the same reviewed task |

## Writing rules for easy docs
- Write for the reader in the table. In GUIDE.md use short sentences and plain words, explain every term once (glossary), and lead with what the user wants to do, not how the code is built.
- Every command and example is real and was run. Paste the real output, shortened.
- Each page starts with a 2 to 3 sentence summary and has a contents list when it is longer than about 60 lines.
- Use diagrams (mermaid) for flows and tables for options. No walls of text.
- Use relative links only, and include no secrets, personal paths or drive letters.

## When
1. **During setup (project-architect):** ARCHITECTURE, FILESTRUCTURE and LOGIC are written, and GUIDE and README get a first draft with `(planned)` features.
2. **After every feature task:** update the GUIDE section for that feature, LOGIC for changed flows, FILESTRUCTURE for new folders, API for changed interfaces, and the CHANGELOG. Do this in the same task, or as its follow-up task (`axonloop.py project followup ID "docs for X"`).
3. **Before a release:** read every doc against the code and fix drift. The docs-engineer or `critic-maintainability` reviews docs tasks like any other task.

## Verify
Before writing, read the changed interfaces, the real CLI `--help` output, route definitions, config files and `axonloop.py answer testing`. Run the documented commands in a safe temp environment. After writing, check that every relative link resolves and every code block matches a real command.
