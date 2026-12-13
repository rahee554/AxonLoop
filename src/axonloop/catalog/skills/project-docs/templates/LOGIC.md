# How <project> works

<Two or three sentences: the core idea of how the system behaves, before any detail.>

**Flows:** [<Flow 1>](#flow-1) · [<Flow 2>](#flow-2) · [Rules](#rules-and-invariants) · [States](#states-and-lifecycles) · [Errors](#errors-and-retries) · [Concurrency](#concurrency)

## Flow 1: <name, e.g. "Handling a request">
**Starts when:** <trigger>. **Ends with:** <result>.

1. <step: what happens and why> (`src/path/file.ext`)
2. <step>
3. <step>

```mermaid
sequenceDiagram
  participant A as <actor>
  participant B as <component>
  A->>B: <action>
  B-->>A: <result>
```

## Rules and invariants
| Rule | Why | Enforced in |
|---|---|---|
| Always <...> | <reason> | `src/...` |
| Never <...> | <reason> | `src/...` |

## States and lifecycles
```mermaid
stateDiagram-v2
  [*] --> <state>
  <state> --> <state>: <event>
```
| State | Meaning | Can move to |
|---|---|---|

## Errors and retries
| Failure | What the system does | What the user sees |
|---|---|---|

## Concurrency
<What runs in parallel, what is shared, how ordering and isolation are guaranteed, and the files that do it.>
