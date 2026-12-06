# SMB Live Agent demo runbook

This is the current Live-only demo procedure. It supersedes the inherited Telegram/Cloud Run instructions. Do not start the Telegram assistant or notifier.

## Data story

The committed files are synthetic, cumulative CRM exports, not separate batches. Import Weeks 1–3 as history; stage Week 4 for the presentation. Do not regenerate fixtures or import Week 4 as the first snapshot if you want week-over-week evidence.

| Snapshot | Customer rows | Appointment rows | Purpose |
| --- | ---: | ---: | --- |
| `week-01-normal` | 75 | 397 | Establish baseline |
| `week-02-risk` | 75 | 403 | 15 customers move into at-risk status |
| `week-03-pre-demo` | 75 | 409 | Starting dashboard: history ready, approval queue empty |
| `week-04-demo-day` | 87 | 433 | Live reveal: 24 newly observed appointments, 12 new customers, 6 reactivations |

The synthetic CRM fixtures now run through 5 December 2026. Analysis uses the export’s latest appointment date plus one day, so Week 4 is evaluated as of **6 December 2026**. The configured event is **New Year, 1 January 2027**, leaving **26 days** in the active planning window. All appointment dates across all four cumulative snapshots were shifted forward together by 87 days, preserving visit gaps, cohorts, amounts and the week-over-week story. The banner and voice tools read these dates from backend evidence.

## Prepare once

From the repository root:

```bash
cd "/path/to/smbliveagent-clean"
# Install only if this checkout does not already have its environment:
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python tools/prepare_hackathon_demo.py
```

The baseline analysis dates are 22 November, 29 November and 3 December 2026. Preparation imports Weeks 1–3 without materializing campaigns, writes the demo seasonal calendar, and copies Week 4 into `runtime/inbox/`. The generated database is ignored by Git. It never overwrites an existing runtime.

For another rehearsal, use **Reset demo** in the dashboard and confirm. End voice sessions and wait for running work first. The current database is archived locally; the button restores Run #3, 75 customers and an empty queue, with Week 4 staged again. Both evidence sections collapse and transcripts/pending actions clear.

Alternatively, create a new runtime without changing the current one:

```bash
.venv/bin/python tools/prepare_hackathon_demo.py --runtime "$PWD/data-live/rehearsal-02"
```

## Start the correct runtime

Stop any existing server on port 8787 first. In the same terminal:

```bash
export SMB_LIVE_DATA_DIR="$PWD/demo-data/week-on-week-growth-story/runtime"
.venv/bin/python -m tools.run_live_local
```

For the default prepared runtime, `.venv/bin/python -m tools.run_live_local --demo` selects this same directory without needing the export.

For an alternate rehearsal, set `SMB_LIVE_DATA_DIR` to the exact `--runtime` path instead. `SALON_GROWTH_DATA_DIR` is the old application's setting and is not used by this fork. `.env.example` is documentation and is not automatically loaded.

The launcher enables Live and reuses `GOOGLE_CLOUD_PROJECT` or the selected gcloud project, plus existing ADC. It prints neither credentials nor project identifiers. The checked Live configuration is `gemini-3.8-live`, `asia-south1`, API `v1beta1`. Renew ADC only if authentication fails; do not create a service-account key.

Open [the dashboard](http://127.0.0.1:8787/). Before recording, verify **Run #3**, **75 customers**, **409 appointments** in source data, and an **empty campaign queue**. You can start voice before Week 4 and ask the assistant to analyse changes, or use the dashboard CTA first.

## Three-to-five-minute presentation

1. **Problem and baseline.** “A salon owner has customer data but little time to investigate it. The agent watches customer rhythm and prepares decisions.” Show the pre-demo dashboard with 75 customers and no campaigns.
2. **Reveal the new data.** Click **Analyse change**, or start voice and say “Analyse change” / “Naye data ka analysis karo.” This reads the staged Week 4 inbox. Wait for **Run #4**, **87 customers**, **9 at risk**, **₹8,14,600 cumulative revenue**, and **3 campaign suggestions**. No manual CSV upload or page reload is needed.
3. **Investigate by voice.** Click **Start voice**, allow the microphone, and ask: “Is baar kya badla? Kitne customers wapas aaye?” Then: “At-risk customers ke liye kya karna chahiye?” If voice ran the analysis tool, it is already bound to Run #4. If you clicked the CTA while voice was active, restart voice or ask it to analyse change to advance its evidence.
4. **Focus and create a draft.** Ask: “Campaign 1 dikhao. Iska audience kyun eligible hai?” Then: “Create a draft for campaign 1.” Let the full action readback finish. Confirm explicitly: “Create draft for campaign 1.” The card should change from Suggested to Awaiting permission.
5. **Revise with owner control.** Ask: “Make campaign 1 premium, no discount.” Let the new exact readback finish, then say: “Confirm campaign 1.” Show the committed revised offer/message. Interruption can be demonstrated here, but it invalidates unfinished readback; ask for a fresh proposal and finish it before confirming.
6. **Edit the copy.** Ask: “Campaign 1 ka message shorter aur warmer karo.” The assistant reads the existing draft and proposes a complete replacement. Finish the readback and say “Confirm edit for campaign 1.” The offer remains fixed and the card refreshes after the edit commits.
7. **Approve and close.** Ask: “Approve campaign 1.” Finish the readback, then say: “Approve campaign 1.” Show the authoritative approval state and receipt. Say: “The owner authorized this version; no customer messages were sent.” End the voice session.

Campaign numbers above are correct for a newly prepared runtime. Use the IDs actually shown if rehearsing in an already-used database. Each create, revision and approval is a separate decision. Avoid a bare “yes.” The visible **Confirm this exact action** button is the fallback when conservative speech/readback matching refuses a confirmation.

## Expected deterministic campaign queue

| Campaign | Analytical audience | Eligible audience |
| --- | ---: | ---: |
| Hair Spa rebooking | 20 | 20 |
| Facial win-back | 9 | 9 |
| New Year seasonal | 48 | 28 |

The New Year campaign is enabled by the 1 January 2027 calendar written during preparation. Starting from the default `data-live/` without that calendar produces a different third campaign. Campaigns and cohorts may overlap; do not add these audience counts and call them unique recipients.

Week 4's incremental revenue is **₹33,900**, with **24 newly observed appointments**, **12 new profiles**, **6 reactivated customers** and **9 still at risk**. These are fixture observations, not campaign-attributed results. The exports are labeled weeks but have unequal observation windows and include backfilled visits. Do not present the stored 927.3% revenue comparison as a measured business growth result.

## Optional Gemini strategy review

The voice demo does not require the separate text planner. If demonstrating the planning trace too, set these before starting the server:

```bash
export PROACTIVE_PLANNER_ENABLED=1
export GOOGLE_CLOUD_LOCATION=global
```

After Run #4, click **Run new Gemini review** or ask voice to start planning. It runs in the background. This is another model workflow with separate model access/configuration; its availability and output were not established by the Live smoke test. It can add campaigns, so run it after the main deterministic campaign walkthrough, not before a script that assumes IDs 1–3.

## Recovery and limits

- **Already Run #4 before the demo:** the reveal was consumed. Use **Reset demo**, or prepare a fresh `--runtime` directory for another rehearsal. Reprocessing identical inputs is idempotent and will not create another weekly increment.
- **Voice active during a dashboard import:** ask the assistant to “Analyse change” to advance its evidence, or restart voice. A voice-triggered analysis advances automatically and cancels earlier pending actions.
- **No microphone permission or conservative confirmation failure:** keep dashboard buttons as the fallback. Stop session releases the microphone and playback.
- **Network disconnect after confirmation:** the browser recovers the persisted action receipt. Inspect status rather than repeating an action blindly.
- **No staged inbox / wrong campaigns:** verify the server uses `SMB_LIVE_DATA_DIR` for the prepared runtime and that `seasonal_calendar.json` and both inbox CSVs exist there.
- **Current validation:** synthetic cloud audio/tool smoke, automated tests and dashboard inspection passed. Human microphone, accent/noise, real interruption timing and full spoken confirmations still require rehearsal. Do not record these as passed without trying them.

Ask the Live assistant “Explain your steps” to open both the planning trace and the campaign analysis bulletin. It explains recorded actions; an empty planning trace does not imply a Gemini review ran.
