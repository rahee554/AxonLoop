# Screenshots

Screenshots of the AxonLoop dashboard, taken from the hub at `http://127.0.0.1:8765/` (local, no token needed) with a RustPanel project open. Files live in [screenshots/](screenshots/).

Version shown: **0.6.10**.

## Overview

![Overview of RustPanel in the hub](screenshots/hub-rustpanel-overview-v0.6.10.png)

The overview shows the progress ring, the ready, running, in-review, blocked and waiting counts, plan health, the review backlog, bottlenecks and the critical path. The header shows the project name, engine version and mode.

Earlier capture at a different window size: [hub-rustpanel-overview.png](screenshots/hub-rustpanel-overview.png).

## Timeline

![Timeline (Gantt) for RustPanel](screenshots/rustpanel-timeline.png)

Gantt view of task start times and durations, coloured by status: done, in review, running, blocked, ready and waiting. The red "now" line marks the present. The Dependencies view on the same page shows the task graph.

## Board

![Board for RustPanel](screenshots/rustpanel-board.png)

Kanban columns for planned, running, review, blocked and done. Status changes still go through the agent CLI with evidence.

## Agents

![Agents for RustPanel](screenshots/rustpanel-agents.png)

Live agent sessions grouped by runtime, with capacity per model tier (haiku, sonnet, opus) and the agent roster.

## Quality

![Quality for RustPanel](screenshots/rustpanel-quality.png)

Registered tests, their results and coverage gaps.

---

To retake these, open the hub, open the project from the switcher (Ctrl+K), and capture the page. Keep the file names above so the links keep working.
