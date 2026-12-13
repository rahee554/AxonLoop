@AGENTS.md

## Claude Code
- Hooks run from `src/` (`src/axonloop/__main__.py hook ...`), so they keep working while the engine changes. A hook must never exit with code 2.
- Agents: coordinator, test-engineer, docs-engineer, frontend-engineer and security-reviewer, in `.claude/agents/`.
  - Use Sonnet for implementation and Opus for architecture or security.
- On Windows, write Python with the Write/Edit tools, not heredocs. Git Bash mangles backslashes.
