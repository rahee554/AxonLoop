# AxonLoop Workspace v5 — Chat implementation contract

This document and the commented `AxonLoop-Workspace-v5-Final.html` are the final visual/interaction reference for the existing React application. The HTML has an offline demo transport, no real authentication, execution, account limits, or remote control. Do not copy its sample state into production. Preserve the existing hub's API and effective permissions; adapt the proposed contract below rather than replacing working backend features.

## Layout and rendering

- User messages: right-aligned, content-sized, maximum 88% of the conversation width, escaped plain text; keep the original message immutable. Edit as draft creates a new message when sent.
- Claude messages: left-aligned, Markdown with safe rendering (no raw HTML, scripts or external image loads). Code blocks, inline diffs and tool cards remain independently collapsible. Keep tool events in their actual chronological order.
- Composer: plain growing textarea, attachment control, model/effort controls, remote-control entry, queue/send-now segment, send button. No formatting toolbar. Enter sends, Shift+Enter inserts a newline; respect IME composition. Preserve draft, selection and send mode per session. Attachments in HTML are names only; implement a validated local upload path for actual attachments.
- Animate new rows subtly, not every existing row. Respect prefers-reduced-motion. Render the in-progress text with a caret and actual state (connecting, streaming, running tool, waiting for approval, disconnected, failed or completed). Do not label buffered playback as live inference.
- Bottom-follow: measure `scrollHeight - clientHeight - scrollTop <= 64` before updating. If following, pin after layout; otherwise preserve reading position and show Jump to latest. Restore per-session scroll when changing tabs. Use ResizeObserver for code/diff expansion and composer/terminal resizing. Avoid smooth scrolling on every token; use direct scroll updates during streaming and optionally smooth scrolling on explicit Jump to latest.

## 1. Primary transport — Claude Agent SDK

Use `@anthropic-ai/claude-agent-sdk` in the local hub, never the browser. Enable `includePartialMessages: true` and feed a long-lived async generator of `SDKUserMessage` values to `query()`. Set project cwd, existing runtime/permission options, and validate SDK capabilities at startup. Example skeleton (the existing hub must supply the queue, policy, normalizer and durable store):

```ts
import { query, type SDKUserMessage } from '@anthropic-ai/claude-agent-sdk';

async function runSession(projectRoot: string, input: AsyncIterable<SDKUserMessage>) {
  const conversation = query({
    prompt: input,
    options: { cwd: projectRoot, includePartialMessages: true }
    // Merge existing permission callbacks and project restrictions here.
  });
  try {
    for await (const event of conversation) {
      // normalize, redact, persist and broadcast in order (see below)
      await ingestRuntimeEvent(event);
    }
  } catch (error) {
    await markTransportFailure(error); // redact before exposing diagnostics
  }
}
```

In TypeScript, stream input is an async iterable of user message objects (`type: 'user'`, `message: { role: 'user', content: text }`, `parent_tool_use_id: null`); attach stable user-message UUIDs where supported. Python can use `ClaudeSDKClient`, `query()` and `receive_response()`, with `include_partial_messages=True` in options. Retain the query/client object so explicit approved interrupts and runtime changes can use supported methods. Closing a browser tab should not close the hub's session or cancel its run.

## 2. CLI transport — structured output

Capability-probe `claude --version` and `claude --help`. Launch a single process per owned session using argument arrays, `shell: false`, cwd set to the authorized project and pipes for stdin/stdout/stderr. Do not interpolate prompt or paths into shell commands.

Single turn with live partial text:

```sh
claude -p --verbose --output-format stream-json --include-partial-messages "Inspect the project"
```

Long-lived structured input/output (keep stdin open):

```sh
claude -p --verbose --input-format stream-json --output-format stream-json --include-partial-messages
```

For resuming an existing eligible session, use `--resume <session-id>` only after checking no other writer owns it. Add `--forward-subagent-text` if the installed CLI supports it, to receive complete child message blocks with `parent_tool_use_id`. Use existing project policy and explicit approval handling; do not silently add `--dangerously-skip-permissions`. For unattended runs, prefer deny-by-default on unanswered approvals, or the supported host/MCP approval mechanism.

Write one JSON object followed by a newline for each supported stream input user message. Verify the input schema against the installed runtime. Read stdout continuously as UTF-8 NDJSON; a pipe read can split a UTF-8 character or JSON record, or contain multiple records. Use a streaming decoder/readline, preserve incomplete trailing data, cap record size and log only sanitized diagnostics. Keep stderr separate. Never wait for process exit to display output. Do not parse ANSI terminal redraws as reliable message deltas.

## 3. Normalize and reconcile

Raw event types are version-dependent. Use feature detection; preserve unknown event metadata safely without making up a message or status.

| Runtime event | Hub behavior |
|---|---|
| `system` init | Bind actual session ID, runtime version and capabilities |
| `stream_event` / `message_start` | Open message keyed by runtime message ID |
| `content_block_start` | Create ordered content block by message ID and block index |
| `content_block_delta` with `text_delta` | Append exact text to its block |
| `input_json_delta` | Accumulate tool parameters separately; parse after block completes, redact secrets |
| Complete `assistant` | Reconcile authoritative block text and tool data, never append repeated text |
| Tool result / hook events | Upsert by tool-use ID, match agent/session, update cards |
| `result` | Finalize the answered turn(s), record actual outcome and usage; do not assume entire session ended |
| Process exit/error | Mark interrupted or failed with actual evidence; preserve partial transcript |

Main-session partial messages are not proof of child token streams. Use complete child messages, `parent_tool_use_id`, and lifecycle hooks to attribute children; use child IDs/parent links from real telemetry only. Do not show private reasoning or raw sensitive inputs. Separate account limits from token/cost estimates.

## 4. Local hub → React synchronization

Suggested envelope (new adapter contract, not an assertion of existing endpoints):

```ts
interface ChatEvent {
  projectId: string;
  sessionId: string;
  seq: number; // durable monotonic per session
  eventId: string;
  type: 'message.start' | 'message.delta' | 'message.final' | 'tool.update' |
        'agent.update' | 'turn.result' | 'session.status' | 'message.ack';
  messageId?: string;
  blockIndex?: number;
  payload: unknown;
}
```

Use the existing same-origin WebSocket if available, or SSE for server events plus authenticated POST for input. Persist ordered events and snapshots server-side (SQLite WAL is appropriate on a local disk). Acknowledge a user message only after recording its idempotency key and accepted/queued state. On reconnect, request events after the last applied sequence; ignore duplicates and request a snapshot if a gap cannot be replayed. Reconcile optimistic user messages by client UUID. Keep per-session stores and subscriptions; never apply deltas to whichever tab happens to be active. A disconnect is not a stopped agent.

In React use stable message keys, a session-scoped store (e.g. useSyncExternalStore), memoized completed blocks, and batch deltas using requestAnimationFrame or ~30–60 Hz. Do not rebuild the root or replace the textarea on every delta. Render partial text safely, then parse Markdown incrementally or reconcile on block completion. Use a virtualized history for very long transcripts, with stable scroll anchors.

## 5. Queue / Send now and fallback

Queue: persist message and deliver when the prior turn has returned its result. Send now: with a supported streaming-input runtime, deliver a follow-up at the runtime's documented safe boundary; tool calls may need to finish first. If capability is absent, indicate queued for next safe turn (the offline demo uses that behavior). Never start a second writer on the same session, kill a command, or silently interrupt to implement Send now. Explicit interrupt is a separate confirmed action. On uncertain acknowledgement, reconcile before retrying.

If only complete blocks arrive, store full authoritative text immediately and optionally reveal it in small batches at 30–60 Hz, targeting ~200–500ms, capped under ~700ms. Label it buffered/replay; allow reduced motion and skip animation on historical backfill, tab switching, large responses or fast-forward. Actual incoming deltas always take priority; never replay a complete message over a partially streamed copy. No animation may delay the server's task completion/queue decisions.

## 6. Security and acceptance

Bind the hub to loopback by default; authenticate requests and WebSockets, validate Origin and CSRF protections, restrict project/session access and use a strict CSP. Do not expose credentials in browser storage, logs or chat. Never infer permission grants from UI state; enforce effective policy in the hub/runtime. Remote access stays explicitly authorized and time-limited. Kill, trash, runner start and permission changes require target-specific user confirmation. Avoid duplicate requests, stale grants and unsafe shell interpolation. Use local bundled assets only.

Acceptance: test token streaming and buffered delivery, split NDJSON/Unicode, duplicated events and reconnect gaps, interrupted turns, concurrent sessions, switching tabs mid-stream, scroll-up preservation, new-message follow, reduced motion, draft/caret stability, tool and diff collapse, queue persistence, permission denial, and no secret leakage. Run on a real authenticated CLI/SDK before declaring production-ready. The prototype alone cannot verify actual Claude execution or remote control.

## Official implementation references

- https://code.claude.com/docs/en/cli-reference
- https://code.claude.com/docs/en/headless
- https://code.claude.com/docs/en/agent-sdk/streaming-output
- https://code.claude.com/docs/en/agent-sdk/streaming-vs-single-mode
- https://code.claude.com/docs/en/how-claude-code-works (local transcripts: read-only recovery fallback, not guaranteed token-level streaming)

## 7. Interactive Claude questions (AskUserQuestion)

The preview has a **? Demo question** control in the composer. It produces a session-scoped question card with tabs, single and multi-select options, descriptions, Other text, validation, back/next, explicit submit/decline and a right-aligned answer receipt. A waiting question prevents the demo queue from draining until answered or declined. It does not grant tool permissions.

For the real hub, prefer the Agent SDK's `canUseTool` (TypeScript) or `can_use_tool` (Python) callback. Route `AskUserQuestion` to the question UI separately from permission decisions; include the tool in a restricted tool list. The runtime generates 1–4 questions, each with 2–4 options. Add Other in the UI only, without modifying the original question list. Preserve option labels and the original question text. The user must explicitly submit. Do not fabricate answers when unattended. Subagents spawned by the Agent tool do not currently have this tool; escalate their questions through the coordinator or AxonLoop's owner-decision system.

```ts
// Illustrative hub adapter: registerPendingQuestion and authorizeTool are your
// own implementations, not SDK functions. They must be session-bound and durable.
const canUseTool: CanUseTool = async (toolName, input, context) => {
  if (toolName !== 'AskUserQuestion') {
    return authorizeTool(toolName, input, context); // enforce effective policy
  }
  const request = await registerPendingQuestion({ sessionId, input, signal: context.signal });
  // Resolves after the authenticated user submits; validates request ownership,
  // expiry, original questions, allowed labels, custom answers and idempotency.
  const response = await request.waitForUser();
  if (response.kind !== 'answered') {
    return { behavior: 'deny', message: 'User declined or question was cancelled.' };
  }
  return { behavior: 'allow', updatedInput: { ...input, questions: input.questions, answers: response.answers } };
};
```

Answer keys are exact original question strings. Single-select values are labels or free text; multi-select values can be arrays of labels (or comma-separated strings, per current SDK docs). If mixed custom text and selections are supported, validate that representation against the installed SDK; alternatively use one free-text answer for that question. Never execute option text, and render it as plain text. Optional option previews should be sanitized and isolated, not injected into the app DOM.

Extend the event envelope with `question.request`, `question.answered`, `question.declined`, `question.cancelled`. Keep the pending request ID, tool use ID if available, originating session/project, question payload and current state. Persist drafts locally per request only if appropriate (no secrets); persist authoritative answers in the hub. On reconnect, restore pending questions and acknowledge exactly once. Disable submit while awaiting acknowledgement. Reject stale or cross-project answers. On cancellation/timeout show the actual state and deny/defer according to policy; a supported PreToolUse defer mechanism can persist a session for later resumption. Do not inject a normal chat message or fake a tool result into an existing external terminal's stdin. For raw CLI integrations without supported permission/control routing, display read-only questions and direct the user to the owning terminal or supported SDK bridge. Keep unrelated project tasks moving while owner input is outstanding.

Official reference: https://code.claude.com/docs/en/agent-sdk/user-input
