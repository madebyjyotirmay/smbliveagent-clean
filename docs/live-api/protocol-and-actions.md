# Live transport and business action contracts

> Implementation update: see [current runtime status, verification evidence and remaining evaluation](implementation-status.md). Planning-only statements below describe the original planning delivery.
Proposed contract, version 1. No endpoints or schemas here are implemented yet.

## Browser transport

`POST /api/live/sessions` authenticates the owner and creates an application session bound to a run. `/ws/live` upgrades only a same-origin authenticated connection. Do not put Google access tokens or application bearer tokens in URL query strings. For localhost, validate Host and Origin and use an application session cookie. A hosted version requires owner login, secure HttpOnly cookies, CSRF protection for writes and authorization on every reconnect. Never accept an owner ID from the model as authority.

`/ws/live` carries binary audio frames and JSON control events. Client audio frames contain mono signed PCM16 little-endian at 16 kHz. Server audio frames contain mono PCM16 at 24 kHz. Declare format and playback generation at session start. Use small bounded chunks, explicit browser resampling and a bounded playback queue. Reject oversized, malformed or unsupported frames. MediaRecorder containers are not this binary format.

The dedicated `/ws/dashboard` connection carries JSON business events and stays open independently of microphone use. Every event includes `protocol_version`, `event_id`, `type`, `session_id`, `run_id`, `occurred_at` and a typed `payload`. Durable events additionally have an outbox `cursor`. Model transports are not the business-event log.

| Direction | Event | Meaning |
| --- | --- | --- |
| Browser to gateway | `session.start`, `session.stop`, `mic.mute` | Explicit capture/session controls |
| Browser to gateway | `context.select` | Suggest a campaign selection for server authorization |
| Browser to gateway | `action.confirm`, `action.cancel` | Dashboard fallback for a server-issued action proposal |
| Browser to gateway | `dashboard.resume` | Last durable cursor observed by this tab |
| Gateway to browser | `session.ready`, `session.error`, `session.closed` | Transport state, separate from business success |
| Gateway to browser | `transcript.partial`, `transcript.final` | Optional visible transcript, not a state mutation |
| Gateway to browser | `audio.interrupted` | Clear queued audio from the previous playback generation |
| Gateway to browser | `tool.started`, `tool.finished`, `planning.progress` | Observable work, never hidden reasoning |
| Gateway to browser | `action.proposed` | Exact pending revision and requested decision |
| Gateway to browser | `campaign.changed`, `analysis.completed`, `planning.completed` | A transaction committed and views must refresh |
| Gateway to browser | `action.failed`, `action.committed` | Authoritative result or error with action ID |
| Gateway to browser | `dashboard.focus` | Authorized selection/navigation suggestion |

Example durable event:

```json
{
  "protocol_version": 1,
  "event_id": "evt_example",
  "cursor": 42,
  "type": "campaign.changed",
  "session_id": "session_example",
  "run_id": 4,
  "occurred_at": "2026-12-06T10:00:00Z",
  "payload": {"campaign_id": 7, "campaign_version": 3, "status": "awaiting_approval", "action_id": "action_example"}
}
```

Numbers above are illustrative identifiers, not demo metrics. Dashboard consumers fetch authorized REST state. Deduplicate by event ID/cursor and ignore older campaign versions. If the cursor has expired, fetch a full snapshot. Do not discard an in-progress manual edit without showing a conflict.

## Live tool boundary

First expose run-bound reads: `get_weekly_snapshot`, `list_review_campaigns`, `get_campaign_details`, `list_growth_opportunities` and planning-evidence queries. Add `focus_campaign` as a UI-only action. A planning request returns a job ID rather than blocking audio until the full investigation finishes.

Business changes use `propose_campaign_action`, `confirm_campaign_action`, `cancel_campaign_action` and `get_action_status`. Limit action types to supported draft creation, premium/no-discount revision, approval and rejection. There is no arbitrary SQL, recipient lookup, generic shell command, delivery function or Telegram tool.

The server assigns `proposal_id`, `action_id`, owner/session/run identity, target ID, monotonic `expected_version`, proposed values, action type, expiry, readback summary and an idempotency key. The model cannot create a confirmation record just by claiming it heard approval. Bind an explicit, subsequent owner confirmation to the completed readback turn and the exact pending proposal. Ambiguous “yes”, another speaker, multiple pending actions, a changed run or an interrupted readback requires clarification or renewed confirmation. The UI can confirm the same proposal through an accessible control.

## Atomic commit algorithm

Within one SQLite transaction: check authenticated ownership, active run, unexpired unused proposal and target version; check eligibility and allowed state transition; atomically claim the idempotency key; apply the supported mutation; increment a monotonic campaign version; save the final receipt and outbox event; consume the proposal; commit. Unique constraints cover `(owner_id, idempotency_key)` and receipt/action identity. Duplicate requests return the saved receipt. All dashboard writes must increment the same version.

Proposed additive tables are `live_sessions`, `live_action_proposals`, `action_receipts` and `dashboard_event_outbox`, plus a monotonic version on campaigns. No schema migration is included in this planning delivery.

Do not reuse the inherited read/mutate/mark-confirmed sequence unchanged. Its operations are not atomic. Do not use second-resolution `updated_at` as a revision token. Preserve the distinction between creating a draft and approving it. “Approved” never means “sent”.

## Interruption and concurrency

On VAD interruption, immediately clear browser output audio and advance the playback generation. Process cancellation IDs, cancel unstarted tasks and invalidate an incomplete pending readback. Queued audio frames include or inherit a generation so that late chunks cannot resume stale speech. Keep receiving audio while tools run in bounded tasks.

For work not committed, cancellation prevents execution. For a transaction already committing, resolve its receipt rather than promise rollback. A disconnect or canceled model call must not trigger a blind mutation retry. After reconnect, restore business context from SQLite, query in-flight action receipts and announce the result accurately. Cloud session resumption is optional context restoration, not write deduplication. Use an application action ID across resumed or fresh cloud sessions.

Explicitly declare mutation tools `BLOCKING` and eligible reads `NON_BLOCKING` where supported. Preserve tool-call IDs when returning results. [Google asynchronous function calling](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/live-api/asynchronous-function-calling), [server event reference](https://docs.cloud.google.com/gemini-enterprise-agent-platform/reference/models/live-api).
