# Skills: scouting, installing and learning

Read when choosing, installing or writing skills, and after each task.

- **Scout before writing.** `/project-skill-scout` searches official and curated sources, the roundtable scores fit/quality/maintenance/licence/security, the winner is installed pinned. Custom skills only when nothing fits.
- **Supply chain.** Read every file before install; never pipe a download into a shell; pin commit or version; record name, url, pin, date, reason and reviewer in `.axonloop/project/external-skills.json`. A security FAIL vetoes.
- **Lessons.** After each task, failure or review, record one short lesson: `axonloop.py learn add "text" --category workflow|owner-style|project|structure|errors|testing|performance|tooling --tags stack,area --kind worked|failed|convention --task ID` (category is required; failed tests, resolved blockers and owner decisions are captured automatically). Same text again raises confidence (dedupe).
- **At claim time** load only `axonloop.py learn list --tags <task tags> --limit 5`.
- **Distill** with `axonloop.py learn distill` during maintenance: fold repeated lessons into the matching skill, agent or AGENTS.md rule, then `axonloop.py learn refute ID`. Prune with `axonloop.py learn prune --apply`.
- **Re-scout** every 30 days during maintenance.
