# Runtimes: Claude Code, Codex, Cursor, Gemini and others

Read when you are not Claude Code, or when you map roles to models.

## How each runtime finds the instructions
| Runtime | Reads |
|---|---|
| Claude Code | `.claude/CLAUDE.md` (imports `AGENTS.md`), agents, skills, hooks, settings |
| Codex, Cursor, Copilot, Jules, Amp, Aider | `AGENTS.md` |
| Gemini CLI | `GEMINI.md`, or set `contextFileName` to `AGENTS.md` |

## Skills and roles without native support
- **Skills:** open `.claude/skills/<name>/SKILL.md` and follow it.
- **Roles:** open `.claude/agents/<name>.md` and use its text as the sub-agent brief.
- **Model tiers:** map `haiku` / `sonnet` / `opus` to your own cheap / standard / strongest models.
- **No sub-agents?** Perform roles one after another yourself. Keep implementation and review as separate passes, and never be the only reviewer of your own work when another agent is available.

## Report activity so the dashboard shows you
Claude Code reports through hooks. Other runtimes run:

```sh
python .axonloop/axonloop.py agents session-start --runtime codex --session <id>
python .axonloop/axonloop.py agents start --runtime codex --session <id> --agent <agent-id> --type <role>
python .axonloop/axonloop.py agents beat  --runtime codex --session <id> --agent <agent-id> --tool <tool>
python .axonloop/axonloop.py agents stop  --runtime codex --session <id> --agent <agent-id>
python .axonloop/axonloop.py agents session-end --runtime codex --session <id>
```

- Use one stable session ID per conversation.
- Use the role name as `--type`.
- Report only real activity.

## Several agents at once, several projects
- **Many runtimes in one project:** they share one task store. Claims, leases and file ownership stop two writers from touching the same files. Claim before editing; never work on a task you didn't claim.
- **Many projects on one machine:** each project has its own plan, state and dashboard port. `axonloop.cmd projects` lists them all from `~/.axonloop/projects.json`.
