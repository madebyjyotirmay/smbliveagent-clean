# Planning files

This folder groups the shared analysis server, Python tests, and inherited Cloud Run/Telegram implementation and documentation.

- `server.py`: deterministic analysis and campaign helpers used by the Live application; also provides the dashboard-only entry point.
- `test_*.py`: Python tests for the current app and inherited components.
- `assistant_tools.py`, `campaign_assistant.py`, `telegram_agent.py`, `cloud_notifier.py`, `cloud_run_notifier.py`: inherited owner-assistant and notification components. Telegram/notifier entry points remain disabled.
- `docs/`, `instructions.md`, `changelog.md`: related setup, handover and historical notes.
- `Dockerfile`: container definition; hosted deployment remains outside the current product scope.

Run commands from the repository root:

```bash
# Current Live app (after preparing the demo runtime):
.venv/bin/python -m tools.run_live_local --demo

# Dashboard-only mode:
.venv/bin/python -m planning_files.server

# Python checks:
.venv/bin/python -m unittest discover -s planning_files -v

# Container build:
docker build -f planning_files/Dockerfile .
```

The current [Live architecture and implementation plan](../docs/live-api/README.md) remain under `docs/live-api/`.
