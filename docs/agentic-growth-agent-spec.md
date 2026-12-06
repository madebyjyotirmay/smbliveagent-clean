# Agentic Salon Growth Agent — Technical Specification

## 1. Purpose

Build a local-first Growth Agent for salons, barbers, med spas, massage centres, and similar appointment-led beauty and wellness businesses.

The agent autonomously converts CRM history into cohort changes, prioritized growth opportunities, policy-safe campaign drafts, and a human approval queue. It must improve four business outcomes:

1. Repeat bookings and retention.
2. Average order value through relevant upgrades, bundles, and products.
3. Lifetime value through prepaid packs and memberships.
4. New customer acquisition through referrals.

The agent must **not** autonomously send external communications in the prototype.

## 2. Product boundary

### In scope

- Import a complete CRM sales/appointment export.
- Maintain a durable customer, appointment, cohort, campaign, and outcome history.
- Determine the CRM reference date as the day after the latest valid appointment or sale date in the imported data.
- Create service-specific cohort opportunities and campaign drafts on a repeatable cadence.
- Use Vertex AI Gemini for prioritized campaign design and message writing within deterministic guardrails.
- Display a campaign approval queue in the local dashboard.
- Record owner approval, rejection, and edited-message feedback.

### Out of scope for the prototype

- Automatic WhatsApp/SMS/email sending.
- Dynamic pricing outside configured discount/margin rules.
- Predictive models trained on external data.
- Cloud Run, BigQuery, CRM webhooks, and multi-location tenancy.

## 3. Core design principle

The system is one **Growth Agent** with bounded tools. It is not three independent agents.

```text
Observe → reason → plan → act through tools → validate → remember → learn
```

Deterministic code owns eligibility, audience, pricing limits, consent, contact frequency, and data persistence. Gemini owns prioritization explanation, campaign angle, and message writing. This prevents the model from inventing discounts, targeting ineligible customers, or deciding whether to send.

## 4. System architecture

```text
Salon CRM Excel or CSV export
        │
        ▼
Import and normalization skill
        │
        ▼
SQLite customer-memory store
        │
        ├── Feature and cohort skill (SQL + deterministic Python)
        ├── Opportunity ranking skill
        ├── Offer-policy skill
        ├── Vertex Gemini campaign-planning skill
        ├── Validation and suppression skill
        └── Approval-queue publishing skill
                    │
                    ▼
              Local HTML dashboard
                    │
                    ▼
           Approval / edit / reject feedback
                    │
                    └── Outcome memory for the next run
```

## 5. Runtime and cadence

### Reference date

For every imported snapshot:

```text
reference_date = latest valid closed sale or appointment date + 1 day
```

The agent must never use the computer’s wall-clock date to classify a historical export. If the latest CRM event is 31 January 2026, all recency and due calculations run as of 1 February 2026.

### Local cadence

| Trigger | Agent action |
|---|---|
| Daily 06:00 | Import the newest complete CRM export, deduplicate facts, calculate cohort movement, create eligible drafts. |
| Monday 09:00 | Create the weekly campaign portfolio: win-back, retention, reactivation, AOV, and referral opportunities. |
| Owner decision | Record approval/rejection/edit and update campaign status. |
| Outcome import | Attribute bookings, revenue, and redemptions to campaign recipients; update learning metrics. |

### Idempotency

- Each import gets a source hash.
- Each appointment line gets a durable source-line key.
- An agent run gets a run ID and immutable timestamp.
- A campaign gets a deterministic audience fingerprint: `cohort + service family + eligibility window + offer version`.
- The agent must not create a duplicate active campaign with the same fingerprint.

## 6. Python module blueprint

No module may make direct delivery-provider calls in the prototype.

| Module | Responsibility | Inputs | Outputs |
|---|---|---|---|
| `config.py` | Central settings and policy versions | local config | validated runtime settings |
| `crm_import.py` | Read Salon CRM/CSV workbooks; map columns; preserve source metadata | source workbook/CSV | canonical customer and appointment facts |
| `normalization.py` | Standardize names, service names, dates, statuses, amounts, IDs | raw CRM rows | normalized facts + data-quality issues |
| `repository.py` | SQLite transactions, migrations, queries | domain objects | durable records/views |
| `features.py` | Build recency, frequency, monetary, cadence, service, and value features | appointments | customer feature snapshot |
| `cohorts.py` | Apply SQL cohort rules and record movement | features + policy | cohort snapshot |
| `service_taxonomy.py` | Map staff-specific service labels into service families and complementary-service relationships | service names | normalized family/category/upsell map |
| `opportunities.py` | Aggregate eligible cohorts by service family and rank them | cohorts + features + history | ranked opportunity list |
| `offer_policy.py` | Choose allowed scheme, discount ceiling, expiry, and exclusions | opportunity + policy tables | approved offer envelope |
| `vertex_client.py` | Vertex ADC auth, system instruction, tool/function loop, structured output parsing | sanitized context | campaign-plan response |
| `campaign_planner.py` | Assemble context, call Vertex, validate output, save draft | opportunities + offer envelope | approval-queue campaign |
| `suppression.py` | Enforce consent, frequency, active booking, staff/test, duplicate, and margin exclusions | audience + history | eligible/suppressed recipients |
| `measurement.py` | Attribute bookings/redemptions and calculate lift by campaign variant | outcomes + campaign history | performance snapshot |
| `agent_runner.py` | Orchestrate one complete agent cycle and persist audit events | run trigger | completed/failure run status |
| `dashboard_api.py` | Serve read-only queue, cohort summaries, and owner decision endpoints | SQLite | dashboard JSON |

## 7. Durable data model

### Source and run history

- `source_imports`: source file name, source hash, import timestamp, effective data-through date, record counts, data-quality issues.
- `agent_runs`: run ID, trigger, reference date, policy version, model version, status, trace ID, input import IDs, result summary, error.
- `agent_events`: append-only timeline of planning, tool, validation, and owner-feedback events.

### CRM and analytics facts

- `customers`: canonical customer ID, display name, contact/consent fields when available, staff/test flag.
- `appointments`: transaction-line ID, customer ID, service ID, service family, provider, date, status, amount, source import ID.
- `customer_features`: run ID, customer ID, visits, revenue, AOV, first/last service date, service cadence, days since visit, LTV, preferred service family.
- `cohort_snapshots`: run ID, customer ID, cohort, reason, action type, entry timestamp, exit timestamp.
- `service_taxonomy`: raw service name, service family, category, complementary-service family, upgrade family, retail cross-sell family, margin class.

### Growth decision memory

- `offer_catalog`: approved offer template, scope, required margin class, discount range, expiry rule, campaign type.
- `campaigns`: campaign ID, fingerprint, run ID, target cohort, service family, audience count, offer version, message, status, planned metric, owner decision.
- `campaign_recipients`: campaign ID, customer ID, eligibility reason, suppression reason, send/approval state.
- `campaign_outcomes`: campaign ID, customer ID, booking, redemption, revenue, discount cost, incremental-revenue flag, observed date.
- `experiments`: campaign family, control/variant definition, cohort, sample target, stop condition, winner.

## 8. Agent skills and tool contracts

The skills below are internal business capabilities. Gemini may request tools, but application code executes them.

### 8.1 Data-quality skill

**Goal:** ensure the agent is reasoning on trustworthy facts.

**Tools:** `inspect_import`, `normalize_services`, `flag_data_quality_issue`.

**Rules:** exclude non-closed sales, impossible dates, invalid revenue, staff/test records, and unidentified customers from campaign eligibility. Keep them in the import audit.

### 8.2 Cohort skill

**Goal:** calculate explainable RFM and service-behaviour cohorts.

**Tools:** `build_features`, `apply_cohort_rules`, `compare_cohort_snapshot`.

**Core cohorts:**

- Service-cycle due.
- At risk.
- One-time customer.
- Loyal regular.
- VIP / power user.
- Growing customer.
- Package/membership renewal due when data becomes available.

### 8.3 Opportunity-ranking skill

**Goal:** select the few opportunities that deserve action this run.

**Tools:** `list_cohort_opportunities`, `get_campaign_history`, `get_service_margin_rule`.

**Ranking factors:** reachable customer count, expected booking value, LTV, recency risk, cadence confidence, historic offer performance, contact fatigue, and margin headroom.

### 8.4 Offer-design skill

**Goal:** design a service-specific offer inside a fixed envelope.

**Tools:** `get_offer_catalog`, `get_service_taxonomy`, `get_offer_guardrails`.

**Offer families:** repeat-service pack, membership, rebooking incentive, win-back, second-visit activation, complementary-service bundle, treatment upgrade, product cross-sell, referral, birthday/anniversary, package renewal.

### 8.5 Campaign-writing skill

**Goal:** turn a policy-safe offer into a concise, channel-appropriate message.

**Tools:** `draft_campaign_message`, `validate_message_contract`.

**Rules:** use only merge fields such as `{{first_name}}`; never include raw CRM rows in the Vertex request; never claim guaranteed results; never modify price/discount/expiry set by policy.

### 8.6 Learning skill

**Goal:** decide what to repeat, test, or retire.

**Tools:** `get_campaign_outcomes`, `calculate_incremental_lift`, `create_experiment_recommendation`, `retire_offer`.

**Rules:** do not declare a winner without a configured minimum sample and observation window. Compare against a holdout or historical baseline.

## 9. Cohort rules

The deterministic cohort order is deliberate. A high-value customer who is overdue is first a retention risk.

1. `One-time customer`: exactly one completed visit and no return after the configured second-visit window.
2. `At risk`: days since last visit >= 1.35 × personal expected service cadence.
3. `Service-cycle due`: days since last visit >= 0.85 × personal expected service cadence.
4. `VIP regular`: power user threshold or highest value/frequency segment, not currently due or at risk.
5. `Loyal regular`: repeat customer with recurring behaviour, not currently due or at risk.
6. `Growing customer`: remaining eligible customers.

The cadence should use median valid gaps for customers with enough history; otherwise use the service-family default cadence. The agent must retain the reason and confidence behind each classification.

## 10. Campaign policy catalogue

| Campaign type | Audience | Offer envelope | Primary metric |
|---|---|---|---|
| Gentle rebooking | Service-cycle due | small service-specific benefit, 7-day expiry | booked appointments |
| Win-back | 1.35–3× overdue | 10–15% off habitual service or equal-value add-on | recovered bookings |
| Deep reactivation | >3× overdue | up to 20% only where margin allows; otherwise value-add | reactivated customers |
| Second-visit activation | One-time customers | second-visit incentive, 14–30 day window | second-visit conversion |
| Prepaid pack | Loyal regulars | 3+1, 5+1, 6+2 chosen by cadence and margin | prepaid revenue / future visits |
| Preferred-client membership | VIPs | priority booking, preferred provider, benefits; limited discount | retention / member LTV |
| Upgrade | stable basic-service customers | premium treatment in same family | AOV lift |
| Complementary bundle | service family with mapped complement | two-service bundle | multi-service attachment |
| Retail cross-sell | treatment/customer family with catalog match | home-care recommendation | retail attachment |
| Referral | satisfied loyal/VIP audience | dual-sided service credit | referred first bookings |
| Package renewal | package nearly used | continuity perk | renewal rate |

No discount campaign is eligible until a service margin class and maximum discount have been configured. The agent may recommend a non-cash value add while a service is unpriced.

## 11. Vertex Gemini interaction design

### System instruction

```text
You are the Growth Operations Agent for an appointment-led beauty and wellness business.

Your objective is to increase repeat bookings, customer lifetime value, average order value, and referrals while protecting margin and customer trust.

Use the supplied tool results and policy constraints only. Never infer customer facts that were not supplied. Do not change discount, expiry, channel, audience, consent, or margin limits. Do not send messages. Produce concise, owner-reviewable campaign plans in the required JSON contract. Prefer relevance and service continuity over blanket discounts.
```

### Planning request

```text
Review the eligible campaign opportunities. Select at most three that are materially distinct in objective and audience. Prioritize expected incremental value, not raw audience size.

For each selected opportunity:
1. State the target cohort and service family.
2. Use the provided offer envelope unchanged.
3. Write one WhatsApp template using {{first_name}} only.
4. State the success metric, expiry, and principal risk.
5. Request publication to the approval queue.
```

### Sanitized context contract

```text
- Cohort and service-family aggregates only.
- Audience count and aggregate value/cadence metrics.
- Campaign history and performance aggregates.
- Approved offer envelope and policy limits.
- No customer names, phone numbers, emails, raw appointments, or message history.
```

### Required JSON response

```text
campaigns[]
  campaign_type
  cohort
  service_family
  audience_definition
  offer_id
  offer_text
  fixed_discount_pct_or_null
  expiry_days
  channel
  message_template
  success_metric
  principal_risk
  rationale
```

Application validation must reject a response whose cohort, service family, offer ID, discount, expiry, or channel differs from the offer envelope. Vertex structured JSON output and function calling are used to make the plan/tool loop machine-readable. [Vertex function calling](https://cloud.google.com/vertex-ai/generative-ai/docs/multimodal/function-calling) and [system instructions](https://cloud.google.com/vertex-ai/generative-ai/docs/learn/prompts/system-instruction-introduction) support this pattern.

## 12. Controlled tool loop

1. `list_cohort_opportunities` returns ranked, aggregate opportunities.
2. Gemini selects up to three and requests `get_offer_guardrails` for each.
3. Application returns exact allowed offer text, discount ceiling, expiry, and exclusions.
4. Gemini returns structured campaign drafts.
5. `validate_campaign_plan` enforces schema, service-policy, message, frequency, and consent constraints.
6. `create_campaign_draft` persists valid drafts with `awaiting_approval` status.
7. `publish_approval_queue` makes them visible in HTML.
8. Owner feedback is saved through `record_owner_decision`.

The runner must cap the loop at three model tool rounds and three campaign drafts per weekly planning run.

## 13. Suppression and safety policy

- Do not target a customer with a future confirmed booking.
- Do not contact a customer outside marketing consent or channel preference.
- Do not target a recipient more than once in the configured contact window.
- Do not create a second active offer for the same customer/service family.
- Exclude staff, test customers, zero-value internal services, refunds, and unresolved data-quality issues.
- Do not discount a service with unknown or insufficient margin.
- Do not use sensitive inferred attributes or health-related claims.
- Require owner approval before any external delivery.

## 14. Measurement and learning design

For every approved campaign, define a control/holdout group where audience size permits.

| Metric | Definition |
|---|---|
| Booking conversion | recipients with a qualifying booking / delivered recipients |
| Incremental bookings | campaign conversion minus holdout/baseline conversion |
| Incremental revenue | campaign revenue minus expected baseline revenue |
| AOV lift | campaign-recipient AOV versus comparable baseline |
| Retention lift | next-cycle repeat rate versus comparable baseline |
| Discount cost | redeemed discount plus add-on cost |
| Gross-margin contribution | incremental revenue less discount/add-on cost |

The agent learns at the offer/service-family/cohort level, not by memorizing individual personal data. It may recommend scaling, revising, or retiring an offer; it may not change policy limits by itself.

## 15. Local prototype deployment

- Local Python runtime.
- SQLite database under the prototype data directory.
- Local HTML dashboard served on `127.0.0.1`.
- Application Default Credentials for Vertex AI.
- `launchd` scheduler invokes one agent-run command; the command writes logs and exits.
- Secrets are environment variables or local OS keychain references, never browser fields or committed files.

## 16. Acceptance criteria

1. A CRM import creates an auditable source record and identifies its correct reference date.
2. Re-running an unchanged import does not duplicate appointments, cohorts, or active campaign drafts.
3. Cohort decisions are reproducible from stored facts and policy version.
4. The weekly agent run creates no more than three distinct campaign drafts.
5. Each draft names an eligible cohort, service family, allowed offer, expiry, and measurable objective.
6. A Gemini response cannot alter deterministic discount, channel, expiry, or audience constraints.
7. The HTML queue displays draft, audience summary, offer, message, rationale, and approval status.
8. Rejected or edited owner feedback is retained and visible to the learning skill.
9. No campaign is externally sent in the prototype.

## 17. Delivery sequence

1. Service taxonomy and margin/discount-policy configuration.
2. Data-quality and canonical import pipeline.
3. Cohort snapshot and opportunity ranking.
4. Offer catalog and deterministic suppression engine.
5. Vertex tool-loop and structured campaign-plan validation.
6. Approval queue and owner feedback.
7. Outcome import and experiment measurement.
8. Local scheduling, audit logs, and evaluation suite.
