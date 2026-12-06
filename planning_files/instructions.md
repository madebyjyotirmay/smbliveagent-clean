# SMB Live Agent working instructions

Use [docs/live-api/README.md](../docs/live-api/README.md) and the implementation plan as the current handover. This is a plan-only repository delivery. Do not treat planned endpoints, flags or files as implemented.

The owner talks through Google Cloud Gemini Live API and uses the dashboard to see changes. Telegram messaging, bot/notifier execution and cross-channel context are outside scope. Earlier Telegram instructions are historical and do not override this boundary.

Before running inherited code, implement ticket 0 to remove notifier calls from active dashboard/scheduler paths. Reuse backend ADC. Keep local database, inboxes, environments, cloud credentials, personal/project identifiers and raw audio out of Git. Use a separate data directory for this fork.

Preserve deterministic business policy, explicit owner confirmation, transactional writes and authoritative dashboard results. Follow AGENTS.md for browser verification when UI implementation begins.
