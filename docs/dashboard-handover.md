# Growth Command Center — Handover

## What is implemented

The local dashboard has been reshaped into a SaaS-style **Growth Command Center** for the salon owner. It keeps the current Python/SQLite architecture and existing campaign decision API intact.

### Owner experience

- Persistent desktop navigation for Command Center, Campaigns, Audiences, Seasonal Calendar, Agent Activity, and Customer Evidence.
- A top command header with a manual **Run agent now** control and quick campaign review link.
- A Navratri planning banner as the first item inside the dashboard. It is currently a deliberate demo-ready seasonal signal: `21 days` to the planning window, with relevant salon services listed.
- A metric strip for customers watched, customers at risk, observed revenue, and owner decisions waiting.
- Campaign cards with existing create/edit/refine/approve/reject controls preserved.
- Campaign drill-down: **Why this audience is eligible** explains the cohort, service cadence/relevance, and campaign-policy basis without exposing recipient identity.
- The data-upload workflow is retained under the collapsible **Data source** drawer.

## Growth Pulse / campaign analysis bulletin

The former Growth Pulse was an unfiltered view of `agent_events`. This caused chat audit events such as `owner_question_answered` to appear alongside the campaign analysis.

It is now an ordered campaign-analysis bulletin. The backend exposes only these event types:

1. `baseline_observed`, `cohort_movement`, or `cohort_stable`
2. `portfolio_ranked`
3. one `campaign_prepared` event per campaign
4. `run_completed`

The UI displays these as numbered steps with a human-readable stage label. Owner chat, Telegram audit, and owner decision events are intentionally excluded.

## Changed files

| File | Responsibility |
|---|---|
| `static/index.html` | Command-center shell, side navigation, seasonal banner, data drawer, bulletin copy. |
| `static/styles.css` | Responsive SaaS dashboard layout, design tokens, seasonal banner, numbered analysis bulletin. |
| `static/app.js` | Command-center metrics, campaign eligibility explanation, bulletin stage labels. |
| `agent_runtime.py` | Analysis-bulletin event allowlist and deterministic event ordering. |
| `planning_files/test_agent_workflow.py` | Test proving assistant/chat interactions do not enter the analysis bulletin. |

## Local run and verification

From the project directory:

```bash
python3 -m planning_files.server
```

Open `http://127.0.0.1:8787/`.

Recommended checks:

```bash
node --check static/app.js
python3 -m unittest \
  test_agent_workflow.AgentWorkflowTests.test_growth_pulse_contains_campaign_analysis_not_chat_interactions \
  test_agent_workflow.AgentWorkflowTests.test_run_builds_ranked_portfolio_and_proactive_inbox
```

Browser verification should use the Chrome DevTools Protocol MCP. Confirm:

- the Navratri banner is the first child in `#dashboard`;
- Growth Pulse contains only the analytical stages listed above;
- campaign edit/approval controls still make their existing API requests;
- there are no browser-console errors.

## Current limitations / recommended next work

- The Navratri banner is static UI content. Replace it with a local seasonal-calendar policy source and computed festival dates/lead windows.
- The current campaign system creates service-cycle, win-back, and second-visit campaigns. Add a first-class seasonal campaign type, audience rules, and offer policy before claiming live Navratri campaign generation.
- Campaign detail currently explains the available cohort/service evidence. Add the planned eligibility-engine reason-code breakdown when that engine is introduced.
- Telegram chat edits and the full free-flowing campaign-assistant tool loop remain separate backend work; the dashboard should consume their stored campaign revisions and activity events once available.
- The existing code still records delivery-readiness policy state from the CRM source. Keep external sends disabled unless the relevant delivery data and policy are intentionally added.

## Design intent

The interface is deliberately calm and operational rather than a generic analytics grid. The signature element is the **campaign analysis bulletin**: it explains the observable work the agent performed—evidence and decisions—without presenting private model reasoning.
