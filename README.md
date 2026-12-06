# SMB Live Agent

## Demo

https://github.com/user-attachments/assets/8418ce3d-709a-46c9-bbcf-19eab146c6a2

[Open the demo video](https://github.com/madebyjyotirmay/smbliveagent-clean/issues/1#issue-6833512750)

A voice-based personal growth assistant for busy small and medium salon owners, using Google Cloud Gemini Live API for conversation and the Growth Command Center for visible business changes.

**Status: Live gateway, voice controls, transactional actions and dashboard events are implemented.** The real Google Cloud synthetic audio/tool smoke and 92 Python tests pass. Human accent/noise, microphone and complete voice-action evaluation remain open. See [implementation status and evidence](docs/live-api/implementation-status.md).

## Run locally

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
# Reuses existing ADC and the selected gcloud project. Enables voice locally:
.venv/bin/python -m tools.run_live_local
```

Open [the dashboard](http://127.0.0.1:8787/). Start voice with the floating microphone button in the lower-right corner. Its compact split panel contains mute, end-session, transcript and exact-action controls, reserving dashboard space beside it (or above it on small screens). Say “Show me the campaigns” to navigate to the saved campaign queue. Say “Why these campaigns?” or “Explain these ideas” to open the reasons behind the campaign choices. Ask follow-up questions about the customer needs and checks behind each idea. “Run a strategy review” starts a new review on the loaded snapshot and waits for its saved result without importing the inbox. Allow microphone access when starting voice. The assistant greets you and waits; it does not volunteer recommendations. Say “Make campaign 1’s draft shorter and warmer” to have the live agent propose revised copy. It reads back the change and saves only after explicit confirmation. Suggested campaigns can be edited before draft creation, with their status preserved. Ask “How is my salon doing?” to hear a business summary while the metrics strip comes into view. Completing Analyse change brings the campaign section into view. Upload synthetic CRM exports from `demo-data/week-on-week-growth-story/`, ask it to “Analyse change”, ask about opportunities, select a campaign and request a draft or premium revision. Review the exact action before confirming. Approval does not send customer messages.

The local voice launcher enables Gemini strategy reviews on request. Use **Run Gemini Review** or ask the agent to start a strategy review. Set `PROACTIVE_PLANNER_ENABLED=0` before launching to disable this capability. Enabling it does not run analysis or generate unsolicited voice suggestions.

For dashboard-only startup, use `.venv/bin/python -m planning_files.server`; Live is off by default. Configure `GOOGLE_CLOUD_PROJECT`, `LIVE_ENABLED`, `LIVE_GEMINI_MODEL` and `LIVE_GOOGLE_CLOUD_LOCATION` in the shell for manual startup. ADC must already have model access. Credentials never enter JavaScript or Git. The separate database is `data-live/`; override with `SMB_LIVE_DATA_DIR`.

The current synthetic demo evaluates 6 December 2026 and targets New Year on 1 January 2027 (26 days ahead). For the staged four-week presentation, follow the [Live demo runbook](docs/hackathon-demo-runbook.md). It uses a separate prepared runtime; the default database is only a quick-start sandbox.

The **Reset demo** button archives the current demo and restores Weeks 1–3 with Week 4 staged again. End voice and wait for running work before resetting. Planning trace and campaign analysis bulletin start collapsed; ask “explain your steps” to open them through Live.

## Architecture and verification

- [Implementation report, limits and test commands](docs/live-api/implementation-status.md)
- [Architecture and ordered implementation plan](docs/live-api/implementation-plan.md)
- [Protocol and actions](docs/live-api/protocol-and-actions.md)
- [ADC credential notes](docs/live-api/cloud-credentials.md)
- [Submission artifacts](submissions/README.md)

The server is a single-owner localhost prototype. Keep it on loopback. Telegram/notifier entry points are disabled. Customer delivery and cloud deployment are outside scope. Disable Live and restart to retain dashboard operation without a database rollback.

## Planning files

The [Planning files](planning_files/) folder groups the shared analysis server, Python tests, and inherited Cloud Run/Telegram code and documents. The current Live app remains in `live_agent/`.

Run Python checks with `python -m unittest discover -s planning_files -v`. Container builds use `docker build -f planning_files/Dockerfile .`.

## Lineage

Fresh repository containing the current SMB Live Agent files, derived from [smbliveagent](https://github.com/madebyjyotirmay/smbliveagent). Earlier Git history is intentionally excluded to keep previously removed personal and cloud identifiers out of this repository. See [provenance](docs/live-api/repository-provenance.md).
