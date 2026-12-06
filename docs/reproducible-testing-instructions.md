# Historical upstream testing instructions

> Superseded in smbliveagent by the [Live demo runbook](hackathon-demo-runbook.md). Do not execute the Telegram, Cloud Run deployment or old data-directory instructions below. They are retained as source-project history.

This guide recreates the complete local demo from a clean GitHub clone. The repository contains only the cumulative Week 1–4 CSV fixtures. SQLite databases, runtime inboxes, backups, credentials, logs, and fixture-generation scripts are intentionally excluded from Git.

## 1. Clone and install

Python 3.12 or newer, Google Cloud CLI, and a Telegram bot are required for the full Gemini and notification path. The deterministic analysis and automated tests can run without cloud credentials.

```bash
git clone <repository-url>
cd <repository-directory>
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

The committed demo inputs are:

```text
demo-data/week-on-week-growth-story/
├── week-01-normal/{customers.csv,appointments.csv}
├── week-02-risk/{customers.csv,appointments.csv}
├── week-03-pre-demo/{customers.csv,appointments.csv}
└── week-04-demo-day/{customers.csv,appointments.csv}
```

Weeks 1–3 create historical snapshots. Week 4 is copied into the runtime inbox and remains unprocessed until the demo's proactive check.

## 2. Run the automated checks

```bash
.venv/bin/python -m unittest -v
node --check static/app.js
git diff --check
```

## 3. Prepare or reset the isolated demo database

For a fresh clone:

```bash
.venv/bin/python tools/prepare_hackathon_demo.py
```

To reset an existing demo, stop the dashboard and Telegram processes, remove only the generated runtime, then prepare it again:

```bash
rm -rf demo-data/week-on-week-growth-story/runtime
.venv/bin/python tools/prepare_hackathon_demo.py
```

The preparation command creates an ignored runtime database containing three historical runs, no campaigns, and no Gemini plans. It also stages the Week 4 CSVs under `runtime/inbox/` and writes the demo's Navratri calendar into the runtime.

Set one shared data location for every local process:

```bash
export DEMO_RUNTIME="$(pwd)/demo-data/week-on-week-growth-story/runtime"
export SALON_GROWTH_DATA_DIR="$DEMO_RUNTIME"
```

## 4. Configure Gemini through Vertex AI

Use application-default credentials; do not add API keys or credential files to the repository.

```bash
gcloud auth application-default login
export GOOGLE_CLOUD_PROJECT="<google-cloud-project-id>"
export GOOGLE_CLOUD_LOCATION="global"
export PROACTIVE_PLANNER_ENABLED=1
```

The authenticated account needs Vertex AI access, billing, and the Vertex AI API enabled in the selected project.

## 5. Set up the Telegram service notifier

The notifier is a private Cloud Run service. It receives only a preformatted aggregate message, verifies both Cloud Run IAM identity and an HMAC signature, and relays the message to the configured Telegram owner. It has no access to the local database.

Choose generic deployment values:

```bash
export PROJECT_ID="<google-cloud-project-id>"
export REGION="<cloud-run-region>"
export NOTIFIER_SERVICE="<notifier-service-name>"
export RUNTIME_SA="<notifier-runtime-service-account>@${PROJECT_ID}.iam.gserviceaccount.com"
export CALLER_SA="<notifier-caller-service-account>@${PROJECT_ID}.iam.gserviceaccount.com"
export CALLER_USER="<local-caller-google-account>"
export TELEGRAM_OWNER_CHAT_ID="<telegram-owner-chat-id>"
```

Enable the services and create the two least-privileged service accounts:

```bash
gcloud config set project "$PROJECT_ID"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com
gcloud iam service-accounts create "${RUNTIME_SA%%@*}" --display-name="Telegram notifier runtime"
gcloud iam service-accounts create "${CALLER_SA%%@*}" --display-name="Local notifier caller"
```

In Secret Manager, create:

- `telegram-bot-token`, containing the token from BotFather;
- `notifier-shared-secret`, containing a random value of at least 32 bytes.

Grant the runtime account Secret Accessor on only those two secrets:

```bash
for SECRET_NAME in telegram-bot-token notifier-shared-secret; do
  gcloud secrets add-iam-policy-binding "$SECRET_NAME" \
    --member "serviceAccount:$RUNTIME_SA" \
    --role roles/secretmanager.secretAccessor
done
```

Grant the caller account Cloud Run Invoker on only the notifier service. Grant `CALLER_USER` Service Account Token Creator on only `CALLER_SA`. Do not create or download service-account JSON keys.

Deploy from the repository root:

```bash
gcloud run deploy "$NOTIFIER_SERVICE" \
  --source . \
  --region "$REGION" \
  --service-account "$RUNTIME_SA" \
  --no-allow-unauthenticated \
  --set-env-vars "TELEGRAM_OWNER_CHAT_ID=$TELEGRAM_OWNER_CHAT_ID" \
  --set-secrets "TELEGRAM_BOT_TOKEN=telegram-bot-token:latest,NOTIFIER_SHARED_SECRET=notifier-shared-secret:latest"

gcloud run services add-iam-policy-binding "$NOTIFIER_SERVICE" \
  --region "$REGION" \
  --member "serviceAccount:$CALLER_SA" \
  --role roles/run.invoker

gcloud iam service-accounts add-iam-policy-binding "$CALLER_SA" \
  --member "user:$CALLER_USER" \
  --role roles/iam.serviceAccountTokenCreator
```

Authenticate the local caller, read the private service URL, and configure the dashboard process:

```bash
gcloud auth login "$CALLER_USER"
export CLOUD_RUN_NOTIFY_URL="$(gcloud run services describe "$NOTIFIER_SERVICE" --region "$REGION" --format='value(status.url)')"
export CLOUD_RUN_CALLER_SERVICE_ACCOUNT="$CALLER_SA"
read -rs "CLOUD_RUN_NOTIFY_SECRET?Paste notifier shared secret: "
echo
export CLOUD_RUN_NOTIFY_SECRET
```

The local HMAC value must match the `notifier-shared-secret` secret version. Never print or commit it.

## 6. Start the dashboard and Telegram assistant

Start the dashboard in the configured terminal:

```bash
.venv/bin/python -m planning_files.server
```

Open <http://127.0.0.1:8787>. Before Week 4 is processed, the dashboard should show the historical database with an empty approval queue.

In a second terminal, return to the repository directory and set the same runtime and Vertex values. Enter the Telegram token without echoing it:

```bash
cd <repository-directory>
export DEMO_RUNTIME="$(pwd)/demo-data/week-on-week-growth-story/runtime"
export SALON_GROWTH_DATA_DIR="$DEMO_RUNTIME"
export GOOGLE_CLOUD_PROJECT="<google-cloud-project-id>"
export GOOGLE_CLOUD_LOCATION="global"
export TELEGRAM_OWNER_CHAT_ID="<telegram-owner-chat-id>"
read -rs "TELEGRAM_BOT_TOKEN?Paste BotFather token: "
echo
export TELEGRAM_BOT_TOKEN
.venv/bin/python planning_files/telegram_agent.py
```

Both processes must use the identical `SALON_GROWTH_DATA_DIR`; otherwise Telegram and the dashboard will show different campaign queues.

## 7. Reproduce the demo flow

1. Confirm the dashboard has three historical runs and no campaigns.
2. Select **Run proactive check** to import the staged Week 4 data and send the weekly Telegram update.
3. Select **Run new Gemini review** to let Gemini investigate the latest snapshot, propose campaigns, persist them to the approval queue, and send the combined customer-data and planning notification.
4. Confirm the same campaigns appear in the dashboard approval queue and Telegram `/review` response.
5. Ask Telegram a follow-up using a campaign number; Gemini chooses which persisted evidence tools to inspect.

Customer delivery is not implemented. Owner actions create and approve review records only.

## Troubleshooting

- **Telegram shows a different queue:** restart both local processes with the same `SALON_GROWTH_DATA_DIR`.
- **No proactive Telegram message:** confirm all three `CLOUD_RUN_NOTIFY_*` variables exist in the dashboard process and that the caller can impersonate `CALLER_SA`.
- **Cloud Run returns 403:** verify the caller service account has `roles/run.invoker` on the service and the local account has token-creator permission on that caller account.
- **The reset command refuses to prepare:** confirm the generated `runtime/` directory was removed; never remove the committed Week 1–4 fixture directories.
- **Gemini review is disabled:** set `PROACTIVE_PLANNER_ENABLED=1`, configure Vertex AI ADC, and restart the dashboard.
