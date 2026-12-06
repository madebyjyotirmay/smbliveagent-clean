# Live API implementation and verification

Implemented 6 December 2026 in `smbliveagent`. The original plan remains a design record. The application is a localhost, single-owner prototype; deployment, real delivery and Telegram are excluded.

## Delivered

- One FastAPI/Uvicorn origin serves the dashboard, existing REST behavior and two independent WebSocket channels. `python -m planning_files.server` starts dashboard-only mode by default. The legacy HTTP handler is retained for source compatibility, but is not started. Legacy notifier functions are disabled; Telegram/notifier script entry points exit without starting.
- `live_agent/config.py` uses backend ADC, explicitly selected project/model/region and SDK `2.20.0`, API `v1beta1`. Credentials and identifiers stay outside source control. The database defaults to isolated `data-live/`; `SMB_LIVE_DATA_DIR` overrides it. The old source application's data environment variable is not inherited.
- AudioWorklet captures and resamples mono PCM16 at 16 kHz. Bounded 24 kHz playback stops on interruption. End-session closes tracks, playback, WebSocket and cloud tasks. A fixed microphone bubble opens the session and transcript controls alongside dashboard evidence.
- HTTP and WebSocket boundaries validate localhost Host, exact Origin, and an HttpOnly SameSite session cookie. No bearer credentials appear in URLs. This is local application session admission, not hosted owner login. Keep the server bound to loopback.
- Read tools use a fixed session run and authorized campaign membership. Aggregate results pass the existing privacy filter before the model receives them. Mutations are allowlisted. Mutation tools are BLOCKING, eligible reads and planning initiation NON_BLOCKING.
- SQLite triggers increment campaign versions and append a durable outbox event in the same transaction, including inherited business writes and newly materialized campaigns. Dashboard reconnection replays its cursor and refreshes authoritative state. An active manual edit is preserved and deferred refresh follows completion. A new analysis does not silently move an active voice session.
- The Live `analyse_change` tool shares the CTA’s inbox-analysis service, runs off the audio event loop and advances the session to the returned run. The CTA is labeled **Analyse change**, including its restored label after success/failure.
- The Live `edit_campaign_message` tool accepts a complete replacement for an existing draft, validates message/offer policy, and produces an exact readback proposal. Only confirmation commits the edit; draft status, version checks, cancellation and receipts remain authoritative.
- Campaign actions support draft creation, premium/no-discount revision, approval and rejection. UI edits use the same transaction service. A proposal contains the exact readback, version and expiry. Confirmations atomically check scope, active analysis, expiry, status and version, then write one mutation, receipt and outbox event. Repeating an action ID returns its receipt. UI controls submit the version the owner saw; stale decisions fail.
- Spoken confirmation is conservative: a completed matching readback must finish playback, followed by an explicit owner turn containing the campaign number and confirmation. Bare yes, negated confirmation, interrupted readback and stale proposals fail safely. The exact text is also visible with confirm/cancel controls. This uses the Live transcription and does not perform speaker identification.
- Planning runs as a bounded background job; the browser polls its job ID and all tabs receive the completion event. Existing planner validation and materialization remain authoritative. Cloud usage metadata is returned at session close, audio output is bounded, and sessions have duration, concurrency and tool-call caps.

## Verification evidence

- **92 Python tests pass**, including inherited analytics/planning tests and 45 Live tests. New coverage includes concurrent confirmations, one receipt/event, stale versions, cross-session authorization, cancellation, expiry, new-analysis invalidation, transition rollback, outbox replay, protocol framing, privacy, origin/cookie admission, fake cloud audio/tool exchange and connection shutdown.
- **7 Node tests pass**: sustained 48-to-16 kHz resampling with bounded retained samples, interruption clearing all queued playback sources, and five navigation checks for metrics, campaigns, explanations, invalid targets and reconnect replay.
- **Real Google Cloud smoke passed** with existing ADC: `google-genai 2.20.0`, `gemini-3.8-live`, `asia-south1`, `v1beta1`. Synthetic silent PCM input was accepted; generated audio, output transcription and a read-only synthetic tool call succeeded. No CRM data, microphone recording, credentials or project ID were written to the report.
- **Live Chrome inspection passed** through the native controller because Chrome DevTools MCP was unavailable and browser attachment reported a network-policy error. An already-open empty dashboard displayed a newly committed synthetic Week 4 analysis without reload (87 customers, 3 campaign proposals). Clicking Create draft changed the card to awaiting permission. DevTools Console showed no errors/warnings; Network showed HTTP 200 for dashboard/modules/REST state and 101 for `/ws/dashboard`.
- **Analyse change update:** Chrome verified the renamed CTA, its analysing state, the Run #3 → Run #4 transition, 87 customers and three campaigns, and the restored **Analyse change** label. The console showed no errors or warnings. Automated tests additionally exercise the Live analysis tool, context advancement, idempotent replay, missing inbox, nonblocking audio reception, and confirmed message edits including stale-version and policy rejection. This rehearsal consumed Week 4 in the prepared runtime; use a fresh `--runtime` directory for another baseline-to-change reveal.

## Remaining evaluation and practical limits

Human microphone capture/permission, full spoken campaign confirmation, Hindi/Hinglish accent and noise quality, real barge-in timing, and measured latency are **not validated** by the synthetic smoke. Do not claim these acceptance gates have passed. Readback matching intentionally refuses uncertain transcriptions; the visible exact-action button is the fallback.

Playback acknowledgment is application protocol state; no biometric speaker verification is provided. The prototype assumes the local authenticated browser belongs to its one owner. No hosted login, cloud deployment, messaging provider, spending dashboard, durable planning-job recovery, or automatic cloud-session resumption is included. Planning job IDs are process-local; after restart inspect persisted plan evidence. Audio is not stored. Conversation transcript is held only in the browser; campaign proposals/receipts/outbox are durable.

Restart voice after an error. The `analyse_change` Live tool explicitly advances conversation evidence after a successful inbox analysis; imports initiated elsewhere still require a context refresh or voice restart. Query a persisted action receipt instead of blindly retrying a mutation. Disable `LIVE_ENABLED` and restart to keep the dashboard without opening a cloud connection. No database rollback is needed.

## Commands

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
# Dashboard, voice disabled unless explicitly configured:
.venv/bin/python -m planning_files.server
# Voice demo; reuses existing ADC and selected gcloud project without printing it:
.venv/bin/python -m tools.run_live_local
# Browser: http://127.0.0.1:8787/
# Opt-in cloud smoke, synthetic data only:
.venv/bin/python -m tools.smoke_live --run
# Tests (httpx is a test dependency):
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m unittest discover -s planning_files -v
node --test tests/live/audio.test.cjs
```

The transport follows the [official SDK backend pattern](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/live-api/get-started-sdk). Atomic actions and durable events are application responsibilities.

## New Year demo update

The active seasonal event is New Year on 1 January 2027. All four cumulative appointment fixtures were shifted forward together by 87 days; Week 4 ends on 5 December and is analysed as of 6 December 2026. The dashboard derives its event name, date, status and 26-day countdown from backend calendar evidence. Live snapshot tools expose that same calendar evidence. An integration test checks the source data, campaign text, seasonal audience (48 analytical / 28 eligible), unchanged incremental metrics, dashboard and privacy-safe voice facts together. Prior Navratri runtime data is archived locally before rebuilding the active demo.

The selected opportunity rows, campaign opportunity IDs and weekly suggested-campaign evidence now persist the actual seasonal portfolio, including New Year, instead of retaining the displaced third opportunity. Chrome verified the New Year banner, 26-day countdown, December snapshot, ranked New Year opportunity and generated campaign; browser console inspection showed no errors or warnings before the final portfolio refresh. The full 78-test Python suite passes.

## Demo reset and evidence navigation

Reset demo is an authenticated, same-origin dashboard action with an explicit confirmation dialog. It is restricted to marked synthetic runtimes, refuses active voice/analysis/planning/mutations, prepares the clean history in a separate process, archives the prior database, and restores Weeks 1–3 while retaining valid browser sessions. It stages Week 4 and publishes a reset event above the old outbox cursor. Pending actions, plans and transcripts are cleared from the active demo; the archive retains prior database records.

The Gemini planning trace and campaign analysis bulletin are native details disclosures, collapsed on load and after reset. The Live `explain_steps` tool opens both and focuses their summary, returning run-scoped recorded analysis steps. It does not start a new strategy review or claim to reveal private reasoning. Stale evidence requires context refresh.

Floating voice UI options and compatibility limits are documented in [voice-orb-research.md](voice-orb-research.md); the in-page microphone bubble is now implemented, while audio-reactive graphics and pop-out windows remain optional future work.

Chrome verified both sections collapsed after reload, manual expansion, and the shared open-and-scroll behavior through Agent activity. The reset dialog’s cancel path retained Run #4; confirmation restored Run #3, 75 customers and an empty queue without restarting the server. Both disclosures collapsed and the transcript cleared. Browser console inspection showed no errors/warnings after reset. The Live navigation event itself is covered by the tool test; a new spoken request to Gemini was not used for this browser check.

## Floating mic and contextual navigation

The lower-right microphone bubble starts the existing Live session and toggles its controls while connected. Hide or Escape closes the panel without stopping voice; End session releases audio. Connection/listening/working/speaking/muted states update its accessible label and status indicator. Exact-action proposals automatically reveal their confirmation controls.

Business-summary questions call `get_business_summary` before narration. This returns the same aggregate snapshot as the dashboard and sends a run-scoped focus event for the four summary metrics. Stale sessions refuse to narrate mismatched evidence. Successful Live analysis and dashboard analysis navigate to campaigns after authoritative state loads; successful strategy-review completion also navigates there. Replayed outbox history and failed planning do not trigger navigation. Pending edits defer refresh and navigation.

Automated verification: 80 Python tests and 7 Node tests pass, including current summary facts/privacy/navigation, stale-run refusal, analysis focus, failure silence, and fresh-versus-replayed dashboard events.

Chrome verification through the native controller (DevTools MCP unavailable): clicking Analyse change advanced the prepared demo from Run #3 to #4 and focused the Approval queue. The bubble opened the voice panel with existing microphone permission; End session removed Chrome’s recording indicator. Hiding the panel restored the compact button. Dispatching the actual Live summary-focus event through DevTools focused `metrics`, with its top at 24 px. Console showed no errors/warnings; Network showed HTTP 200 for the navigation helper, scripts, latest state and plan endpoint, plus 101 for the dashboard WebSocket. The new spoken question itself was not rehearsed; tool behavior and prompt routing are covered separately. The local demo is left on Run #4 with the three campaign suggestions.

## Analysis database-lock fix

The live demo produced `sqlite3.OperationalError: database is locked` while a new CRM analysis was drafting campaigns. Every dashboard/session connection dropped and recreated an index, and analysis held a write transaction across model calls. Index migration now checks the stored definition and only rebuilds when needed. Model drafts are prepared before the atomic snapshot/campaign/outbox publication transaction. The transaction rechecks source identity to retain idempotency when analyses overlap.

Regression checks open a polling connection during an active writer transaction and hold a fake model response while dashboard reads, session reads and voice readback updates execute. Full suite: 82 Python tests and 7 JavaScript tests pass.

Fresh browser rehearsal after the fix: Reset demo restored Run #3, then Analyse change completed Run #4 with the three campaign suggestions. Chrome DevTools showed no errors/warnings, HTTP 200 for latest state and plan refreshes, and HTTP 200 for a repeated `/api/run-proactive` request. The running server was restarted with the fix. The spoken analysis request was not repeated during this verification.

## Campaign requests and split voice panel — 7 December 2026

“Show me the campaigns” / “campaign dikhao” now routes through `list_review_campaigns`, which returns saved campaign evidence and focuses the Campaigns section. Stale session evidence is rejected; the request never starts a new analysis.

The expanded voice panel reserves a 300 px column on desktop. At widths up to 900 px it becomes a compact bottom pane with an independently scrolling dashboard above it. It retains microphone, session, transcript and exact-action controls. Closing or Escape restores dashboard space without ending the session; the mic bubble returns when the panel is hidden.

Verification: 84 Python tests and 7 JavaScript tests pass. New tool tests assert campaign focus with saved evidence, no analysis/planning side effects, privacy and stale-session refusal. Chrome showed the expanded desktop panel in its reserved column; microphone startup reached Listening and End session released it. DevTools Console showed no errors or warnings. A spoken campaign-navigation request and the narrow-screen split were not manually rehearsed in this pass.

## Greeting only and voice-controlled draft edits — 7 December 2026

The uncommitted proactive layer was removed at the owner's request: no recommendation generation, suggestion cards, cooldown writes, or unsolicited follow-up prompts remain. Voice startup retains a short greeting followed by an open question and waits for the owner. The startup event contains no business facts and is never an action confirmation. Existing recorded suggestion-history rows are unused.

The Live `edit_campaign_message` tool now handles copy on both suggested campaigns and created drafts. The assistant reads the current copy, rewrites it from the owner's requested tone or wording, focuses that campaign and proposes an exact readback. Confirmation preserves campaign status, offer and draft-creation state, increments the version, and publishes the normal dashboard refresh. Editing does not implicitly create, approve or send a campaign. Closed/stale campaigns, unsupported offers, stale versions and interrupted/unconfirmed changes remain rejected.

Verification: 86 Python tests and 7 JavaScript tests pass. New checks cover confirmed suggested-copy editing with no creation/approval/delivery, absence of recommendation fields/tools, and greeting-only startup transport; existing created-draft, policy and stale-version checks remain green.

Chrome verification after restart: reloading removed the proactive dashboard text/card. Starting voice spoke “Hello! I am your Growth Officer. How can I help…” with no business summary or unsolicited recommendation. End session released the microphone. DevTools Console showed no errors/warnings. The full spoken edit interaction was not repeated in this pass; confirmed edits are covered by the tool/transaction tests.

## Planner enabled — 7 December 2026

The local voice launcher now defaults `PROACTIVE_PLANNER_ENABLED` to `1`, respecting an explicit environment override. Restart confirmed “Gemini strategy planner: enabled (on request only)”. No strategy review or inbox analysis was started; the prepared runtime remains on completed Run #3. Greeting-only voice behavior remains in place. Other entry points retain their existing configuration defaults.

## Planning trace access and requested review execution — 7 December 2026

`get_planning_evidence` now opens the Gemini planning trace alone and returns the saved fields used by the dashboard: executive summary, status/decision/provenance, investigation tool calls and results, observations, hypotheses, critique, validation, initiatives, rejected opportunities and owner questions. Owner answer text is excluded; the payload passes the model privacy boundary. Missing reviews explicitly return available=false, and stale evidence is rejected. Reading or opening the trace never starts a new review.

The earlier tool projection used `summary`/`critic` although persistence uses `executive_summary`/`critique`, so important strategy detail was absent. The mapping and explain-steps summary are corrected. Only this requested section was added to navigation; the previously reverted all-section tool remains absent.

The Live prompt and tool description explicitly map requests for a new strategy/Gemini review or campaign planning to `start_planning`, separately from inbox analysis or explanation. This asynchronous tool now waits for the saved job outcome instead of returning only an initial job ID, is exempt from the generic 30-second read timeout, reports running work in the dashboard and cannot claim completed campaigns on failed/blocked runs. Duplicate starts on the same active snapshot reuse the job; disabled planning fails before starting work.

Validation: 92 Python tests and 8 JavaScript tests pass. New checks cover detailed trace projection, missing/stale/private evidence, isolated trace expansion, review completion waiting without inbox import, failed/blocked outcomes and the disabled-planner error.

Verification against real Gemini Live with `tools.smoke_planning_routing --run`: synthetic requests selected `start_planning` for a new Week 3 review and `get_planning_evidence` for trace/hypothesis questions. Backend tools were not executed by this smoke test. Chrome's actual Live focus event opened only the requested trace and focused its summary (`traceOpen:true, bulletinOpen:false, focused:true`); Console initially showed no errors/warnings. Browser requests returned HTTP 200 for dashboard and saved-plan state. The current snapshot is Run #3 with no saved review, so its empty trace is expected until a new review is requested.
