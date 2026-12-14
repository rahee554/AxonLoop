# AxonLoop: Claude Code

@../AGENTS.md

## Claude Code specifics
- **First:** `/project-setup` until `python .axonloop/axonloop.py project-setup complete` succeeds. Never skip a step.
- **Skills are slash commands:** `/project-setup`, `/project-analyze`, `/project-update`, `/project-agents`, `/axonloop-audit` (repair an existing install), `/project-decide` (autopilot decisions; the decision-supervisor agent), `/project-onboard`, `/project-run`, `/project-status`, `/project-migrate`, `/environment-setup`, `/project-testing`, `/project-architect`, `/project-ponytail`, `/project-docs`, `/project-skill-scout`.
- **Model choice:**
  - Coordinator: the main session (Opus).
  - Haiku: inventory and mechanical work.
  - Sonnet: implementation.
  - Opus: architecture, UI and security.
  - Pick specialists from `.claude/agents/`.
- **Sub-agents** get a task ID, scope, acceptance criteria and exact files. If a sub-agent cannot spawn more agents, it hands the missing work back to you; you launch it and resume the parent. See [execution.md](../.axonloop/docs/protocols/execution.md).
- **Hooks** record sessions and sub-agents for the dashboard, and the Bash guard asks before suspicious shell commands. Never change permission modes to get past a denial.
