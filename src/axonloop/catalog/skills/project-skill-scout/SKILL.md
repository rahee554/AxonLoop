---
name: project-skill-scout
description: "Skills and agents finder and suggester: search online for the best existing Claude Code skills, sub-agents, plugins and MCP servers for this stack, review them, download the winners into the repo (.claude/skills, .claude/agents) pinned, suggest the rest, or write custom ones. Step 8 of project-setup; re-run monthly."
---
Rules: `.axonloop/docs/protocols/skills.md`.

1. **Needs.** From the profile, `docs/REQUIREMENTS.md`, the stack tags and the plan, list concrete needs, such as "Laravel testing", "Rust async profiling", "MySQL migrations" or "browser checks". Skip needs that an installed skill or agent already covers.
2. **Search online.** Up to 3 candidates per need. For each, record the name, URL, last commit date, stars or maintainers, licence, and what it runs. Sources:
   - **Skills:** https://github.com/anthropics/skills, then curated skill and plugin marketplaces, then vendor repositories (for example a framework's own Claude/AI folder).
   - **Sub-agents:** public collections of Claude Code sub-agent definitions on GitHub (search "claude code subagents" plus the stack name), then vendor repositories.
   - **MCP servers:** the official MCP registry and https://github.com/modelcontextprotocol/servers.
3. **Review.** Post the shortlist to `/project-roundtable` with `research-agent`, `security-reviewer`, `critic-necessity` and one stack specialist. Each scores fit, quality, maintenance, licence and security from 0 to 5 and records it with `axonloop.py project decision`. The highest total wins. Any security FAIL disqualifies a candidate.
4. **Download and install.** The approval rules of the current mode apply.
   - Read every file of the winner. Nothing with install scripts, hooks or binaries runs unreviewed.
   - Pin an exact commit or version.
   - Copy skills to `.claude/skills/<name>/` and agents to `.claude/agents/<name>.md`. Adjust each to this project: commands, paths, model tier, links to project docs. Pin MCP servers in `.mcp.json`.
   - Record each install in `.axonloop/project/external-skills.json`: name, URL, commit or version, date, reason and reviewer.
5. **Suggest.** List the candidates that scored well but were not installed in `docs/SKILLS-SUGGESTED.md`, with what each would add and why it waits. The owner and later sessions can pick them up from there.
6. **Build.** When nothing scores 3 or more on fit, write the skill or agent yourself:
   - skills follow the skill-creator conventions: frontmatter `name` plus a trigger-rich `description`, one job, imperative steps, under about 60 lines, references in sibling files;
   - agents follow skill project-agents.
7. **Record.**
   - Run `axonloop.py learn add "skill/agent X fits Y (source URL)" --category tooling`.
   - During setup, also run `python .axonloop/axonloop.py project-setup record skills "installed ...; adapted ...; suggested ..."`.
8. **Re-scout** every 30 days through `/project-maintenance`. Check pinned items for updates and advisories, and upgrade only through steps 3 and 4.
