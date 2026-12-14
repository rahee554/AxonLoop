# AxonLoop MCP server

`axonloop.py mcp` is a stdio MCP server (server name `axonloop`) with 32 tools. Writes go through the same validated commands as `axonloop.py`; agents never edit `plan.json`. Without MCP, agents fall back to `axonloop.py` ([commands.md](../src/axonloop/docs/protocols/commands.md)).

## Registration

| Client | How | Result |
|---|---|---|
| Claude Code, automatic | `axonloop install DIR --apply`, `axonloop.py update apply`, `axonloop.py doctor`-fix (`doctor_fix apply=true`) | `.mcp.json` gets `mcpServers.axonloop` = `python .axonloop/axonloop.py mcp`; other servers are kept; an unreadable `.mcp.json` is left alone |
| Claude Code, manual | `claude mcp add axonloop -- python .axonloop/axonloop.py mcp` (run in the project) | same server, local to Claude's config |
| Claude Code, approval | `axonloop.py configure --apply` approves the server in `.claude/settings.json` | no prompt on first use |
| Codex | add to `~/.codex/config.toml`: `[mcp_servers.axonloop]`, `command = "python"`, `args = [".axonloop/axonloop.py", "mcp"]` (start Codex in the project root) | same tools; Codex does not read `.mcp.json` (not tested here) |
| This repo (engine source) | root `.mcp.json` runs `python src/axonloop/__main__.py mcp` | works from source, with no global engine |

Installed `.mcp.json` entry:
```json
{"mcpServers": {"axonloop": {"command": "python", "args": [".axonloop/axonloop.py", "mcp"]}}}
```

## Verify

| Check | Command or page | Expect |
|---|---|---|
| doctor | `python .axonloop/axonloop.py doctor` | no `mcp` warning; otherwise it prints `axonloop.py update apply` as the fix |
| dashboard | **Status** page, MCP card | `.mcp.json` registered, "Answers initialize: Yes" |
| Claude | `claude mcp list` | `axonloop` connected |
| raw call | `echo '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"t","version":"1"}}}' \| python .axonloop/axonloop.py mcp` | one JSON line with `"serverInfo":{"name":"axonloop","version":"<engine>"}` |

## Tools

Writes = changes the plan or project state. Reads are safe to call any time.

| Tool | W | Purpose |
|---|---|---|
| `plan_goal` | W | Goal to tasks. With `tasks[]`: validate and import (`dry_run` to check only) and record the goal as a decision; without: return plan context and the task template |
| `split_task` | W | Split a planned task into 2-10 parts; dependents move to the parts, the original is cancelled |
| `estimate` | | Effort in agent-hours from scope, calibrated by finished tasks; omit `ids` for the whole plan |
| `critical_path` | | Longest chain of unfinished tasks, with effort |
| `forecast` | | Finish forecast from recent throughput and the critical path (`days`, default 14) |
| `prioritize` | W | Suggest priorities 0-100 from what each task unblocks, critical path and risk; `apply=true` writes them |
| `merge_duplicates` | W | Find duplicate open tasks; `apply=true` (or explicit `pairs`) merges later into earlier |
| `rephase` | W | Move tasks to another phase (`moves[]` of `id`, `phase`) |
| `assign` | W | Set the model tier (haiku, sonnet, opus) of planned or blocked tasks |
| `review_backlog` | | Tasks waiting for review: age, passing and failing reviews, what each needs next |
| `next_work` | | Prioritized queue to start without asking the owner: reviews first when over the cap, stale recovery, self-fixable blockers, ready tasks, each with a reason, plus a parallel batch size |
| `triage_findings` | W | List open findings; or triage (confirm/dismiss, optional fix task) or verify one |
| `resolve_blockers` | W | List blocked tasks by kind; or unblock one with a resolution. Owner-only kinds (owner-decision, credentials, external) need `by=owner` |
| `recover_stale` | W | Find tasks stuck running or in review; `apply=true` returns stale running tasks to planned (lease dropped) |
| `doctor_fix` | W | Health check; `apply=true` makes safe repairs (regenerate settings and hooks, register this MCP server) |
| `health` | | Progress, warnings, stale work, review backlog, duplicates, critical path |
| `risks` | | Ranked risks: stale work, owner waits, review backlog, failing tests, open findings, bottlenecks |
| `bottlenecks` | | Unfinished tasks that hold up the most others |
| `velocity` | | Throughput, cycle and review time over a window |
| `drift` | | Where plan and reality disagree: done without commit, stale tests, changes outside any open task |
| `report` | | Short markdown status report: progress, forecast, risks, critical path, latest decisions |
| `search` | | Literal case-insensitive search of plan, docs and code (`scope`, `limit`) |
| `research_note` | W | `action=add` stores a note (topic, text, sources, tasks); `action=list` returns notes |
| `learn_add` | W | Record a lesson (max 300 chars, required category); repeating it raises confidence |
| `learn_list` | | Most relevant lessons by category and tags, highest confidence first |
| `learn_summary` | | Per-category counts, 1-3 summary lines and trend (cached; `refresh`) |
| `learn_distill` | | Repeated or confident lessons: candidates to fold into skills, agents or AGENTS.md |
| `runner` | W | `start` (optional `focus` task ids, `runtime`), `stop`, `status` |
| `ask` | W | Ask the owner a structured question (2-4 options, recommendation); block linked tasks with kind owner-decision |
| `answer` | W | Answer an open question by choice index and/or text; records a decision and unblocks linked tasks |
| `task_start` | W | Claim a ready task; returns the lease, the task and its lessons |
| `task_finish` | W | Under a lease: `submit` (evidence required, goes to review), `release`, or `block` (reason, kind, fix task) |

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `claude mcp list` shows failed | `python` not on PATH, or `.mcp.json` missing | `python .axonloop/axonloop.py update apply`; run `python .axonloop/axonloop.py mcp` by hand: it should wait on stdin silently |
| Tools do not appear | session started before registration, or server not approved | `axonloop.py configure --apply`, then start a new Claude session |
| Doctor warns `mcp` | `axonloop` missing from `.mcp.json` | `axonloop.py update apply` (or `doctor_fix`) |
| `AxonLoop engine X is not installed` | pinned engine missing | `axonloop setup` in the AxonLoop repo, or `axonloop.py vendor` ([INSTALL.md](INSTALL.md)) |
| Codex sees no tools | Codex ignores `.mcp.json` | add the `[mcp_servers.axonloop]` block above |
| `.mcp.json` unreadable | invalid JSON; install leaves it alone | fix the JSON, then `axonloop.py update apply` |
| Tool error text | the same validation as `axonloop.py` (for example Invalid running lease) | fix the input; the tool never edits `plan.json` |
