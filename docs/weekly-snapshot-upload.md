# Upload weekly snapshots to the existing database

Use this flow for regular data updates against the normal application database. It uses the same `POST /api/run-agent` endpoint as the dashboard's **Run uploaded snapshot** button.

The database is not replaced: a completed snapshot is added to the existing SQLite history. The server then sends the same Cloud Run Telegram notification used by **Run proactive check**.

## 1. Start the dashboard against the normal database

Do not set `SALON_GROWTH_DATA_DIR`; without it, the application uses its existing `data/` database.

```bash
cd <repository-directory>

export CLOUD_RUN_NOTIFY_URL="<private-cloud-run-service-url>"
export CLOUD_RUN_CALLER_SERVICE_ACCOUNT="<caller-service-account>"
read -rs "CLOUD_RUN_NOTIFY_SECRET?Paste notifier shared secret: "
echo
export CLOUD_RUN_NOTIFY_SECRET

python3 -m planning_files.server
```

Keep this terminal open. The Cloud Run variables must be present here, because this process performs the notification after accepting a snapshot.

## 2. Upload a complete weekly snapshot

In a second terminal, run:

```bash
cd <repository-directory>

python3 tools/upload_weekly_snapshot.py \
  --customers "demo-data/week-on-week-growth-story/week-04-demo-day/customers.csv" \
  --appointments "demo-data/week-on-week-growth-story/week-04-demo-day/appointments.csv"
```

The script sends the CSV contents to `http://127.0.0.1:8787/api/run-agent`, exactly like the dashboard button. It prints the run ID, campaign count, and notification status.

To target a dashboard server on a different host or port, pass its endpoint explicitly:

```bash
python3 tools/upload_weekly_snapshot.py \
  --api-url "http://127.0.0.1:8787/api/run-agent" \
  --customers "/absolute/path/to/customers-week-04.csv" \
  --appointments "/absolute/path/to/appointments-week-04.csv"
```

## What happens after upload

```text
CSV files → POST /api/run-agent → existing SQLite database
         → campaign analysis → Cloud Run /notify → owner Telegram alert
```

An identical upload is idempotent: the existing completed run is reused rather than creating duplicate campaigns. A new weekly export produces a new snapshot in the same database history.

## Troubleshooting

- `cannot reach dashboard API`: start `python3 -m planning_files.server` in Step 1 and leave it running.
- `notification.delivered` is `false`: the snapshot was still saved, but check the three `CLOUD_RUN_NOTIFY_*` variables in the server terminal and use the Cloud Run notification test in the setup guide.
- `HTTP 400`: the CSV columns or data are invalid; the response includes the validation reason.
