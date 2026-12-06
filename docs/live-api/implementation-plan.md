# Gemini Live API implementation plan

> Implementation update: see [current runtime status, verification evidence and remaining evaluation](implementation-status.md). Planning-only statements below describe the original planning delivery.
Status: planned. This change creates the repository and planning artifacts only.

## Product outcome

Small and medium salon owners spend their day serving clients and running the salon. Although they have customer details, WhatsApp and SMS growth marketing competes with revenue-earning floor time. Hiring a specialist adds cost. SMB Live Agent acts as a personal growth assistant: the owner speaks naturally, the assistant investigates business facts, prepares a campaign and explains the exact decision needed. The dashboard shows changes without requiring the owner to type a second request or reload the page.

The first working demo should support: “Kaunse customers overdue hain?”, “Unke liye campaign banao”, an interruption such as “Discount mat do”, a spoken review of the final draft, and explicit confirmation. The campaign state and revision must update visibly in the dashboard from committed database results.

### Scope

- Native audio conversation in Hindi, English and Hinglish, starting with a desktop browser on localhost.
- Reuse the current dashboard, deterministic CRM analytics, eligibility policy, planning evidence and campaign state machine.
- Voice-triggered reads, campaign proposals, supported revisions, draft creation, approval and rejection.
- Persisted action receipts and dashboard updates after completed business actions.
- Keep the owner's dashboard controls as an accessible fallback.

Telegram, its bot, Cloud Run notifier, polling, webhook and cross-channel context are excluded. WhatsApp/SMS are campaign channel metadata and sandbox concepts only for this integration. Real customer delivery, booking-provider writes, outbound calling and arbitrary scheduling are separate work. In particular, “approved” is authorization state, not a claim that a message was delivered.

## Architecture decision

Use the official Google Gen AI SDK behind a Python ASGI gateway. Preserve the existing dashboard UI. Add FastAPI/Uvicorn during implementation because the current `ThreadingHTTPServer` is synchronous and has no supported WebSocket interface. Do not hand-code a WebSocket upgrade into `BaseHTTPRequestHandler`.

For the first spike, run the ASGI gateway as a separate localhost process, leaving the dashboard backend intact. Serve the voice endpoint through a same-origin development proxy with a fixed allowlisted destination. Then migrate HTTP route adapters to ASGI without rewriting the business functions. The target is one authenticated origin serving static files, REST routes and `/ws/live`, with one SQLite data directory. The prototype must never expose the existing unauthenticated HTTP mutation server to the internet.

```mermaid
flowchart LR
    Owner[Owner microphone and speaker] <--> Browser[Existing dashboard plus voice controller]
    Browser <-->|PCM audio and control events| Gateway[Local Python ASGI gateway]
    Gateway <-->|Cloud ADC and native audio| Gemini[Google Cloud Gemini Live API]
    Gateway --> Tools[Authorized business tool adapters]
    Tools <--> DB[(Local SQLite and CRM facts)]
    Tools --> Outbox[Committed dashboard event outbox]
    Outbox --> Browser
    Browser -->|Fetch authoritative state| HTTP[Dashboard REST adapters]
    HTTP --> DB
```

This is our proposed design. The [Google SDK tutorial](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/live-api/get-started-sdk) supports the browser-to-Python-to-Live transport pattern. The transaction/outbox and confirmation design are application responsibilities.

## Reuse and required changes

| Current location | Reuse | Required work |
| --- | --- | --- |
| `static/index.html`, `styles.css`, `app.js` | Command Center, campaign cards, evidence views and controls | Add compact microphone/session controls, current transcript and pending-action readback. Refetch state on committed events. |
| `planning_files/server.py:Handler` | Route behavior for latest dashboard, campaigns, plans and owner decisions | Port adapters to ASGI, retain validators, remove active notifier invocations and reject unexpected origins. |
| `agent_runtime.py` | `run_agent`, `dashboard_for_run`, `campaign_detail`, campaign policy and transactions | Centralize DB configuration, add run scoping, monotonic versions, atomic confirmation and idempotency receipts. |
| `planning_files/assistant_tools.py:OwnerAnalysisTools` | Sanitized owner read queries and tool declarations | Extract channel-independent tools, bind reads to the authenticated session/run and prevent implicit latest-run drift. |
| `growth_agent/tools/registry.py` | Bounded planning tools and privacy assertions | Wrap selected tools for Live sessions without sending raw customer rows. |
| `growth_agent/runtime.py` and planner | Long-running investigation, critic and validation | Execute as a bounded background job, return job ID immediately, stream progress and final materialized campaign IDs. |
| `propose_campaign_change`, `apply_campaign_change` | Supported premium/no-discount revision behavior | Wrap with owner/session binding and a monotonic campaign version. Broader offer/timing edits remain unsupported until implemented. |
| `record_owner_decision` | Draft/approval/rejection state transitions | Use the same action service for dashboard buttons and voice confirmations. |

Current `consume_owner_confirmation` reads a token, mutates a campaign and marks the token used in separate transactions. It is not sufficient for exactly-once confirmation under concurrency. Also, `updated_at` uses second-resolution timestamps and is not a reliable revision identity. Fix these before enabling Live mutations. Existing owner read tools often resolve “latest” independently; bind all related reads to one run instead.

## Session and dashboard behavior

The backend owns `owner_id`, session ID, active run ID, selected campaign ID and the current campaign version. The browser may suggest a focus, but the backend verifies it. Dashboard selection and voice share this explicit session context. A new CRM run produces an event and a prompt to refresh context; it does not silently switch the voice conversation to different evidence.

Audio and business events have separate queues. Audio is transient. Persist business outcomes in a durable outbox in the same SQLite transaction as each mutation. Fan out lightweight events on a dedicated `/ws/dashboard` channel, so the dashboard continues updating while the microphone is off. On reconnect, use a monotonically increasing event cursor and a full state refresh. The outbox contains IDs, status and versions, not raw customer contacts or audio.

Use server-generated `dashboard.focus` for navigation to an authorized campaign or evidence view. Use `campaign.changed`, `analysis.completed` and `planning.completed` only after commit. In `app.js`, refresh `/api/latest`, `/api/campaigns` and the run-scoped plan endpoint, preserving selection and unapplied manual edits. A model transcript must never directly set a card's status.

## Planned file layout

```text
live_agent/
  app.py                 # ASGI entry point and HTTP adapters
  config.py              # shared DB, cloud and Live configuration
  session.py             # Gemini connection and transport tasks
  protocol.py            # browser event parsing and schemas
  context.py             # authenticated active run/campaign context
  tools.py               # bounded business reads and action proposals
  actions.py             # atomic confirmation, versions and receipts
  events.py              # transactional outbox and dashboard stream
  prompts.py             # concise growth-assistant behavior
static/
  live-client.js         # connection, session controls and interruption
  audio-capture.js       # capture/resample and PCM framing
  pcm-worklet.js         # microphone AudioWorklet
  audio-playback.js      # queued PCM output and immediate clearing
tests/live/              # fake-model, protocol and action tests
```

All paths above are planned, not delivered runtime modules.

## Ordered implementation tickets

| Order | Work | Acceptance gate |
| --- | --- | --- |
| 0 | Isolate this fork's runtime: remove notifier calls from `Handler`, scheduled jobs and inherited entry points. Define dashboard-only startup. Create separate data directory. | No Telegram import, token lookup or network request on any active path, even when legacy variables are present. Source repo remains untouched. |
| 1 | Add central config and an ADC connection spike using selected cloud model/region. Pin the tested SDK and API version. | One real audio exchange, transcriptions and a read-only function call succeed. Errors identify config/IAM/region/quota failures without leaking tokens. |
| 2 | Add same-origin ASGI transport, browser audio capture/playback and visible session controls. | Voice works without text entry. End session stops mic tracks, audio playback and the cloud connection. |
| 3 | Add session/run-scoped read tools and concise language instructions. | Questions and follow-ups use matching dashboard evidence. Ambiguous campaign references ask a short clarification. |
| 4 | Add durable events and dashboard refresh/focus behavior. | A completed analysis or draft appears in an already-open dashboard with no manual reload, including another authorized tab. |
| 5 | Add versioned proposals, explicit confirmations, idempotent receipts and atomic business writes. | Voice and dashboard actions use the same service. Interruptions, replay and concurrent edits cannot approve a stale revision or duplicate an action. |
| 6 | Run planning asynchronously and surface bounded progress. | Audio remains responsive while investigation runs. Only validated materialized plans enter the campaign queue. |
| 7 | Evaluate accent/code-switching, noisy rooms, disconnects, tool errors, usage controls and rollback. | Verification matrix passes. Turning off Live preserves the dashboard and requires no database rollback. |

Do not implement Telegram as any ticket or fallback. Do not deploy infrastructure as part of this planning task.

## Configuration and limits

Keep `LIVE_GEMINI_MODEL=gemini-3.8-live` and `LIVE_GOOGLE_CLOUD_LOCATION=asia-south1` separate from `VERTEX_GEMINI_MODEL` and the planner location. Explicitly select the cloud API mode and project on the backend. `LIVE_ENABLED` is off until configured. Design options include session duration, idle timeout, maximum queued audio, concurrent sessions, tool calls per turn, tool timeout and reconnect attempts. These option names are proposed contracts, not active code.

Start with one owner and one local database. Never load production contacts into a demo fixture. Model tools receive aggregate or privacy-checked evidence. Spoken input itself leaves the machine for Google processing, so an absolute “no customer data leaves the device” claim would be inaccurate. Do not invite names or phone numbers, store raw audio by default or send recipient lists to the model.

Use budget alerts, per-session usage accounting, idle shutdown and bounded retries. Alerts are not a hard spending stop; enforce application-side admission and duration limits too. No fixed cloud budget or ROI claim is part of this plan.

## Delivery definition

The future integration is complete when the owner can investigate, revise and explicitly confirm a supported action entirely by voice, the dashboard reflects the authoritative result, and no Telegram or real messaging provider is involved. Reconnects and barge-in must preserve correct business state. The current repository delivery stops at this plan and the unchanged inherited application.
