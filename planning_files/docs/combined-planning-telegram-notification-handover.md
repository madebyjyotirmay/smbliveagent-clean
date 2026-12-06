# Combined Gemini Planning + Telegram Notification Handover

## Goal

When `POST /api/planning-runs` completes a new Gemini plan and commits campaign proposals, send one proactive Telegram message containing both:

1. the latest already-committed weekly CRM facts; and
2. the newly completed Gemini campaign review.

The wording must not imply that running Gemini imported a new CRM week.

## Implemented flow

```text
Dashboard: Review with Gemini
  -> POST /api/planning-runs
  -> run_proactive_planning commits plan + campaigns
  -> notify_planning_update selects those campaign IDs
  -> notify_planning_review builds one combined message
  -> authenticated Cloud Run /notify request
  -> Telegram owner chat
```

Notification is attempted only when the planning result has status `awaiting_owner` and contains campaign IDs. Recalled, failed, blocked, monitoring, and empty planning results do not announce new proposals.

Delivery is best-effort. A Cloud Run, identity-token, or Telegram failure is written into `result["notification"]` and does not roll back the committed plan or campaigns.

## Files changed

- `planning_files/server.py`
  - Calls `notify_planning_update(result)` after `run_proactive_planning(...)` returns.
- `agent_runtime.py`
  - Adds `notify_planning_update`.
  - Resolves the latest weekly snapshot and only the campaigns created by the returned planning result.
- `planning_files/cloud_notifier.py`
  - Adds `_planning_message` for the combined message.
  - Adds `notify_planning_review` with event ID `planning-run-<plan_id>`.
  - Extracts `_send_notification` so weekly and planning notifications use the same IAM token, HMAC signature, Cloud Run endpoint, and review button.
- `planning_files/test_telegram_assistant.py`
  - Covers both information sections and the plan-specific event ID.
- `planning_files/test_agent_workflow.py`
  - Covers planning endpoint-to-notifier wiring.

## Message contract

The first section is labelled `Latest customer data` and includes the analytical snapshot ID, customers visited, appointments, new customers, at-risk movement, reactivation, and incremental revenue.

The second section is labelled `New Gemini campaign review` and includes the plan ID, proposal count, plan summary, campaign number, objective, expected value when available, and principal risk when available.

The existing `Review in bot` inline button is retained. Event IDs are deliberately separate:

- weekly CRM notification: `weekly-run-<snapshot run_id>`
- Gemini planning notification: `planning-run-<plan_id>`

This lets the Cloud Run gateway deduplicate each event without confusing a planning review with a CRM import.

## Required environment

The dashboard process must have the same database and notification settings:

```bash
cd <repository-directory>

export DEMO_RUNTIME="$(pwd)/demo-data/week-on-week-growth-story/runtime"
export SALON_GROWTH_DATA_DIR="$DEMO_RUNTIME"
export PROACTIVE_PLANNER_ENABLED=1
export GOOGLE_CLOUD_PROJECT="<google-cloud-project-id>"
export GOOGLE_CLOUD_LOCATION="global"

export CLOUD_RUN_NOTIFY_URL="<private Cloud Run service URL>"
export CLOUD_RUN_CALLER_SERVICE_ACCOUNT="<caller-service-account>"
read -rs "CLOUD_RUN_NOTIFY_SECRET?Paste notifier shared secret: "
echo
export CLOUD_RUN_NOTIFY_SECRET

.venv/bin/python -m planning_files.server
```

Do not paste or commit the shared secret. The Cloud Run caller must be able to impersonate the configured service account. See `planning_files/docs/cloud-run-iam-handover-instructions.md` for IAM setup.

## Verification for the next session

Verification completed in this session:

- Focused notification and endpoint tests: 3 passed.
- Full regression suite: 41 passed.
- Python compilation for the changed runtime, notifier, server, and tests passed.
- `git diff --check` passed.
- The full suite continued to emit existing SQLite `ResourceWarning` messages; no test failed.

The next session can rerun the focused automated tests with:

```bash
.venv/bin/python -m unittest -v \
  test_telegram_assistant.TelegramAssistantTests.test_planning_notification_combines_customer_and_gemini_facts \
  test_telegram_assistant.TelegramAssistantTests.test_planning_notification_uses_plan_specific_event_id \
  test_agent_workflow.AgentWorkflowTests.test_planning_endpoint_notifies_after_campaigns_are_committed
```

Then rerun the full suite with:

```bash
.venv/bin/python -m unittest -v
```

For a live end-to-end check:

1. Start the server with the environment above.
2. Open `http://127.0.0.1:8787/`.
3. Click **Review with Gemini** once.
4. Confirm the planning API returns `awaiting_owner` with campaign IDs.
5. Confirm one Telegram message arrives with both labelled sections and the **Review in bot** button.
6. Confirm the dashboard still shows the committed plan if notification delivery fails.

## Remaining checks

- Live Cloud Run and Telegram delivery has not yet been exercised for this change.
- Confirm the combined message remains within Telegram's message length for real Gemini summaries.
- Confirm campaigns appear in intended plan rank order; `list_campaigns("all")` currently returns newest database IDs first.
- Restart any server process started before this change; Python will not hot-reload these modules.
