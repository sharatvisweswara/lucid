# Durable Background Jobs for Agentic Chat

## Status (2026-08-19)

Implemented and verified. Agentic chat submissions now persist a product-owned
turn and message placeholders before enqueueing a Procrastinate task. The web
client observes replayable database events, resumes from the turn's event
cursor after reload, and exposes durable cancellation and retry controls. The
request-owned JSON and SSE routes remain for one compatibility window.

Verification completed with the full backend and frontend suites, a fresh
Alembic/Procrastinate schema upgrade plus downgrade/re-upgrade, and a real
Postgres/Procrastinate/Ollama smoke. In the real smoke, acceptance took 106 ms;
the API was then stopped while the worker ran for 42.5 seconds, and the restarted
API replayed events 6-10 through the persisted terminal result. This single
sample validates the disconnect boundary, not the p95 target, which still needs
production observations.

## Decision

Move agentic chat turns to Procrastinate before adding multi-reasoner or other
multi-step orchestration. Keep SSE, but make it a reconnectable observer of a
durable turn rather than the process that owns execution.

A request-owned path remains acceptable only while every condition holds:

- one model request or a bounded single-agent tool loop;
- hard wall-clock timeout at or below 60 seconds;
- observed p95 below 15 seconds and p99 below 30 seconds over at least 50 turns;
- losing the HTTP connection may safely cancel the work.

Migrate when any condition is met: p95 reaches 30 seconds, p99 reaches 60
seconds, the graph can make multiple sequential model calls or dynamic fan-out,
the configured timeout exceeds 60 seconds, or more than 0.5% of accepted turns
disconnect or remain orphaned in `processing`. Hermione's current chat model
timeout is 300 seconds, so the trigger is already met before the graph expands.

## Evidence and Alternatives

The JSON routes await `send_message()` in the HTTP request. The current SSE
routes improve feedback, but `stream_message()` still drives Agno inside the
response generator. `_prepare_turn()` commits the user message and marks the
conversation `processing`; the assistant message is inserted only when the
stream finishes. A disconnect or restart between those points can leave no
terminal assistant message. The frontend has no `Last-Event-ID` replay or poll
recovery and clears only local state after stream errors.

Provider retries are deliberately disabled and the model timeout defaults to
300 seconds. Existing workers record product status outside Procrastinate, and
`delete_jobs="always"` means queue rows are not suitable user-visible history.

| Approach | Strength | Long-turn limitation | Verdict |
|---|---|---|---|
| Synchronous JSON | Simplest for fast calls | No progress; connection owns completion | Compatibility only |
| SSE-connected execution | Live tool/token feedback | Disconnect/restart can interrupt finalization; no replay | Do not extend |
| Durable queued turn + SSE observer | Reload-safe, cancellable, recoverable | Requires turn/event records and a worker | **Selected** |

## State and Persistence

Add `chat_turns` as the product execution record with:

- IDs for turn, conversation, user message, and assistant placeholder;
- `status`: `queued`, `running`, `cancel_requested`, `succeeded`, `failed`, or
  `cancelled`;
- `attempt`, `procrastinate_job_id`, `phase`, `assistant_draft`, `deadline_at`;
- stable `error_code`, public `error`, and created/started/finished/updated times.

Create the user message, assistant placeholder, and turn in one transaction.
Extend assistant message status to `pending`, `processing`, `ready`, `failed`,
and `cancelled`; user messages remain `ready`. Conversation status projects the
latest turn.

Enforce one active turn per conversation with a partial unique index over
`queued`, `running`, and `cancel_requested`; a second submit returns `409`.
Require an `Idempotency-Key` with a unique constraint so HTTP retries return the
existing turn instead of duplicating messages.

Add `chat_turn_events(turn_id, sequence, event, payload, created_at)`. Persist
phase/tool events and coalesced assistant-draft snapshots, not every token.
Write at most four snapshots per second and only after 1 KiB of additional text
unless the turn is finishing. Commit the terminal state and final message before
the terminal event.

```text
queued -> running -> succeeded
   |          |  \-> failed
   |          \-> cancel_requested -> cancelled
   \-> cancelled

failed|cancelled -> queued  (explicit retry; same turn/message IDs)
```

Transitions use conditional updates and append their event in the same
transaction. Delivery is at-least-once; a worker may only claim `queued` and
finalize its claimed `running` attempt, making duplicate delivery harmless.

## Worker and API Contract

Add `hermione.workers.chat` to Procrastinate import paths and run
`run_chat_turn(turn_id)` on a dedicated `chat` queue with concurrency `1` by
default. Persist first, defer with `queueing_lock="chat-turn:{turn_id}"`, then
store the returned job ID. A reconciliation task re-enqueues `queued` turns
without a job ID, covering a crash between commit and defer. If defer fails,
record `queue_unavailable`; the Retry action re-enqueues it.

Keep the 300-second provider timeout and add an overall 600-second
`CHAT_TURN_TIMEOUT`. The agent graph must also enforce model-call, tool-call,
fan-out, and cost/token budgets; exceeding any budget is terminal failure.

Add these endpoints and move the web UI to them:

- `POST /api/intelligence/chat/turns` with
  `{conversation_id?: uuid, message}` and `Idempotency-Key`: persist, enqueue,
  and return `202` with the conversation, messages, and turn;
- `GET /api/intelligence/chat/turns/{id}`: durable status, phase, draft,
  attempt, timestamps, and terminal error;
- `GET /api/intelligence/chat/turns/{id}/events`: SSE replay/follow with
  `Last-Event-ID`, 15-second heartbeats, and terminal close;
- `POST /api/intelligence/chat/turns/{id}/cancel`: accept cancellation;
- `POST /api/intelligence/chat/turns/{id}/retry`: requeue failed/cancelled work.

The SSE handler only reads turn/event rows; it never calls Agno. Initially poll
Postgres every 500 ms. After disconnect, the UI fetches the turn, reconnects
from its last sequence, and polls every two seconds until terminal. Reloading a
conversation restores the placeholder, draft, phase, and Cancel control.

Keep synchronous routes for one compatibility release, but remove the
request-owned SSE routes once this path passes validation.

## Retry, Cancellation, and Observability

Keep provider SDK retries at zero and do not enable blanket queue retries. Allow
one automatic retry after five seconds only for a classified transient failure
that happened before any tool result or assistant draft. Other failures require
explicit Retry, which keeps turn/message IDs, increments `attempt`, clears
partial output, and reruns from the same transcript boundary. Successful turns
are not retryable.

For queued cancellation, conditionally mark `cancelled` and cancel the todo job.
For running work, mark `cancel_requested`, call
`app.job_manager.cancel_job_by_id_async(job_id, abort=True)`, and have the
worker's `CancelledError`/`finally` path commit `cancelled`. Show
`Cancelling...` until acknowledgement. Cancellation never deletes the user
message or promotes a partial draft; cancelled turns may be retried.

Structured logs carry `turn_id`, `conversation_id`, `job_id`, `attempt`, model,
phase, and `error_code`. Measure queue wait, runtime, first progress/draft,
model/tool calls, retries, cancellation latency, final status, queue depth,
oldest queued age, stale running turns, and SSE reconnects. Warn after two
minutes without a running-turn update; reconciliation fails or safely requeues
turns beyond their deadline. Product turn/event rows remain the audit surface.

## Implementation Order and Validation

1. Add migrations and idempotent turn/event transition services.
2. Add the chat task, reconciliation, deadlines, cancellation, and worker tests.
3. Add the `202` API, event replay, polling fallback, and retry.
4. Move React to the turn API, then deprecate request-owned execution.

Required validation:

- duplicate idempotency keys create one turn; concurrent submits yield one
  accepted turn and one `409`;
- disconnecting SSE or restarting the API never interrupts worker completion;
- reload and event replay recover the same draft and terminal result;
- worker termination before/after model dispatch leaves no indefinitely running
  turn; reconciliation safely requeues or terminates it;
- queued/running cancellation settles as `cancelled`, and explicit retry works;
- model timeout, overall deadline, queue outage, and provider failure expose
  stable error codes and retryable UI;
- a real Ollama turn completes after closing and reopening the page;
- acceptance p95 is below 500 ms and no turn exceeds its deadline plus the
  two-minute reconciliation window.

Run `task test`, `npm --prefix web test`, and `npm --prefix web run lint`, plus a
real Postgres/Procrastinate/Ollama disconnect-and-reconnect smoke test.
