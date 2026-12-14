---
name: project-ponytail
description: "Necessity and optimization critique of a task, a plan or a diff: YAGNI, simpler/existing solution, CPU, memory, I/O and bundle cost; verdicts applied through axonloop.py project."
---
Ponytail pass (inspired by https://github.com/DietrichGebert/ponytail). Rules: `.axonloop/docs/protocols/design.md`. Never weaken acceptance, security, accessibility, error handling or tests to save cost.

**When.** Onboarding: on the draft plan before import/approval. project-run: before claiming a task with risk high/critical, more than ~5 files, a new dependency, service, cache or queue. Review: as `critic-necessity` on diffs.

**Per task, answer in one line each:**
1. *Needed?* Which requirement or acceptance does it serve? None -> drop. Not now -> defer.
2. *Existing?* Standard library, framework primitive, current code, config, or a maintained package already does it? Use the web for current options and their versions.
3. *Simpler?* Smallest design that meets acceptance; fewer files, layers, dependencies.
4. *Cost.* Time complexity of hot paths and data size; memory (copies, caches, unbounded buffers); CPU; I/O (N+1, chatty calls, sync disk/network in loops); bundle/binary size and cold start. Estimate; mark `unmeasured` when no data.
5. *Cheaper design.* Concrete alternative and its trade-off.

**Verdicts:** `keep` | `simplify` (rewrite acceptance/files) | `merge` (into task X) | `drop` | `defer` (lower priority, dep on later milestone).
Output a compact table: task | verdict | reason | cost note. Then apply:
- simplify/merge: edit through `axonloop.py project import` of the corrected tasks (or the owner's draft before import); merged task gets the union of acceptance.
- drop: `axonloop.py project decision "ponytail: drop ID because ..."`; if already imported, cancel per `axonloop.py help`.
- defer: `axonloop.py project priority ID 10` + decision.
- Measurable perf claims become a benchmark test registered with `axonloop.py quality register`; record baseline before and after.

**Plan-level:** look for duplicate tasks, over-split tasks (merge), missing critical tasks (add), and the critical path; recommend the parallel shape within quotas.
