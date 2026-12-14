---
name: project-agents
description: "Design the project's agent team: prune copied agents, tailor the kept ones to the stack, and write new specialist agents for each domain area, with model tiers and file ownership. Step 7 of project-setup; also use when the scope grows a new domain."
---

# Build the agent team for this project

1. **Map the work.** From `docs/REQUIREMENTS.md` and the profile, list the recurring work areas. Examples: framework integration, database pools, auth, CLI, provisioning, docs, tests, security review.
2. **Prune.** Delete each copied agent in `.claude/agents/` that no work area needs.
3. **Tailor.** Edit each kept agent:
   - its `description` names this project's domain;
   - its body lists the real commands (build, test, lint), the docs to read first, the directories it owns and the ones it must not touch;
   - its `model` tier fits the work: `haiku` for inventory, formatting and simple tests; `sonnet` for implementation; `opus` for architecture, concurrency, security and final acceptance.
4. **Create.** Write `.claude/agents/<area>-engineer.md` (or `-reviewer.md`) for each area with no agent. Use this frontmatter:
   ```
   ---
   name: <area>-engineer
   description: "<one job, the trigger for picking this agent>"
   tools: Read, Glob, Grep, Edit, Write, Bash
   model: sonnet
   ---
   ```
   - The body covers the job, owned files, required docs, its test command, and the evidence to hand back: task ID, files changed, test output.
   - Reviewers get `tools: Read, Glob, Grep` only. They never get Write or Edit.
5. **Check.** No two agents share a description. Every planned task's `model` has an agent that fits it.
6. **Record.**
   - Run `python .axonloop/axonloop.py project-setup record agents "wrote ...; adjusted ...; removed ..."`.
   - Add a lesson for any reusable pattern: `axonloop.py learn add "..." --category structure`.
