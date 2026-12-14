# Execution: keep going, supervise, never stop halfway

Read when you run or coordinate work (`project-run`).

## Every agent is a supervisor of its own task
When a task depends on work that does not exist yet, that missing work is **your job to organize**, not a reason to stop.

1. **Missing code, backend, test, fixture or follow-up task:**
   - Create the scoped task: `axonloop.py project import` with deps, files and acceptance.
   - Attach it as a dependency: `axonloop.py project attach-dep`.
   - Delegate it to a sub-agent if your runtime can spawn one and quota/depth allow. Otherwise do it yourself next.
   - When the hand-back arrives, verify it and **resume your original task**.
2. **Several independent gaps:** launch several sub-agents in parallel, one per gap, with disjoint files. Keep working on the parts of your task that don't depend on them.
3. **Needs a VM, a service or another environment:**
   - Run it if the environment exists and policy allows.
   - Otherwise build and test everything up to that point against the documented interface.
   - Register the environment run as its own task, and continue.
4. **Needs an owner decision:**
   - Check `axonloop.py answer policy` and the decision log first. Most "decisions" are already answered.
   - If not, pick the safest **reversible** default and record it with `axonloop.py project decision "default X because Y; revisit if Z"`. Continue.
   - Stop only for choices that are irreversible, cost money, touch production or security policy, or contradict the user's stated scope. Even then, do all the other ready work first.
   - For those, ask the owner once, in a structured way:
     ```
     axonloop.py project ask "Question?" --option "A" --option "B" --option "C" --option "D" --recommend 0 --task ID[,ID] --context "trade-offs"
     axonloop.py project block ID LEASE "waiting on Q-NNNN" --kind owner-decision
     ```
     Add `--owner-only` when only a person can answer (money, credentials, legal, production impact). Every other question is answered by the decision supervisor, or by your `--recommend` option within minutes (and at once when more than `decisions.max_open_questions` are open), so a question never stalls work: keep going on the recommended option while you wait.
     Give 2 to 4 concrete options, mark the best one with `--recommend`, and put the trade-offs in `--context`. The dashboard always adds "Other" so the owner can write their own answer. Then continue with other work. The owner answers on the dashboard's **Owner decisions** page. The answer is stored as an owner decision, linked to the question and tasks, and the tasks are unblocked automatically. Never ask in chat.

## Name every sub-agent after its task
The Agent `description` is `<TASK-ID> <3-5 word task title>`, for example `SNX-BE-022 Add invoice export`. Never "Work AxonLoop task". Pick the specialist agent that fits the task (backend-engineer, test-engineer, ...); otherwise use `implementer-quick`, `implementer` or `implementer-deep` by difficulty. Model and effort come from the agent file, never from its name.

## When "not launched" is acceptable
A task may stay unlaunched only with a concrete, recorded reason that no agent can resolve:
- an irreversible owner decision;
- missing credentials or hardware that only the owner has;
- a hard quota or capacity limit;
- an external service outage.

"Not built yet", "follow-up still has to be created" and "needs a test run" are **work items, not reasons**. Turn them into tasks and run them.

## Hand-backs
- A sub-agent returns: task ID, changed files, tests run with real results, blockers created. Nothing is assumed done without evidence.
- The parent verifies the result and updates task state through the CLI, then continues the parent task in the same session.
- A failed or partial hand-back means:
  1. create a fix task, or retry within the retry budget;
  2. continue other ready work;
  3. never abandon the parent task silently.

## Loop for coordinators
1. Run `axonloop.py answer health`: act on warnings first (stale work, review backlog, duplicates).
2. Run `axonloop.py answer next`: assign ready tasks with disjoint files, up to the quota (a ceiling, not a target).
3. On each hand-back: verify, review, complete, commit the batch.
4. When nothing is ready:
   - look at the bottlenecks and the critical path;
   - turn every blocker into work (step 1 of the supervisor rule above);
   - stop only when every remaining item has an acceptable recorded reason from the list above.
5. Report in two lines: what ran, and why anything didn't, naming the exact recorded reason.

## Limits that still apply
Spawn depth, model quotas, file ownership and the retry budget come from `environment.json`. If you cannot spawn, do the work sequentially yourself. Do not spawn more agents to get around a limit.
