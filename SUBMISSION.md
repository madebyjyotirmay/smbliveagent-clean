# Salon Growth Agent — Project Submission

## Tagline

> **Turn customer rhythm into timely, owner-approved growth.**

## About the project

### Inspiration

Salon owners do not lack customer data. They already have years of appointments, services, spending, and repeat-visit history inside their CRM. The real problem is that this data is usually reviewed as a report after the opportunity to act has passed.

A regular customer quietly drifts beyond their normal service cycle. A valuable customer becomes at risk. A first-time visitor never makes a second booking. A festival creates a short planning window, but the owner notices only when the calendar is already full. Most small businesses do not have a dedicated growth analyst watching these signals every week.

That inspired Salon Growth Agent: a proactive AI Growth Officer for appointment-led businesses. Instead of waiting for the owner to ask a perfect question, the agent watches customer rhythm, detects meaningful changes, investigates the best opportunities, and brings a small set of explainable actions to the owner.

We wanted the experience to feel like having a thoughtful growth teammate—not another analytics dashboard and not a generic AI copy generator. It should proactively say what changed, explain why an action is worth considering, answer follow-up questions, and still leave the final decision with the owner.

### What it does

Salon Growth Agent converts complete salon CRM exports into an owner-reviewable weekly growth plan.

It calculates customer cadence, recency, visit frequency, lifetime value, average order value, preferred service, and deterministic cohorts such as service-cycle due, at risk, loyal regular, VIP regular, and one-time customer. It then ranks growth opportunities across rebooking, win-back, second-visit, cross-sell, membership, service-pack, and seasonal strategies.

Gemini acts as the investigative intelligence layer. It decides which privacy-safe tools to call, compares business periods, runs the local opportunity analysis, checks the seasonal calendar, inspects individual opportunities, reviews campaign history, and samples pseudonymous behavioral bands. It turns that evidence into a structured growth plan containing observations, falsifiable hypotheses, one to three initiatives, rejected alternatives, risks, success metrics, and a next-review trigger.

The owner sees the result in two places:

- A **Growth Command Center** showing customer movement, ranked opportunities, Gemini’s auditable investigation trace, critic findings, deterministic validation, and the campaign approval queue.
- An **owner-only Telegram assistant** that proactively sends weekly updates and campaign reviews, then answers natural follow-up questions using the persisted evidence behind the plan.

The agent can propose a timely rebooking campaign, a win-back campaign for overdue customers, and a Navratri campaign using relevant services and an owner-configured festival window. The owner can ask why a campaign was selected, explore its risks, request a premium no-discount revision, and confirm that exact change.

### How we built it

The system is intentionally split between flexible model reasoning and deterministic business authority.

The local Python runtime ingests customer and appointment CSV exports into SQLite. SQL and Python calculate customer features, cohorts, weekly movement, ranked opportunities, reason-coded eligibility, audience suppression, and fixed offer envelopes. Source hashes and policy versions make runs reproducible, while appointment and campaign fingerprints prevent duplicates.

The proactive planning loop uses Gemini 3.5 Flash through the Google Gen AI SDK in Vertex AI mode. Gemini receives a sanitized planning brief and an allow-listed set of local tools. Every tool response has a durable evidence ID, and selected opportunities must be inspected before they can become initiatives. Gemini returns the explicit `growth-plan-v1` structured contract.

A separate Gemini critic reviews the proposal, after which deterministic Python validation checks evidence references, opportunity and offer IDs, initiative ranking, message rules, measurement windows, risks, and stop conditions. Only a valid plan can be materialized into the approval queue.

The frontend is a local HTML, CSS, and vanilla JavaScript dashboard served by Python. SQLite is the durable memory shared by the dashboard and Telegram process. The Telegram bot uses outbound HTTPS polling for owner interactions, while an authenticated Cloud Run relay sends proactive notifications. Raw customer identities and appointment rows never leave the local runtime.

For the demo, we built a cumulative five-snapshot story. Weeks 0–3 establish historical customer rhythm. Week 4 introduces 24 newly observed appointments, 12 new customers, six reactivations, nine customers still at risk, and an active Navratri planning window. This produces a credible before-and-after story rather than a static prefilled dashboard.

### Challenges we faced

#### Making Gemini an investigator instead of a copywriter

Our first versions assembled most of the answer in Python and asked Gemini only to phrase it. That did not feel genuinely agentic. We redesigned the workflow so Gemini chooses tools and evidence while deterministic services remain responsible for facts and policy.

#### Combining tool calling with strict structured output

Tool-enabled Gemini responses can contain function-call parts instead of text. We initially encountered SDK warnings when mixed responses were treated as text, and later saw Gemini return a valid-looking but incorrect top-level object after it finished investigating. We added direct response-part handling, privacy-safe structural logging, an explicit nine-field growth-plan contract, and a detailed completion checklist covering every tool and required output field.

#### Keeping every surface on the same state

The dashboard, analytical runtime, and Telegram bot initially could point to different SQLite locations depending on how each process was launched. This produced confusing review-queue counts. We introduced a shared `SALON_GROWTH_DATA_DIR` runtime configuration and an isolated, reproducible demo database.

We also found that a successful Gemini review updated Telegram immediately but left the browser’s in-memory campaign queue stale. The campaigns were correctly committed; the dashboard simply refreshed the plan trace without reloading the approval queue. We updated the frontend to reload the persisted campaigns and all related counters after each Gemini review.

#### Being proactive without becoming unsafe

We wanted the agent to surface actions before the owner asked, but not autonomously contact customers. We separated recommendation, draft creation, and final send permission. We also kept customer-level eligibility and delivery decisions outside the model. The prototype deliberately stops at a durable owner authorization record and has no customer-delivery connector.

#### Creating a convincing two-minute demo

A pre-populated dashboard did not communicate proactivity. We created cumulative weekly data so the audience can see the historical state, introduce Week 4, receive a Telegram alert, watch Gemini investigate, and then review the resulting campaigns in both channels.

### What we learned

The most important lesson was that an effective AI agent is not just a model with tools. It needs durable memory, explicit contracts, observable evidence, clear ownership of facts, and well-defined terminal actions.

We learned that generative AI is especially valuable for deciding what to inspect, connecting evidence across tools, forming testable hypotheses, explaining tradeoffs, and holding a natural follow-up conversation. Deterministic code is better suited to customer eligibility, identifiers, financial calculations, offer policy, state transitions, validation, and approval.

We also learned that privacy is easier to maintain when it is part of tool design. Gemini never needs customer names, phone numbers, emails, raw visits, or recipient lists to reason about aggregate customer behavior. Temporary pseudonymous references and banded values provide useful behavioral variation without turning the model into a targeting database.

Finally, proactivity is a product experience, not merely a scheduler. The Telegram notification, the visible change from Week 3 to Week 4, the persisted evidence trace, and the immediate approval queue are what make the agent feel like a growth officer rather than a report generator.

### Accomplishments we are proud of

- Built an end-to-end proactive workflow from CRM ingestion to owner-reviewed campaigns.
- Made Gemini’s investigation visible through sanitized tool evidence, observations, hypotheses, critic findings, and validation results.
- Created one consistent experience across the dashboard and Telegram.
- Kept raw customer identities and appointment rows outside Gemini.
- Added local seasonal policy generation for a timely Navratri campaign.
- Implemented confirmable conversational campaign revisions without giving Gemini unrestricted mutation access.
- Made the complete demo resettable and reproducible from historical data.

### What’s next

The next step is to evolve the prototype into a secure multi-tenant product with authenticated APIs, encrypted customer data, centralized job execution, explicit consent and channel-preference ingestion, contact-frequency limits, and integrations with messaging providers.

We also want to ingest campaign outcomes so the agent can compare recommendations with actual bookings, learn which strategies work for each business, and automatically schedule evidence-based review windows. The long-term vision is a Growth Officer for appointment-led SMBs that continuously observes, proposes, learns, and improves—while the owner remains in control.

## Elevator pitch

Salon owners already have the data needed to grow, but it is trapped in appointment exports and reviewed too late. Salon Growth Agent acts as a proactive AI Growth Officer: it watches weekly customer behavior, detects retention and revenue opportunities, asks Gemini to investigate privacy-safe evidence, and prepares a small campaign portfolio for the owner to review in the dashboard or Telegram.

It does not simply generate marketing copy. It decides what deserves attention, shows the evidence behind each recommendation, calculates customer eligibility locally, surfaces seasonal moments such as Navratri, and keeps every campaign behind explicit owner approval.

## The problem

Appointment-led small businesses lose revenue quietly:

- regular customers drift beyond their normal service cycle;
- at-risk customers are noticed only after they have lapsed;
- first-time customers never receive a relevant second-visit prompt;
- seasonal demand is acted on too late;
- CRM reports show totals, but do not turn those totals into timely action;
- generic AI campaign tools cannot explain who was selected, why the offer is appropriate, or whether the recommendation is safe.

Owners need a system that behaves less like another dashboard and more like a trusted growth operator—proactive, conversational, explainable, and still under their control.

## The solution

Salon Growth Agent is a local-first, privacy-aware Growth Officer prototype for salon owners. It turns complete Salon CRM exports into customer cohorts, ranks retention, reactivation, and seasonal opportunities, and prepares a small, owner-reviewable campaign portfolio. It combines deterministic analytics with Gemini-led investigation over sanitized evidence, while retaining local policy controls, auditability, and owner approval for every proposed action.

The product has three connected surfaces:

1. **A proactive local agent** that observes new CRM snapshots, compares customer movement, and persists an auditable weekly business memory.
2. **A Growth Command Center** that shows customer health, ranked opportunities, Gemini’s sanitized investigation trace, and the campaign approval queue.
3. **An owner-only Telegram assistant** that sends proactive updates and lets the owner ask follow-up questions using the persisted evidence behind the plan.

## Demo story and outcome

The included five-snapshot scenario starts with historical customer rhythm and introduces a material Week 4 change. The final snapshot contains:

- **24 newly observed appointments**;
- **12 new customer profiles**;
- **6 at-risk customers reactivated**;
- **9 customers still at risk**; and
- **3 owner-reviewable campaigns** covering service rebooking, win-back, and Navratri demand.

In the demo, the owner first sees the historical dashboard with no campaign queue. When Week 4 arrives, the agent detects the change and sends a Telegram update. Gemini then investigates the opportunity portfolio with bounded tools, inspects evidence, proposes campaigns, and records observations, hypotheses, risks, critic findings, and deterministic validation results. The same proposals appear immediately in Telegram and the dashboard approval queue.

The owner can ask why a campaign was selected, explore its risks, request a more premium no-discount positioning, and approve the exact revision through a confirmation control.

## Why Gemini is essential

Gemini is the investigative and conversational intelligence layer—not the database or policy authority.

- Gemini chooses which privacy-safe tools to call and what evidence to inspect.
- It compares periods, evaluates ranked opportunities, checks seasonal context, inspects campaign history, and samples pseudonymous behavioral bands.
- It returns a strict `growth-plan-v1` contract containing evidence-backed observations, falsifiable hypotheses, one to three initiatives, rejected alternatives, risks, success metrics, and a next-review trigger.
- A separate Gemini critic challenges the plan before deterministic validation.
- On Telegram, Gemini chooses which persisted planning or campaign evidence is needed to answer each follow-up question.

This separation lets the model reason flexibly while Python remains authoritative for facts, eligible offers, targeting, persistence, approval, and execution boundaries.

## What makes it different

- **Proactive rather than prompt-first:** the agent notices material customer movement and tells the owner what needs attention.
- **Action-oriented rather than descriptive:** it turns analysis into a bounded portfolio of concrete campaigns.
- **Evidence-backed rather than opaque:** every observation cites stored tool evidence, and the dashboard exposes an audit trace instead of hidden chain-of-thought.
- **Local-first rather than data-hungry:** raw CRM rows and customer identities remain on the owner’s machine.
- **Seasonally aware rather than generic:** owner-configured events become policy-bounded opportunities tied to relevant services and customer behavior.
- **Conversational across time:** Telegram follow-ups use the original persisted plan, evidence, critic findings, and active campaign context.
- **Human-controlled rather than autonomous delivery:** campaign creation and final send permission are separate owner decisions.

## Features and functionality

- Imports canonical customer and appointment CSV files, plus a supported Salon CRM **Combined Sales** workbook conversion path.
- Computes visit frequency, revenue, average order value, service preference, cadence, recency, and deterministic customer cohorts.
- Ranks cohort/service opportunities and selects a diversified portfolio of up to three campaigns.
- Produces a growth dashboard with the latest run, cohort changes, opportunities, campaigns, delivery blockers, and audit events.
- Applies local, reason-coded eligibility rules for cohort fit, service fit, future bookings, campaign overlap, outreach fatigue, and capacity; the owner can see aggregate inclusion and suppression reasons without exposing recipient identities.
- Creates a policy-bounded seasonal opportunity from an owner-configured local calendar. The included demo fixture uses a Navratri booking campaign with priority slots and a complimentary finishing touch rather than a blanket discount.
- Uses Vertex AI Gemini to improve campaign wording inside a fixed policy envelope. The deterministic system rejects output that changes the audience, objective, offer, or channel, or violates message guardrails.
- Supports an opt-in Gemini planning loop with privacy-checked tools, an explicit structured-output contract, a separate Gemini critic, deterministic validation, one repair turn, and an auditable planning trace. Safe diagnostics record response structure, not model text or customer data.
- Implements a two-stage owner decision queue: create a draft, then separately approve or reject it. An approved item is an authorization record only; this prototype does not send customer messages.
- Keeps the dashboard’s persisted approval queue synchronized after a Gemini review, so new campaign proposals are immediately reviewable.
- Provides an owner-only Telegram assistant for Gemini-backed aggregate business questions, weekly CRM summaries, and combined Gemini campaign-review notifications. It has idempotent update handling, SQLite-backed owner context, and confirmable premium/no-discount campaign revisions.
- Makes runs repeatable with source hashes and a policy version, prevents duplicate appointment facts and active campaign drafts, and persists audit history in SQLite.

## Technologies used

| Area | Technology |
|---|---|
| Application and API | Python 3, standard-library `ThreadingHTTPServer` |
| Frontend | HTML, CSS, vanilla JavaScript |
| Analytics | SQLite and SQL cohort calculations |
| Generative AI | Google Gen AI SDK (`google-genai`) using Vertex AI Gemini 3.5 Flash |
| Authentication | Google Cloud application-default credentials (ADC) for Vertex AI |
| Scheduling | macOS `launchd` example configuration |
| Notifications and assistant | Telegram Bot HTTP API; authenticated Cloud Run notification relay; SQLite-backed owner context |
| Policy and observability | Reason-coded eligibility engine, local seasonal calendar, structured Gemini contracts, privacy-safe diagnostics |
| Quality checks | Python `unittest` suite |

## Other data sources used

The project analyzes data supplied by the salon rather than a public dataset:

- Customer CRM export: customer identifier and optional name/contact fields, retained locally.
- Appointment/transaction export: customer identifier, appointment date, service, and amount.
- Salon CRM **Combined Sales Report with Service Frequency and LTV** workbook: supported through the included importer, which reads closed sales and emits the canonical CSV inputs.
- Included sample CSVs and a cumulative five-snapshot demo dataset: provided for local demonstration and tests.
- Owner-configured local seasonal calendar: supplies event dates, planning windows, relevant services, and campaign themes; the demo includes Navratri.

Vertex AI receives only aggregate opportunity facts and a fixed campaign envelope. Raw customer records, names, identifiers, phone numbers, emails, appointment rows, and recipient lists are excluded from model requests.

## Findings and learnings

- Local deterministic analytics can surface useful retention and reactivation opportunities before a model is involved.
- Generative AI is most reliable here as a bounded collaborator: it can investigate sanitized evidence and improve wording, while deterministic policy preserves targeting, offer, eligibility, and approval rules.
- Privacy controls are product controls, not a post-processing step. Keeping CRM facts local and exposing only limited aggregate or pseudonymous, banded planning data materially reduces risk.
- Explicit structured-output contracts and privacy-safe diagnostics make model failures observable without storing hidden reasoning, raw evidence, or customer data.
- A two-stage approval flow, reason-coded eligibility, and durable audit trail make proposed campaigns understandable and reversible for the owner.
- Seasonal policies can give a campaign portfolio a timely business reason while retaining the same deterministic audience and offer controls as always-on opportunities.
- A combined owner notification is more useful when it distinguishes the latest CRM facts from a newly completed Gemini review; it avoids implying that a planning action imported new data.
- The demo can mark policy-eligible audiences as campaign-ready, but no customer delivery connector exists. Production delivery still requires consent/channel-preference ingestion and frequency controls.
- Source and policy fingerprints make analytical runs reproducible and avoid duplicate campaign creation when an unchanged export is reprocessed.

## Safety and trust model

The design separates model judgment from business authority:

- Customer names, phone numbers, emails, keys, appointment rows, and recipient lists are excluded from Gemini tool results.
- Small groups are suppressed, and customer behavior samples use temporary pseudonymous references plus banded monetary and timing values.
- Gemini can select only opportunity and offer IDs returned by allow-listed tools.
- Structured model output is parsed as untrusted input and checked by a critic and deterministic validator.
- Campaign message templates are constrained by length, merge-field, offer, channel, and unsupported-claim rules.
- Approval is durable and two-stage: first create the exact draft, then grant final send permission.
- The prototype deliberately has no customer-delivery connector.

## Potential impact

For a salon owner, the value is not “more AI content.” It is faster recognition of revenue leakage, better-timed customer outreach, and fewer hours spent interpreting spreadsheets. The same pattern can extend to other appointment-led SMBs—spas, clinics, fitness studios, tutors, repair businesses, and professional services—where customer cadence and timely follow-up drive repeat revenue.

The product’s central promise is simple: every week, tell the owner what changed, what action is worth considering, why it is justified, and what decision is needed next.

## Two-minute demonstration

1. Open the historical Growth Command Center with an empty approval queue.
2. Process Week 4 and show the customer movement and incremental metrics.
3. Show the proactive Telegram alert before the owner asks a question.
4. Run the Gemini review and briefly show its selected tools, evidence, hypotheses, critic, and validation result.
5. Reveal the three campaign proposals in both Telegram and the dashboard.
6. Ask a natural Telegram follow-up about one campaign’s rationale or risk.
7. Request a premium, no-discount revision and show the confirmation step.
8. Close on the owner approval queue: the agent has done the investigation, but the owner retains control.

## Architecture diagram

```mermaid
flowchart LR
    CRM["Salon CRM / ERP CSV export"] --> INBOX["Local inbox CSV files"]
    CRMBOOK["Salon CRM Combined Sales workbook"] --> IMPORT["Workbook importer"] --> INBOX
    SCHED["Manual trigger / launchd schedule"] --> RUNTIME["Python agent runtime"]
    DASH["Owner dashboard\nHTML/CSS/JavaScript"] <--> API["Local Python HTTP API"]
    API --> RUNTIME
    INBOX --> RUNTIME
    RUNTIME --> COHORT["SQL cohort, opportunity\nand seasonal engine"]
    COHORT <--> DB[("Local SQLite\naudit, policy and campaign state")]
    RUNTIME --> POLICY["Deterministic eligibility,\npolicy and validation"]
    POLICY <--> GEMINI["Vertex AI Gemini\nsanitized tools and structured contracts"]
    POLICY --> DB
    DB --> API
    RUNTIME -. "Combined CRM + plan notification" .-> CLOUD["Authenticated Cloud Run relay"] --> TG["Telegram owner assistant"]
    TG --> POLICY
    DB -. "No customer delivery connector" .-> BLOCKED["Customer delivery\nnot implemented"]
```

## Reproducibility

Follow the step-by-step local setup in the [README](README.md#local-spin-up). The repository includes sample CRM files, an isolated Python environment workflow, an optional Vertex AI configuration path, and a test command. The application remains usable without Google Cloud credentials: it produces deterministic draft copy when Vertex AI is unavailable.

## Current snapshot and next steps

This is a local prototype, not a production delivery system. The demo treats policy-eligible audiences as ready so the campaign workflow can be evaluated, but it intentionally has no customer-delivery connector. Natural next steps are authenticated multi-user deployment, encrypted secrets and customer data, a queue/worker boundary, explicit consent and channel-preference ingestion, channel-provider integration with frequency caps, and post-campaign outcome measurement.
