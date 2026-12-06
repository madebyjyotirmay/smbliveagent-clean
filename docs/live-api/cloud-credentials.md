# Google Cloud credentials: history and setup

> Implementation update: see [current runtime status, verification evidence and remaining evaluation](implementation-status.md). Planning-only statements below describe the original planning delivery.
Reviewed 6 December 2026. Credential values, account names and project IDs are deliberately absent.

## Earlier project usage

Repository history and code confirm the prior application used the Google Gen AI SDK in Vertex AI mode with Application Default Credentials (ADC), rather than a Gemini API key:

- The source README documents `gcloud auth application-default login`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION` and the Vertex AI User role.
- `planning_files/campaign_assistant.py`, `planning_files/server.py:gemini_draft` and `growth_agent/planner.py` explicitly create cloud clients with `vertexai=True`.
- `growth_agent/config.py` defaults the separate text planner location to `global`.
- Source commit `48eac08` introduced proactive Gemini planning. Commit `c30630d` added a separate Cloud Run notification service. Its service-account impersonation and notification secrets are not required for this Live API plan.
- The maintained historical instructions prohibit committing credentials, project IDs and personal account details. Continue that boundary here.

These are repository-history findings. The app's available recent-chat listing did not expose an older relevant credential-setup chat. No credentials were recovered from chat transcripts or copied into this repository.

## Current machine observations

The normal local ADC file exists. Metadata identifies an `authorized_user` credential, a configured quota project and no service-account impersonation URL. `GOOGLE_APPLICATION_CREDENTIALS` is unset in the inspected process. A gcloud project is configured, but `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION` and `VERTEX_GEMINI_MODEL` are unset in that process. CLI configuration does not automatically satisfy code that requires an explicit project environment variable.

The source virtual environment has `google-genai` 2.20.0 and supports both `enterprise` and `vertexai` client parameters. No token was printed. No credential file, account/project value, local database, environment file or bot secret was copied. ADC presence does not establish token freshness, billing, IAM permission, region access or Live model availability. Those remain implementation smoke-test gates.

## Planned local setup

Reuse the existing ADC when valid. Do not force another login or create a service-account key. Set the application project from the selected gcloud configuration in the developer's local shell. If authentication has expired, perform the normal interactive ADC login. If the quota project differs, select the intended quota project and verify service-usage permission.

Example future commands, with placeholders only:

```bash
export GOOGLE_CLOUD_PROJECT="YOUR_PROJECT_ID"
export LIVE_GOOGLE_CLOUD_LOCATION="asia-south1"
export LIVE_GEMINI_MODEL="gemini-3.8-live"
export SALON_GROWTH_DATA_DIR="/absolute/path/to/local-demo-data"
# Only if ADC needs renewal:
gcloud auth application-default login
# Only if the selected API is not already enabled:
gcloud services enable aiplatform.googleapis.com --project="$GOOGLE_CLOUD_PROJECT"
```

The `LIVE_*` variables above are proposed configuration names. No current runtime reads them. Keep the existing planner's location/model independent of the Live adapter.

Create the Live client in the backend with explicit cloud mode, project and regional location. Current documentation uses `enterprise=True`; the inherited `vertexai=True` compatibility path remains in source. Confirm the API version and installed SDK with a connection spike before pinning. Never send ADC JSON, refresh/access tokens or API keys to JavaScript or include them in browser URLs. [Official SDK](https://googleapis.github.io/python-genai/).

The selected identity needs the relevant Vertex AI model permissions, normally starting from `roles/aiplatform.user`, and the chosen quota project must allow service usage. Check billing, enabled API and model quota before the billable smoke test. Do not grant Owner/Editor merely to resolve an access error. For later hosting, use a dedicated attached service account; the notification relay identity is not the voice identity.

ADC searches explicit credential configuration, local ADC and then an attached runtime identity. CLI credentials and ADC are distinct. [Google ADC documentation](https://docs.cloud.google.com/docs/authentication/application-default-credentials).

## Scope of this task

No Google Cloud IAM, API-enable, billing, deployment or model request was executed. The task researched and documented credential reuse. No Telegram configuration is needed or planned. Before starting inherited runtime paths, implement ticket 0 to remove notifier calls and use a clean fork-specific environment.
