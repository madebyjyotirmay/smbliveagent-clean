# Salon Growth Agent — local prototype

This prototype watches complete ERP exports, computes customer cohorts locally, ranks growth opportunities, and proposes a bounded portfolio of up to three campaigns for owner review. The owner must separately approve creating a draft and granting final send permission. It does not send raw customer rows to Gemini or deliver customer messages automatically.

For a judge-friendly overview of the current snapshot—features, technologies, data sources, findings, and a system diagram—see [`SUBMISSION.md`](SUBMISSION.md).

Architecture references:

- [`docs/system-architecture.md`](docs/system-architecture.md) — components, data flow, APIs, storage, privacy, and deployment boundaries.
- [`docs/agent-architecture.md`](docs/agent-architecture.md) — why the system is agentic and proactive, including Gemini's bounded role.
- [`docs/gemini-proactive-agent-plan.md`](docs/gemini-proactive-agent-plan.md) — target design for a Gemini-led investigation and planning loop.
- [`docs/python-proactive-agent-architecture.md`](docs/python-proactive-agent-architecture.md) — implemented first-slice Python contracts, tools, prompts, and control flow.
- [`docs/reproducible-testing-instructions.md`](docs/reproducible-testing-instructions.md) — clean-clone setup, Week 1–4 demo reset, verification, and secure notifier configuration.

## Local spin-up

These steps reproduce the local prototype with the included sample data. Python 3.12+ is recommended. Vertex AI credentials are optional: without them, the application uses deterministic fallback campaign wording.

```bash
git clone <repository-url>
cd <repository-directory>
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m planning_files.server
```

1. Open http://127.0.0.1:8787.
2. Use the dashboard to load both included files: `sample/customers.csv` and `sample/appointments.csv`.
3. Review the generated cohorts, ranked opportunities, campaign drafts, approval queue, and delivery blockers.

In a second terminal, run the automated checks:

```bash
cd <repository-directory>
.venv/bin/python -m unittest
```

To run the same analysis from the watched inbox rather than uploading the samples in the dashboard, copy the two sample files to `data/inbox/` as `customers.csv` and `appointments.csv`, then run:

```bash
.venv/bin/python agent_runtime.py --trigger scheduled
```

See [Vertex AI Gemini setup](#vertex-ai-gemini-setup) only if you want live Gemini wording refinement, the opt-in planning loop, or Gemini-backed Telegram analytical answers. The app otherwise runs entirely locally with its rules-based fallback.

## Autonomous local runs

The UI is an audit and approval surface. The autonomous runner writes every run, cohort snapshot, and campaign draft into local SQLite at `data/salon_growth.sqlite3`.

Put complete ERP exports in:

```text
data/inbox/customers.csv
data/inbox/appointments.csv
```

Then run one full cycle without opening the UI:

```bash
python3 agent_runtime.py --trigger scheduled
```

Each new completed snapshot also persists an incremental weekly summary: newly observed appointments and revenue, distinct visiting customers, new profiles, cohort transitions into `At risk`, and reactivations out of `At risk`. The first import is explicitly marked as a historical baseline.

To schedule it locally, copy `ops/com.salon-growth-agent.plist.example`, replace `__APP_DIRECTORY__` with this directory’s absolute path, then load it with `launchctl`. It runs daily at 06:00 and each Monday at 09:00.

## Salon CRM sales workbook

The provided `Combined Sales Report with Service Frequency and LTV.xlsx` is supported as a Salon CRM source. The importer reads the `Combined Sales` ledger, keeps only `Closed` rows, interprets `Sale Date` as day-first dates, and produces the canonical CRM input files before running the agent.

Run it with an environment that has `pandas` and `openpyxl` available:

```bash
python3 import_salon_crm_workbook.py "/path/to/Combined Sales Report with Service Frequency and LTV.xlsx"
```

It maps `Guest` → customer name/identity, `Invoice No` + `Receipt No` + source row → transaction-line ID, `Sale Date` → appointment date, `ServiceName` → service, and `Sale Value` → revenue. The source workbook is never modified.

## Vertex AI Gemini setup

The product runs locally; Gemini is called through **Vertex AI**, using your local Google Cloud application-default credentials (ADC). No Gemini API key is used.

1. Create or select a Google Cloud project, enable billing, and enable Vertex AI:

```bash
gcloud init
gcloud config set project YOUR_PROJECT_ID
gcloud services enable aiplatform.googleapis.com
```

2. Authenticate local development and ensure your user has the `roles/aiplatform.user` role on the project:

```bash
gcloud auth application-default login
```

3. Start the prototype with your Vertex configuration:

```bash
export GOOGLE_CLOUD_PROJECT="YOUR_PROJECT_ID"
export GOOGLE_CLOUD_LOCATION="global"
export VERTEX_GEMINI_MODEL="gemini-3.5-flash" # optional; this is the default
export GEMINI_THINKING_LEVEL="medium" # optional: minimal, low, medium, or high
.venv/bin/python -m planning_files.server
```

The autonomous cycle asks Gemini 3.5 Flash to refine each selected campaign after deterministic opportunity ranking. You can also select **Refine with Gemini** on an individual draft. The server uses the Google Gen AI SDK in Vertex AI mode with application-default credentials. It sends aggregate opportunity facts and the rules-based draft—never uploaded customer rows, names, phone numbers, or emails.

Gemini may refine only the message text. The server rejects a response that changes the selected cohort, objective, fixed offer, or channel; exceeds 280 characters; omits the required WhatsApp reply path; misuses `{{first_name}}`; or introduces unsupported claims, discounts, prices, booking links, or merge fields. A rejected response leaves the deterministic draft unchanged.

This follows Google's [Vertex AI Gemini quickstart](https://cloud.google.com/vertex-ai/generative-ai/docs/start/quickstart), which documents ADC, the Vertex AI User role, and the same `generateContent` resource.

## Expected columns

Column names are matched flexibly.

- Customers: `customer_id`, `name`, `phone`, or `email`
- Appointments: a customer identifier plus `appointment_date`, `service`, and `amount`

Common variants such as `customer id`, `client_id`, `visit_date`, `service_name`, and `bill_amount` are accepted.

## Prototype rules

- Cohorts use visit frequency, revenue, service preference, and days since the last visit.
- The ranked portfolio uses approved offer shapes and intentionally diversifies campaign objectives where the data supports it.
- AI output is a draft only. It is never sent to customers automatically.
- The local demo treats policy-eligible recipients as campaign-ready so the complete owner-review flow can be evaluated. No customer delivery connector exists in this prototype; production delivery requires explicit consent and channel-preference ingestion.
- Replaying identical customer and appointment exports under the same policy version returns the existing completed run instead of duplicating cohort snapshots or campaign drafts. Bumping `POLICY_VERSION` deliberately re-evaluates unchanged source data after a policy change.
- Active campaigns have a deterministic audience fingerprint, preventing a second pending draft for the same cohort, service, offer, channel, and recipients.

## Telegram owner assistant

The local Telegram process uses outbound HTTPS long polling, so it does not open a laptop port. It accepts private messages only from `TELEGRAM_OWNER_CHAT_ID`, stores processed Telegram update IDs for idempotency, answers analytical questions with sanitized aggregate evidence, and keeps campaign state changes behind confirmation buttons.

```bash
export TELEGRAM_BOT_TOKEN="YOUR_BOT_TOKEN"
export TELEGRAM_OWNER_CHAT_ID="YOUR_TELEGRAM_CHAT_ID"
export GOOGLE_CLOUD_PROJECT="YOUR_PROJECT_ID"
export GOOGLE_CLOUD_LOCATION="global"
.venv/bin/python planning_files/telegram_agent.py
```

Before using polling, ensure the bot has no webhook configured:

```bash
curl -s -X POST "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/deleteWebhook"
```

Owner commands are `/weekly`, `/review`, `/pending`, and `/help`. Other private text is sent to Gemini with an allow-listed set of privacy-safe read tools. Gemini decides whether to inspect the weekly snapshot, campaign facts, the latest growth plan, campaign-to-initiative context, recorded opportunity evidence, or critic and validation results. Follow-up evidence is read from the original persisted planning trace rather than regenerated. The assistant refuses questions containing likely phone numbers or email addresses and never receives raw customer records. If Gemini is unavailable, analytical questions return an availability notice instead of a local business answer.

Cloud Run can send the weekly proactive notification while this local process receives responses. Deployment and security instructions are in [`planning_files/docs/telegram-cloud-run.md`](planning_files/docs/telegram-cloud-run.md).

## Two-stage approval queue API

Analytical runs create `suggested` campaign proposals. `create` records owner authorization to materialize the exact draft and moves it to `awaiting_approval`. `approve` is a separate final send authorization. Decisions are durable and a campaign cannot be changed after approval or rejection.

## Opt-in Gemini proactive planner

The first model-led planning slice is implemented behind `PROACTIVE_PLANNER_ENABLED=1`. It operates on the latest completed analytical run, exposes privacy-checked local tools to Gemini, runs a separate Gemini critic, applies deterministic validation, permits one repair turn, and materializes only valid initiatives into the existing owner-review queue. `run_opportunity_analysis` invokes the deterministic local opportunity engine, while `seasonal_policy_generator` evaluates the owner-configured calendar and registers active seasonal opportunities. The remaining tools return aggregates or a bounded sample of pseudonymous, banded customer-behavior features for an existing opportunity.

The dashboard's **Gemini planning trace** makes this work visible. **Run new Gemini review** starts a fresh investigation and then shows the trigger, sanitized tool requests and results, evidence-backed observations, testable hypotheses, critic and policy findings, owner questions, and any validated initiatives. This is an auditable action trace, not private model chain-of-thought.

Customer names, keys, phone numbers, emails, appointment rows, and recipient lists are never included in model tool results. Small opportunity groups are suppressed using `PLANNING_MINIMUM_GROUP_SIZE` (default `10`). For the hackathon demo, marketing consent is assumed for every demo customer and capacity and service economics are excluded from planning validation. Gemini reviews are campaign-proposal-only and return one to three owner-reviewable initiatives; external delivery remains disabled.

The customer-behavior tool issues temporary `profile_ref` values scoped to one in-memory planning run. They cannot be resolved by Gemini or used for targeting, persistence of customer identity, or delivery. Exact monetary and timing values are converted to behavioral bands before leaving Python.

```bash
export PROACTIVE_PLANNER_ENABLED=1
export GOOGLE_CLOUD_PROJECT="your-project-id"
export GOOGLE_CLOUD_LOCATION="global"
```

The planner is invoked separately from CRM analysis so it can be tested and rolled out safely:

```text
POST /api/planning-runs
GET  /api/plans?limit=20
```

Example request:

```json
{
  "trigger_type": "monday_review",
  "snapshot_id": 42,
  "force_review": false
}
```

```text
GET  /api/campaigns
GET  /api/campaigns?status=suggested|awaiting_approval|approved|rejected|all
GET  /api/inbox
POST /api/campaigns/{campaign_id}/decision
POST /api/run-proactive
```

Decision request bodies:

```json
{"action": "create"}
{"action": "approve"}
{"action": "reject", "note": "Not this week"}
{"action": "edit", "message": "Hi {{first_name}}, ..."}
```
