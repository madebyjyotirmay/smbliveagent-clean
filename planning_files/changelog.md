# Engineering changelog

This file records implementation work, observed behavior, fixes, verification, and known limitations for the Salon Growth Agent. Newest entries appear first.

## 2026-09-01 — Reproducible GitHub demo package

### Repository packaging

Files:

- `.gitignore`
- `demo-data/week-on-week-growth-story/week-01-normal/*.csv`
- `demo-data/week-on-week-growth-story/week-02-risk/*.csv`
- `demo-data/week-on-week-growth-story/week-03-pre-demo/*.csv`
- `demo-data/week-on-week-growth-story/week-04-demo-day/*.csv`
- `tools/prepare_hackathon_demo.py`

Changes:

- Made the cumulative Week 1–4 customer and appointment CSV exports the only demo-data fixtures committed to Git.
- Excluded local SQLite runtimes, inboxes, backups, alternate data stories, manifests, generated calendars, and data-generation scripts.
- Removed the two deterministic fixture generators from version control while keeping their exact paths ignored for local use.
- Changed demo preparation to import Weeks 1–3 as campaign-free history, stage Week 4 for the proactive demo action, and create the Navratri runtime policy without another committed data artifact.

### Reproducible setup and notifier handover

Files:

- `docs/reproducible-testing-instructions.md`
- `README.md`
- `planning_files/instructions.md`
- `planning_files/docs/cloud-run-setup-instructions.md`
- `planning_files/docs/cloud-run-iam-handover-instructions.md`
- `docs/hackathon-demo-setup-instructions.md`
- `docs/hackathon-demo-runbook.md`
- `planning_files/docs/telegram-cloud-run.md`
- `docs/weekly-snapshot-upload.md`
- `planning_files/docs/combined-planning-telegram-notification-handover.md`

Changes:

- Added one clean-clone procedure for dependency installation, automated checks, demo reset, shared runtime selection, Vertex AI, dashboard and Telegram startup, and the complete demo sequence.
- Added a private Cloud Run notifier procedure using Secret Manager, separate runtime and caller service accounts, Cloud Run Invoker, short-lived impersonated identity tokens, and HMAC verification.
- Replaced machine-specific paths, personal accounts, fixed cloud project values, and fixed Telegram chat IDs with generic placeholders.
- Consolidated older setup documents onto the maintained reproducible procedure to avoid conflicting deployment instructions.

### Verification

- Confirmed repository documentation contains no personal filesystem path, account, project, or Telegram chat ID from the development machine.
- Confirmed ignored runtime databases and local fixture generators remain excluded while all eight Week 1–4 CSV fixtures are eligible for version control.
- Exported the staged Git index into a clean temporary directory and ran demo preparation there successfully.
- Confirmed the reproduced runtime contains three completed historical runs, zero campaigns, zero Gemini plans, a staged Week 4 inbox, and a generated seasonal calendar.
- The test suite passed 43 non-network tests; three localhost HTTP endpoint tests were blocked by the restricted test environment before binding a socket. Those same endpoint tests passed in the preceding full regression run before this documentation-and-fixture packaging change.

## 2026-09-01 — Gemini review refreshes dashboard approval queue

### Problem

- A successful Gemini review committed campaigns that were immediately visible through Telegram and `/api/campaigns`.
- The dashboard approval queue remained empty until **Run proactive check** was selected.
- `runGeminiPlan()` refreshed only the plan detail endpoint, leaving the browser's in-memory campaign list unchanged.

### Fix

Files:

- `static/app.js`

Changes:

- After a successful Gemini planning run, the dashboard now loads the persisted plan and reviewable campaign queue in parallel.
- Replaced stale `state.campaigns` with the server's `/api/campaigns` response before rendering the approval queue.
- Added one shared campaign-review renderer so the queue, decision counter, navigation badge, owner state, and brief title update together after planning and owner decisions.

### Verification

- `node --check static/app.js` and `git diff --check` passed.
- The full regression suite passed all 46 tests.
- Local browser verification loaded the persisted three-campaign approval queue, matching navigation and decision counters, with no console warnings or errors.
- A second live Gemini click was intentionally not performed during verification because it would send another real Telegram notification.

## 2026-09-01 — Explicit Gemini investigation and evidence contracts

### Prompt strengthening

Files:

- `growth_agent/prompts.py`
- `growth_agent/planner.py`
- `planning_files/test_proactive_planning.py`

Changes:

- Bumped the planner prompt version to `planner-v3-explicit-contract` and the repair prompt to its matching v3 contract.
- Defined investigation as complete only when Gemini can populate every required `growth-plan-v1` field from collected tool evidence.
- Added an eight-step completion checklist covering mandatory opportunity and seasonal tools, inspection of every selected opportunity, evidence references, hypotheses, complete initiatives, rejections, owner questions, review triggers, and the exact top-level shape.
- Enumerated all nine top-level plan fields and every nested observation, hypothesis, initiative, rejection, owner-question, and review-trigger argument with type and constraint guidance.
- Enumerated the call arguments and returned evidence fields for all eight planning tools, including their common `result_id`, `tool_name`, `data`, and `warnings` envelope.
- Explicitly prohibited the malformed `{type,evidence,decision,initiatives}` response observed in Plan #4.
- Added the authoritative `GROWTH_PLAN_SCHEMA` to the per-run model brief as `required_terminal_schema` so prompt text and runtime schema remain aligned.
- Strengthened the repair prompt to require the same exact nine-field contract without generic wrappers.
- Added a regression test that checks every plan field and every allow-listed planning tool is named in the prompt.

### Verification

- Prompt-contract and structural-diagnostic focused tests passed.
- The full regression suite passed all 46 tests.
- Python compilation and `git diff --check` passed.
- Existing SQLite `ResourceWarning` messages remain visible during proactive-planning tests; no test failed.

## 2026-09-01 — Gemini planning contract diagnostics

### Observed behavior

- Dashboard Plan #3 failed before critic review or deterministic validation with `GrowthPlan does not match the required top-level contract`.
- Persisted evidence showed four completed tool rounds while `MAX_PLANNING_TOOL_ROUNDS` defaulted to six.
- The planner therefore accepted an early terminal response from the tool-enabled request. That request deliberately has no JSON response schema, so Gemini's object shape was not schema-constrained.
- The earlier generic error did not preserve which top-level fields were missing or unexpected, so the exact malformed shape could not be recovered after the run.

### Diagnostic logging added

Files:

- `growth_agent/model_io.py`
- `growth_agent/contracts.py`
- `growth_agent/planner.py`
- `growth_agent/orchestrator.py`
- `planning_files/server.py`
- `planning_files/test_proactive_planning.py`

Changes:

- Added safe response-shape logs containing candidate count, finish reason, part types, text length, and JSON top-level keys only.
- Added planner turn, tool-round, tool-name, early-terminal, and schema-constrained-terminal logs.
- Added planning lifecycle logs with plan ID, snapshot ID, current stage, failure category, and sanitized exception.
- Contract failures now identify missing and unexpected top-level fields in both terminal logs and the persisted/UI-safe error.
- Logging deliberately excludes model text, thought parts, tool arguments, raw evidence, customer records, and credentials.
- `planning_files/server.py` now defaults to `INFO` logging and accepts `SALON_LOG_LEVEL`.
- Added a regression test confirming structural diagnostics do not log plan content.

### Current conclusion

- Root cause class is confirmed: an unconstrained early terminal planner response did not match `growth-plan-v1`.
- The precise missing/unexpected field names for historical Plan #3 are unrecoverable because the raw terminal response was not stored.
- This change adds diagnostics only; changing early-terminal handling to force a schema-constrained terminal pass is a separate behavioral fix.

### Verification

- The new structural logging test passed and confirmed plan content is not written to logs.
- The full regression suite passed all 45 tests.
- Python compilation and `git diff --check` passed.
- Existing SQLite `ResourceWarning` messages remain visible during the proactive-planning tests; no test failed.

## 2026-09-01 — Combined CRM and Gemini planning notification

### Outcome

Connected newly committed Gemini campaign plans to the existing outbound Telegram gateway. A successful planning review can now produce one proactive owner message with clearly separated latest CRM facts and new Gemini campaign proposals, without presenting the planning click as a new weekly import.

### Implementation

Files:

- `planning_files/server.py`
- `agent_runtime.py`
- `planning_files/cloud_notifier.py`
- `planning_files/test_agent_workflow.py`
- `planning_files/test_telegram_assistant.py`
- `planning_files/docs/combined-planning-telegram-notification-handover.md`

Changes:

- Added a post-commit notification call to `POST /api/planning-runs`.
- Limited planning notifications to new `awaiting_owner` results with committed campaign IDs; recalled, failed, blocked, monitoring, and empty results do not claim that new proposals exist.
- Added a combined Telegram renderer with `Latest customer data` and `New Gemini campaign review` sections.
- Included distinct snapshot and plan IDs, campaign count, plan summary, campaign objectives, expected values when present, and principal risks when present.
- Added the plan-specific deduplication key `planning-run-<plan_id>` while retaining `weekly-run-<run_id>` for weekly-import notifications.
- Reused one authenticated Cloud Run sender for both message types, preserving the audience-restricted identity token, HMAC signature, and **Review in bot** keyboard.
- Kept delivery best-effort so notification failure cannot roll back the database transaction or hide the completed plan from the dashboard.

### Problems addressed

- Completing **Review with Gemini** updated the dashboard but did not proactively notify the Telegram owner.
- Reusing the weekly-only notification unchanged would have implied that the planning action imported another CRM increment.
- Sending separate messages would have split the business context from the campaign recommendation; the new format keeps both in one notification.

### Verification status

- Added focused tests for combined message content, plan-specific event ID, and planning endpoint-to-notifier wiring; all 3 passed.
- The full regression suite passed all 41 tests.
- Python compilation for the changed notifier, runtime, server, and test modules passed.
- `git diff --check` passed.
- The suite continued to emit existing SQLite `ResourceWarning` messages; no test failed.
- Live Cloud Run and Telegram delivery still needs to be exercised; see `planning_files/docs/combined-planning-telegram-notification-handover.md`.
- Real Gemini summary length and campaign display order remain explicit follow-up checks.

## 2026-08-31 — Explainable eligibility, seasonal demo story, and Telegram campaign revisions

### Outcome

Implemented the backend and fixture work for the hackathon growth-agent story without modifying the pre-existing Growth Command Center dashboard. The prototype now evaluates customer eligibility through local reason-coded rules, treats delivery availability as a demo assumption, creates a Navratri campaign from a local seasonal calendar, retains owner Telegram context in SQLite, and turns a premium/no-discount Telegram request into a confirmable campaign revision.

### Deterministic campaign eligibility

Files:

- `growth_agent/eligibility.py`
- `agent_runtime.py`
- `growth_agent/materializer.py`
- `planning_files/assistant_tools.py`
- `planning_files/test_eligibility.py`
- `planning_files/test_agent_workflow.py`

Changes:

- Added the `eligibility-v1` policy module with reason-coded cohort, service, behavioural, future-booking, campaign-overlap, recent-outreach, and capacity checks.
- Added aggregate eligibility summaries with campaign-ready counts and suppression breakdowns; recipient identities remain local and are not provided to the model.
- Preserved candidate profiles through the analytical transaction so campaign eligibility is evaluated against the actual selected audience.
- Updated recipient persistence to store included and excluded rule reasons with the local campaign record.
- Changed the hackathon prototype assumption from consent-blocked delivery to delivery available. Campaigns that pass business policy now report `ready`; no customer delivery provider was added.
- Added campaign-detail aggregate eligibility explanations for owner questions such as “Why is campaign #3 eligible?”

### Seasonal Navratri campaign planning

Files:

- `growth_agent/seasonal.py`
- `planning_files/server.py`
- `agent_runtime.py`
- `planning_files/test_seasonal.py`

Changes:

- Added local seasonal-event configuration with event date, lead-time window, relevant services, and campaign themes.
- Added a deterministic seasonal candidate for active event windows. It can combine service-cycle-due, loyal/VIP, and recent first-time customers while preserving the underlying campaign eligibility rules.
- Added the policy-bounded `seasonal-priority-value-add-v1` offer: priority festive booking plus a complimentary finishing touch, rather than a blanket discount.
- On an active seasonal event, the runner prioritizes a rebooking campaign, a win-back campaign, and the seasonal candidate for the demo portfolio.

### Telegram owner memory and confirmable revisions

Files:

- `agent_runtime.py`
- `planning_files/assistant_tools.py`
- `planning_files/telegram_agent.py`
- `planning_files/test_telegram_assistant.py`

Changes:

- Added SQLite-backed owner conversation turns and campaign references so a restarted Telegram process can recover recent context.
- Added aggregate campaign drill-down context to the analytical assistant; no names, phone numbers, emails, recipient lists, or appointment rows are returned.
- Added a deterministic owner-change proposal flow for requests such as “Make campaign #3 more premium and remove discounts.”
- The bot previews the new offer, requires an **Apply change** callback, checks that the campaign has not changed in the interim, stores the revision, and keeps it in the owner review flow.
- Added expiration and single-use protection for campaign-change proposals.

### Cumulative hackathon fixtures and isolated runtime

Files:

- `tools/build_hackathon_demo_data.py`
- `tools/prepare_hackathon_demo.py`
- `docs/hackathon-demo-runbook.md`
- `docs/hackathon-demo-capabilities.md`
- `agent_runtime.py`

Changes:

- Added a fake, cumulative four-week salon CRM story with stable regulars, service-cycle-due Hair Spa customers, lapsed high-value Facial customers, loyal festive-service customers, and recent first-time customers.
- Added a local Navratri calendar fixture whose final snapshot is exactly 21 days before the configured event date.
- Added a demo-preparation command that observes the first three weekly snapshots without creating obsolete drafts, then materializes the final scheduled portfolio in an isolated SQLite database.
- Added `SALON_GROWTH_DATA_DIR` so the dashboard and Telegram process can run against the prepared demo database without replacing the developer’s normal `data/salon_growth.sqlite3`.
- Verified the prepared fixture contains four completed runs and ends with 28 eligible rebooking customers, 18 eligible win-back customers, and 30 eligible Navratri customers.

### Weekly snapshot uploads and notification parity

Files:

- `planning_files/server.py`
- `tools/upload_weekly_snapshot.py`
- `docs/weekly-snapshot-upload.md`
- `planning_files/test_agent_workflow.py`

Changes:

- Made `POST /api/run-agent`, which backs **Run uploaded snapshot**, call the Cloud Run notification flow after the uploaded snapshot is committed.
- Added a CLI uploader that posts a complete customer and appointment CSV pair to that same local endpoint; it does not access SQLite or Cloud Run credentials directly.
- Documented the normal-database workflow, including starting the server without `SALON_GROWTH_DATA_DIR`, so existing database history is retained.
- Added a focused HTTP test confirming that an uploaded snapshot completes before exactly one notification attempt is made.

### Dashboard scope

- The Growth Command Center dashboard was already implemented in the working tree and documented in `docs/dashboard-handover.md`.
- This session intentionally did not modify `static/index.html`, `static/styles.css`, or `static/app.js`.

### Verification and observed issues

- `python3 -m unittest` passed all 31 tests when allowed to bind the existing loopback HTTP test server.
- Focused eligibility, seasonal, Telegram, and campaign-workflow tests passed 16 tests.
- `python3 -m py_compile` passed for the changed runtime, assistant, Telegram, eligibility, seasonal, and demo-preparation modules.
- `git diff --check` reported no whitespace errors.
- The full suite continues to print existing SQLite `ResourceWarning` messages from proactive-planning connections; no tests failed.
- Starting Telegram with the literal placeholder `YOUR_BOT_TOKEN` returned Telegram HTTP 404. This indicates an invalid placeholder token, not an application defect; use the real bot token and verify it with Telegram `getMe` before starting polling.

## 2026-08-29 — Weekly Telegram analyst, Cloud Run notifications, and two-stage approval

### Outcome

Implemented an owner-only Telegram assistant that reports deterministic weekly changes, answers natural-language campaign questions using sanitized aggregate evidence and Vertex AI Gemini, and enforces two separate human decisions: approval to create an exact campaign draft, followed by final permission for sending. Added a stateless, HMAC-authenticated Cloud Run service for proactive Telegram notifications while keeping SQLite and customer data local.

The repository was clean before implementation. Commit `48eac08` (`feat: add proactive Gemini growth planning agent`) is the pre-change checkpoint.

### Incremental weekly snapshots

Files:

- `agent_runtime.py`
- `planning_files/test_agent_workflow.py`

Changes:

- Added durable `weekly_snapshots` records linked to the current and previous completed analytical runs.
- Counted appointments and revenue first observed in the current import rather than presenting cumulative history as weekly activity.
- Counted distinct customers with newly observed appointments.
- Defined relapse as movement from any non-`At risk` cohort into `At risk` between completed snapshots.
- Defined reactivation as a previously `At risk` customer with a newly observed visit who is no longer `At risk`.
- Persisted new-profile counts, cohort transitions, selected campaign opportunities, metric definitions, and the observed visit-date range.
- Marked the first import as a baseline and excluded that historical baseline from weekly revenue percentage comparisons.
- Added `/weekly` Telegram formatting for visits, appointments, new profiles, relapse, reactivation, incremental revenue, and suggestion count.

Problems addressed:

- The prior dashboard compared cohort movements but did not retain a weekly incremental business record.
- Cumulative appointment and revenue totals could not truthfully answer “what happened last week?”

### Two-stage owner authorization

Files:

- `agent_runtime.py`
- `growth_agent/materializer.py`
- `growth_agent/tools/registry.py`
- `planning_files/server.py`
- `static/app.js`
- `planning_files/test_agent_workflow.py`
- `planning_files/test_proactive_planning.py`

Changes:

- New analytical campaigns start as `suggested` instead of immediately appearing as created drafts.
- Added `create` as the first owner decision, moving a suggestion to `awaiting_approval` and recording `draft_created_at`.
- Retained `approve` as a separate final send-permission decision and added `send_authorized_at`.
- Allowed rejection at either the suggestion or exact-draft stage.
- Kept message editing and Gemini copy refinement restricted to created drafts.
- Updated active fingerprint deduplication and staleness checks to cover both suggestions and drafts.
- Added ten-minute, single-use confirmation tokens bound to the campaign's `updated_at` version.
- Rejected final confirmation if the campaign changed after the owner requested confirmation or if its review window expired.
- Updated the dashboard to render **Suggested**, **Create draft**, **Awaiting send permission**, and **Approve for sending** states.
- Updated the default campaign API query to return both suggestions and drafts requiring review.

### Intelligent Telegram campaign analyst

Files:

- `planning_files/assistant_tools.py`
- `planning_files/campaign_assistant.py`
- `planning_files/telegram_agent.py`
- `planning_files/test_telegram_assistant.py`

Changes:

- Added outbound Telegram `getUpdates` long polling without opening a local inbound port.
- Refused startup when a Telegram webhook is still configured.
- Restricted messages and callbacks to the configured owner ID and private owner chat.
- Persisted processed Telegram update IDs so replayed updates cannot repeat decisions.
- Added `/weekly`, `/review`, `/pending`, `/help`, and natural-language analysis questions.
- Added short conversational context for follow-up questions.
- Exposed only allowlisted aggregate assistant tools for weekly facts, campaign summaries, referenced campaigns, and ranked opportunities.
- Blocked likely phone numbers and email addresses before a question can be sent to Vertex AI.
- Added a deterministic analytical fallback when Vertex AI credentials or model access are unavailable.
- Recorded assistant turns in the audit event stream using a question fingerprint, source, and tool names; raw owner text is not persisted.
- Added explicit Telegram buttons for creating a draft, rejecting an item, and granting final send permission.
- Continued to block actual customer delivery when marketing consent is unavailable.

### Cloud Run Telegram notification gateway

Files:

- `planning_files/cloud_notifier.py`
- `planning_files/cloud_run_notifier.py`
- `planning_files/Dockerfile`
- `.dockerignore`
- `planning_files/docs/telegram-cloud-run.md`
- `README.md`

Changes:

- Added a minimal non-root Cloud Run container with `/health` and `/notify` endpoints.
- Added HMAC-SHA256 request authentication using the exact request body and timestamp.
- Rejected notification requests outside a five-minute replay window, bodies over 64 KiB, invalid signatures, and unsupported fields.
- Kept the Telegram token and notifier shared secret outside the image through Cloud Run Secret Manager bindings.
- Limited Cloud Run to preformatted aggregate notification text and inline buttons; it has no local database or campaign-decision access.
- Added best-effort notification after scheduled local analysis commits. Notification failure cannot roll back or invalidate the local analytical run.
- Documented Cloud Run source deployment, Secret Manager configuration, local polling, security boundaries, and recommended demo evidence.

### Verification

- `python3 -m py_compile agent_runtime.py planning_files/assistant_tools.py planning_files/campaign_assistant.py planning_files/telegram_agent.py planning_files/cloud_notifier.py planning_files/cloud_run_notifier.py` completed successfully.
- `python3 -m unittest -v` passed all 20 tests, including the temporary localhost campaign API.
- `node --check static/app.js` completed successfully.
- `git diff --check` reported no whitespace errors.
- Browser verification used an isolated temporary SQLite database and localhost port `8788`.
- The rendered dashboard showed three `Suggested` campaign cards and **Create draft** controls.
- Selecting **Create draft** changed the campaign to **Awaiting send permission**.
- Selecting **Approve for sending** changed it to **Approved**.
- Both decision requests returned HTTP 200 and the browser console contained no warnings or errors.

### Known limitations and unverified integrations

- Live Telegram delivery and polling were not exercised because the bot token was deliberately not read or embedded during automated tests.
- The Cloud Run container was not deployed in this session; Google Cloud CLI is installed, but Docker is not available locally. Cloud Run source deployment can build the supplied planning_files/Dockerfile remotely.
- Live Vertex AI conversational answers require ADC, `GOOGLE_CLOUD_PROJECT`, and Vertex AI access. Automated tests cover the deterministic fallback and privacy boundary.
- The first imported CRM file is a historical baseline, not a true one-week period. Reliable week-over-week revenue percentage begins after two non-baseline incremental imports.
- Correct incremental appointment counts assume stable transaction identity in complete CRM exports. A materially altered transaction can appear as newly observed.
- Customer-message delivery remains intentionally unimplemented and consent-blocked even after final owner permission.
- Python 3.14 emitted `ResourceWarning` messages from existing proactive-planning SQLite repository connections during one focused test run; the tests still passed, but connection cleanup in those pre-existing repository helpers remains worth tightening.

## 2026-08-28 — Visible Gemini proactive planning trace

### Outcome

Implemented an owner-visible, auditable Gemini planning workflow on the localhost dashboard. The UI now shows what triggered a review, which privacy-checked read tools Gemini selected, the sanitized evidence returned by Python, the resulting observations and hypotheses, critic feedback, deterministic policy validation, owner questions, and any validated initiatives.

The trace intentionally exposes an action and evidence record rather than private model chain-of-thought. Gemini can inspect bounded customer-level behavioral features, but it does not receive customer identities or delivery coordinates.

### How to run the project

#### 1. Open the project directory

```bash
cd <repository-directory>
```

The server binds only to `127.0.0.1` on port `8787`, so it is available from the local computer and is not exposed to the network by default.

#### 2. Create the Python environment

Python 3 is required. Create a local virtual environment and install the pinned project dependency range:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

The current Python requirement file installs Google Gen AI SDK version `2.x` for Vertex AI access. The deterministic CRM analysis and dashboard can run without Gemini credentials; the proactive Gemini planner requires the additional configuration below.

#### 3. Start the dashboard without the proactive Gemini planner

```bash
.venv/bin/python -m planning_files.server
```

Open `http://127.0.0.1:8787` in Chrome. This mode supports local CRM analysis, deterministic opportunity ranking, the owner campaign queue, and rules-based fallback drafts. The **Run new Gemini review** control requires the planner flag and Vertex configuration from step 4.

Stop the foreground server with `Ctrl+C`.

#### 4. Configure Vertex AI and enable the proactive Gemini planner

The planner uses Google Cloud application-default credentials. It does not use or require a Gemini API key stored in the repository.

One-time Google Cloud setup:

```bash
gcloud init
gcloud config set project YOUR_PROJECT_ID
gcloud services enable aiplatform.googleapis.com
gcloud auth application-default login
```

The authenticated user must have permission to call Vertex AI, normally through `roles/aiplatform.user`. Billing and the Vertex AI API must be enabled for the selected project.

Start the full application:

```bash
export PROACTIVE_PLANNER_ENABLED=1
export GOOGLE_CLOUD_PROJECT="YOUR_PROJECT_ID"
export GOOGLE_CLOUD_LOCATION="global"
export VERTEX_GEMINI_MODEL="gemini-3.5-flash"
export GEMINI_THINKING_LEVEL="medium"
.venv/bin/python -m planning_files.server
```

`VERTEX_GEMINI_MODEL` and `GEMINI_THINKING_LEVEL` are optional because the values shown above are the current defaults. `PROACTIVE_PLANNER_ENABLED=1` and `GOOGLE_CLOUD_PROJECT` are required for the proactive Gemini review.

#### 5. Load CRM data

Two sample CSV files are included:

- `sample/customers.csv`
- `sample/appointments.csv`

For a one-off run:

1. Open `http://127.0.0.1:8787`.
2. Select the two files in **Source control**.
3. Choose **Run uploaded snapshot**.
4. Wait for the dashboard metrics, cohorts, opportunities, and campaign queue to refresh.

For the watched-inbox workflow, place complete exports at:

```text
data/inbox/customers.csv
data/inbox/appointments.csv
```

Then choose **Run proactive check** in the dashboard, or run the same cycle from the command line:

```bash
.venv/bin/python agent_runtime.py --trigger scheduled
```

The application creates `data/salon_growth.sqlite3` automatically and stores completed snapshots, cohorts, opportunities, campaign drafts, planning traces, owner questions, and decisions there.

#### 6. Run and inspect Gemini's agentic review

After at least one analytical snapshot has completed:

1. Scroll to **Gemini planning trace**.
2. Choose **Run new Gemini review**.
3. Keep the server process running while Gemini investigates. The button displays **Gemini is investigating…** and remains disabled until the request finishes.
4. Inspect the four stages: **Triggered**, **Investigated**, **Proposed**, and **Guarded**.
5. Expand entries under **What Gemini chose to inspect** to see sanitized tool arguments, warnings, result references, and returned evidence.
6. Review observations, hypotheses, critic issues, policy validation, owner questions, and validated initiatives.

The live demonstration took roughly twelve minutes because it used six tool rounds plus critic, validation, and repair processing. Do not close the server or browser tab during an in-progress synchronous review.

A safe result may display **Policy blocked / Ask owner**. This is expected when marketing consent, booking capacity, or a consistent structured initiative is unavailable. A blocked plan does not automatically launch a campaign.

#### 7. Call the planning API directly

Find the latest completed analytical snapshot in the dashboard response or `GET /api/latest`, then submit its numeric run ID:

```bash
curl -s http://127.0.0.1:8787/api/latest
curl -s -X POST http://127.0.0.1:8787/api/planning-runs \
  -H 'Content-Type: application/json' \
  -d '{"trigger_type":"monday_review","snapshot_id":6,"force_review":true}'
curl -s 'http://127.0.0.1:8787/api/plans/latest?snapshot_id=6'
```

Replace `6` with the current snapshot run ID. `force_review: true` creates a fresh review; when it is false, the orchestrator may recall a suitable existing valid plan for the same snapshot.

Additional inspection endpoints:

```text
GET /api/plans?limit=20
GET /api/plans/{plan_id}
GET /api/campaigns
GET /api/inbox
```

#### 8. Verify the installation

Run the complete Python suite and the frontend syntax check from the project root:

```bash
.venv/bin/python -m unittest -v
node --check static/app.js
```

Expected result for the implementation recorded in this entry: twelve Python tests pass and the JavaScript syntax check exits successfully.

For localhost UI changes, also follow `AGENTS.md`: use the Chrome DevTools MCP workflow to exercise the changed interaction and inspect visible state, fetch/XHR requests, and console messages.

#### Troubleshooting

- **Address already in use:** another process is already bound to `127.0.0.1:8787`. Stop the earlier server with `Ctrl+C` before starting a replacement.
- **Planner unavailable or configuration error:** confirm `PROACTIVE_PLANNER_ENABLED=1`, `GOOGLE_CLOUD_PROJECT`, ADC login, Vertex AI API access, billing, and the Vertex AI User permission.
- **No snapshot is available:** upload both sample CSV files or place complete exports in `data/inbox/` and run the proactive check before requesting a Gemini review.
- **Policy blocked:** inspect owner questions and validation findings. Missing consent or capacity is a business-data prerequisite, not a server failure.
- **Long-running review:** the current endpoint is synchronous. Leave the server and page open; inspect the terminal log for the eventual `POST /api/planning-runs` response.
- **Identical exports appear reused:** snapshot reuse is intentional under the same policy version. Use the Gemini review button or `force_review: true` when a fresh model review of the same snapshot is required.

### Localhost browser-verification rule

Files:

- `AGENTS.md`

Changes:

- Added the official Chrome DevTools for agents workflow as the required method for inspecting localhost deployments.
- Required verification of rendered UI state, relevant network traffic, console errors, and changed user-visible interactions.
- Kept command-line tests as complementary checks rather than substitutes for browser verification.
- Referenced `https://developer.chrome.com/docs/devtools/agents/get-started` directly in the project instructions.

Environment setup:

- Installed the official Chrome DevTools MCP server with `codex mcp add chrome-devtools -- npx chrome-devtools-mcp@latest`.
- Verified the server was enabled and used it against `http://127.0.0.1:8787`.

### Detailed plan persistence and retrieval

Files:

- `growth_agent/repositories.py`
- `growth_agent/runtime.py`
- `planning_files/server.py`

Changes:

- Added repository-level retrieval of a complete planning run by plan ID.
- Detailed plan responses include parsed plan, critique, validation, sanitized tool calls, warnings, initiatives, and owner questions.
- Added latest-plan lookup, optionally scoped to an analytical snapshot.
- Added runtime wrappers for detailed and latest-plan retrieval.
- Added `GET /api/plans/{id}`.
- Added `GET /api/plans/latest?snapshot_id={id}`.
- Retained `GET /api/plans?limit={n}` for compact plan history.
- The dashboard continues to start reviews through `POST /api/planning-runs`; `force_review: true` permits a deliberate fresh review of the same completed snapshot.

Product impact:

- The frontend no longer has to infer agent behavior from generated campaign cards.
- A user can inspect the precise evidence ledger behind a plan and distinguish model proposals from Python-enforced safety decisions.

### Gemini planning-trace interface

Files:

- `static/index.html`
- `static/app.js`
- `static/styles.css`
- `README.md`

Changes:

- Added a dedicated **Gemini planning trace** panel after the headline business metrics.
- Added **Run new Gemini review**, including a disabled investigation state while the request is in progress.
- Added loading, empty, completed, blocked, and failed-safe states.
- Added a four-stage trace:
  1. Triggered
  2. Investigated
  3. Proposed
  4. Guarded
- Added an expandable investigation ledger showing tool name, round, sanitized arguments, result reference, warnings, and JSON result.
- Added evidence-backed observation cards with confidence and evidence references.
- Added testable hypothesis cards.
- Added critic and deterministic-validator output.
- Added owner-question and validated-initiative sections.
- Added plan provenance: plan ID, Gemini model, prompt version, and completion time.
- Used the existing parchment, ink, leaf, ochre, and clay visual language. The trace uses borders and hierarchy rather than excessive nested cards.
- Added responsive behavior for narrow screens and retained semantic headings, live regions, buttons, and disclosure controls.
- Added an inline SVG favicon to eliminate an otherwise harmless `/favicon.ico` 404 console error.
- Documented the dashboard trace in `README.md` and clarified that it is an auditable action trace, not chain-of-thought.

### Customer-level behavioral inspection boundary

Files:

- `growth_agent/tools/registry.py`
- `growth_agent/tools/privacy.py`
- `planning_files/test_proactive_planning.py`

Behavior available to Gemini:

- Temporary pseudonymous `profile_ref` values scoped to the current in-memory planning run.
- Cohort and service family.
- Visit-frequency band.
- Service-cycle position band.
- Days-since-visit band.
- Lifetime-value and average-order-value bands.
- Recent-contact count.

Data excluded from Gemini:

- Customer names.
- Phone numbers.
- Email addresses.
- Raw or persistent customer keys.
- Direct delivery recipients.
- Exact monetary and timing values where behavioral bands are sufficient.

Safety behavior:

- Model payloads pass through the privacy boundary before being returned.
- Privacy checks fail closed when identifiers or contact-like values are detected.
- Behavioral samples are bounded and subject to the configured minimum group size.
- Gemini remains read-only. Python owns eligibility, approved offer IDs, critic review, deterministic validation, materialization, and owner approval.

### Opportunity-filter compatibility fix

Files:

- `growth_agent/tools/registry.py`
- `planning_files/test_proactive_planning.py`

Observed bug:

- Gemini requested strategic labels such as `retention`, `reactivation`, `frequency`, and `value` from `list_growth_opportunities`.
- Stored opportunities use owner-facing objectives such as `Win back a lapsed regular` and `Prompt a timely rebooking`.
- Exact-string filtering therefore returned zero opportunities even though twelve policy-eligible opportunities existed.

Fix:

- Made requested objective labels advisory rather than destructive.
- The tool first attempts normalized matching across objective, offer type, and cohort.
- When no exact semantic label matches, it returns the ranked policy-eligible portfolio and records this warning:
  - `No exact objective label matched; returned the ranked policy-eligible portfolio instead.`
- Campaign-history lookup now falls back to service-family history when an objective synonym has no exact historical match, with a warning in the evidence ledger.
- Added a regression test confirming that synonym-style filters still return opportunities and produce a warning.

### Read-tool budget and terminal-plan fix

Files:

- `growth_agent/planner.py`

Observed bug:

- The planner has a six-round read-tool budget.
- A real Gemini run used the sixth round and then requested an additional read tool instead of returning terminal `growth-plan-v1` JSON.
- The run failed safely with `Planner exceeded 6 read-tool rounds`, despite already collecting sufficient evidence.

Attempt not kept:

- The loop was first extended to allow a normal terminal response after six tool rounds.
- This did not solve the issue because Gemini used the extra turn to request another tool.

Implemented fix:

- After executing the sixth permitted read-tool round, Python now makes a terminal Gemini call with tools omitted.
- The terminal instruction explicitly says the read-tool budget is exhausted and requires `growth-plan-v1` using only collected evidence.
- This preserves the hard tool budget while giving Gemini one tool-free opportunity to synthesize the final plan.

### Failed-plan validation copy fix

Files:

- `static/app.js`

Observed bug:

- Plans that failed before validation displayed `0 guardrail issues found`, which could be misread as a successful validation result.

Fix:

- Failed plans without a validation payload now display `Validation not reached`.
- Completed validation still displays either `Passed deterministic validation` or the exact violation count.

### Live Gemini runs observed during implementation

#### Plan #1

- Gemini began a real Vertex AI investigation.
- Strategic objective labels did not match stored owner-facing objective text.
- The opportunity tool returned zero results.
- The run exposed the filter-contract mismatch and ended safely.

#### Plan #2

- After the filter fallback fix, Gemini received twelve policy-eligible opportunities.
- Gemini inspected multiple opportunities, prior campaign history, and ten pseudonymous customer behavior profiles.
- The run recorded sixteen tool calls across six rounds.
- Gemini attempted another tool call after the allowed budget and the run failed safely.
- This run exposed the need for a forced tool-free terminal synthesis call.

#### Plan #3

- Successfully returned a structured terminal plan after thirteen read-only tool calls across six rounds.
- Decision: `ask_owner`.
- Visible status: `POLICY BLOCKED`.
- Evidence-backed observations included:
  - Women's Haircut was the largest service family by customer volume and lifetime revenue.
  - The At risk cohort contained 637 customers and was the largest customer segment.
  - Three existing Women's Haircut campaign drafts were awaiting approval.
- Gemini produced three testable hypotheses covering second-visit conversion and win-back value-adds.
- Gemini requested two owner inputs:
  - A marketing-consent source.
  - Salon capacity and available booking limits.
- No campaign was automatically launched.

Critic findings on Plan #3:

- `CONTRADICTORY_OPPORTUNITY_STATUS`: the narrative treated a service-cycle-due opportunity as both deferred and represented by an awaiting-approval campaign.
- `EMPTY_INITIATIVES_ARRAY`: the executive summary claimed a ranked three-initiative plan, but the structured initiatives array was empty.
- Python retained the blocked state instead of materializing inconsistent initiatives.

This is expected fail-safe behavior: the model was allowed to investigate and propose, while the critic and validator prevented the inconsistent plan from becoming executable work.

### Verification completed

Automated checks:

- `.venv/bin/python -m unittest -v`
- Result: 12 tests passed.
- Covered campaign queue and owner decisions, database migration, campaign guardrails, merge-field restrictions, owner editing and approval, repeated snapshot reuse, ranked proactive portfolios, service-family normalization, planner persistence, privacy fail-closed behavior, valid-plan recall, and sanitized planning tools.
- `node --check static/app.js`
- Result: passed.

Chrome DevTools verification:

- Loaded the real localhost deployment in Chrome.
- Exercised **Run new Gemini review** through the rendered UI.
- Confirmed loading and disabled-button behavior during the investigation.
- Confirmed Plan #3 rendered its status, decision, tool ledger, observations, hypotheses, owner questions, and critic violations.
- Confirmed the following requests returned HTTP 200:
  - `GET /api/latest`
  - `GET /api/plans/latest?snapshot_id=6`
  - `POST /api/planning-runs`
  - `GET /api/plans/3`
- Confirmed no console messages after the final cache-bypassing reload.
- Captured a Chrome DevTools screenshot of the rendered planning trace.

### Runtime configuration used for the live demonstration

- Local URL: `http://127.0.0.1:8787`
- Planner flag: `PROACTIVE_PLANNER_ENABLED=1`
- Vertex AI project: configured through `GOOGLE_CLOUD_PROJECT`
- Model recorded by the plan: `gemini-3.5-flash`
- Prompt version: `planner-v1`
- Policy version: `2026-08-28.1`

No API key was written into the project. The server used local Google Cloud application-default credentials through the Google Gen AI SDK in Vertex AI mode.

### Known limitations and unresolved work

- Marketing consent is not available in the current CRM source. Analytical audience counts may be computed, but delivery must remain suppressed until consent is available and verified.
- Salon booking capacity is not configured. The planner cannot safely determine whether a campaign would create operational overload.
- Campaign outcome ingestion is not implemented, so prior campaign history reports outcomes as `not_ingested`.
- Owner questions are persisted and displayed, but the dashboard does not yet provide a form or API flow for answering them and resuming the blocked plan.
- Plan #3 remains intentionally blocked because its structured initiatives contradicted its narrative. A future prompt/schema improvement should require summary claims to be derived from the structured initiative array.
- The live multi-round Vertex AI investigation was slow; Plan #3 took roughly twelve minutes from the UI request to the final plan response. Streaming progress, fewer inspection calls, or an asynchronous job endpoint would improve the owner experience.
- The planning trace displays sanitized JSON in expandable sections. A future iteration could add compact comparison tables while preserving the raw evidence view.
