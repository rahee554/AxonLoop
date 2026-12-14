---
name: project-research
description: "Find current official docs and vetted skills, compare versions and dependencies."
---

Use current official docs, release notes, and package registry. Identify existing locked versions first; latest is not always compatible. For third-party skills inspect upstream repository, exact commit, license, skill body, hooks/installers, network and permissions. Record source and pin in .axonloop/project/external-skills.json; request approval before installation, never pipe curl into shell. Prefer native custom skills over duplication. Ponytail source: https://github.com/DietrichGebert/ponytail; official skill examples https://github.com/anthropics/skills. Apply project-ponytail; no external executable required. Missing recurring knowledge: write a new `.claude/skills/<name>/SKILL.md` at runtime (frontmatter name + description, one job, under 40 lines) and record it with `axonloop.py project decision`.
