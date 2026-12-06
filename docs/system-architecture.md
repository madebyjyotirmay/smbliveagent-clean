# Salon Growth Agent — system architecture

## Purpose and scope

The Salon Growth Agent is a local-first prototype that converts complete salon CRM exports into an explainable, owner-reviewable growth portfolio. It imports customer and appointment facts, calculates customer cadence and cohorts, evaluates reason-coded eligibility and seasonal opportunities, asks Vertex AI Gemini to investigate sanitized evidence and refine bounded drafts, and persists all decisions in SQLite.

The system does **not** send a customer message. Its terminal action is a durable approval record. Delivery remains blocked whenever consent or channel-preference evidence is missing.

## Component view

```mermaid
flowchart LR
    CRM["Salon CRM / ERP export"] --> INBOX["data/inbox CSV files"]
    XLSX["Salon CRM sales workbook"] --> IMPORTER["Workbook importer"]
    IMPORTER --> INBOX

    SCHEDULER["launchd cadence"] --> RUNTIME["Agent runtime"]
    UI["Owner dashboard"] --> API["Local HTTP API"]
    API --> RUNTIME

    RUNTIME --> SQL["Cohort SQL, eligibility, and seasonal policy engine"]
    SQL --> DB[("SQLite memory and audit log")]
    RUNTIME --> GEMINI["Vertex AI Gemini\nsanitized tools + structured contracts"]
    GEMINI --> RUNTIME
    RUNTIME --> DB

    DB --> API
    API --> UI
    UI --> DECISION["Approve / edit / reject"]
    DECISION --> API
    API --> DB

    DB -. "No delivery connector in prototype" .-> BLOCKED["External send blocked"]
```

## Runtime components

| Component | Implementation | Responsibility |
|---|---|---|
| Source importer | `import_salon_crm_workbook.py` | Converts supported Salon CRM workbook rows into canonical customer and appointment CSVs. |
| Watched source | `data/inbox/customers.csv`, `data/inbox/appointments.csv` | Holds the latest complete snapshot used by scheduled and proactive runs. |
| Agent runtime | `agent_runtime.py` | Orchestrates ingestion, idempotency, features, cohorts, opportunity ranking, campaign persistence, readiness, events, and inbox items. |
| Cohort engine | `sql/cohort_engine.sql` | Calculates durable customer features and deterministic cohort assignments. |
| Campaign policy | `planning_files/server.py`, `growth_agent/eligibility.py`, `growth_agent/seasonal.py` | Normalizes service families, evaluates reason-coded eligibility, produces seasonal candidates, fixes offer envelopes, invokes Gemini, and validates model output. |
| Local API | `planning_files/server.py` | Serves the dashboard and exposes run, inbox, campaign, Gemini-refinement, and owner-decision endpoints. |
| Durable state | `data/salon_growth.sqlite3` | Stores runs, facts, snapshots, opportunities, campaigns, recipients, decisions, and events. |
| Owner interface | `static/index.html`, `static/app.js`, `static/styles.css` | Displays the growth pulse, attention inbox, ranked opportunities, delivery blockers, and approval controls. |
| Cadence | `ops/com.salon-growth-agent.plist.example` | Runs the same policy-versioned agent cycle on a local schedule. |
| Generative service | Gemini 3.5 Flash through the Google Gen AI SDK in Vertex AI mode | Refines message wording and runs a privacy-checked investigation/tool loop with a critic and deterministic validator. |

## End-to-end data flow

```mermaid
sequenceDiagram
    participant T as Trigger
    participant A as Agent runtime
    participant D as SQLite
    participant P as Policy engine
    participant G as Vertex Gemini
    participant O as Owner dashboard

    T->>A: Scheduled run, proactive API call, or uploaded snapshot
    A->>A: Validate and hash complete sources
    A->>D: Look up source hashes + policy version
    alt Identical completed run exists
        D-->>A: Existing run and portfolio
        A-->>O: Idempotent replay
    else New source or policy version
        A->>D: Persist normalized facts and run record
        A->>D: Calculate features and cohort snapshot
        A->>P: Rank cohort-service opportunities
        P-->>A: Selected portfolio and fixed offer envelopes
        loop Up to three selected opportunities
            A->>G: Aggregated context + fixed envelope + fallback draft
            G-->>A: Structured wording proposal
            A->>P: Validate invariant fields and message guardrails
            P-->>A: Accepted wording or deterministic fallback
            A->>D: Persist campaign, recipients, blockers, and events
        end
        A-->>O: Inbox, growth pulse, opportunities, and approval queue
    end
    O->>D: Owner decision through local API
```

## HTTP interface

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/latest` | Return the latest completed dashboard state. |
| `GET` | `/api/inbox` | Return the latest proactive attention items. |
| `GET` | `/api/campaigns` | List campaigns, optionally filtered by status. |
| `POST` | `/api/run-proactive` | Run the watched inbox through the autonomous cycle. |
| `POST` | `/api/run-agent` | Run a manually uploaded complete snapshot. |
| `POST` | `/api/gemini-draft` | Re-refine one pending campaign within its fixed envelope. |
| `POST` | `/api/campaigns/{id}/decision` | Approve, reject, or edit a pending campaign. |

## Persistence model

| Table | Durable responsibility |
|---|---|
| `agent_runs` | Trigger, policy version, source fingerprints, lifecycle, summary, and errors. |
| `customers` | Latest normalized customer identity record. |
| `appointments` | Deduplicated historical appointment facts. |
| `customer_features` | Per-run visits, value, average order value, cadence, recency, and primary service. |
| `cohort_snapshots` | Per-run customer cohort and prescribed action. |
| `opportunities` | Ranked cohort-service groups with value, confidence, rationale, risk, and selection state. |
| `campaigns` | Fixed envelope, message, source, readiness, status, staleness, and owner decision. |
| `run_campaigns` | Ordered mapping from a run to its selected portfolio. |
| `campaign_recipients` | Analytical membership, delivery eligibility, and suppression reason per customer. |
| `agent_events` | Human-readable audit trail powering the growth pulse. |

## Trust boundaries and privacy

The local process receives raw CRM rows and persists the minimum state required for the prototype. Vertex Gemini receives only aggregate cohort facts, aggregate service mix, policy-safe evidence, and deterministic campaign envelopes. Names, customer IDs, phone numbers, email addresses, raw appointment rows, and recipient lists are not included in the model request.

The generative response is untrusted input. It must pass local validation before persistence. Delivery readiness is then calculated independently, so an acceptable draft cannot make an ineligible customer contactable.

## Reliability and failure behavior

- Source hashes plus `POLICY_VERSION` make completed runs idempotent.
- Appointment fact hashes prevent duplicate historical rows.
- Audience-and-offer fingerprints prevent duplicate pending campaigns.
- Pending drafts become stale after the configured policy interval.
- A Gemini failure produces a deterministic fallback draft instead of aborting the whole cycle.
- A rejected Gemini response cannot change campaign eligibility, objective, offer, channel, or delivery readiness.
- Failed runs retain an error record rather than overwriting the last completed portfolio.
- The demo marks policy-eligible recipients as campaign-ready, but the prototype has no customer-delivery connector. Production delivery still requires consent, channel preference, and frequency controls.

## Deployment shape

The prototype is a single-user local application:

```text
Browser → 127.0.0.1:8787 → Python runtime → local SQLite
                                  └──────→ Vertex AI over authenticated HTTPS
```

It uses the Google Gen AI SDK (`google-genai` 2.x), Gemini 3.5 Flash (`gemini-3.5-flash`), and Google Cloud application-default credentials in Vertex AI mode. A production deployment would need authenticated multi-tenant APIs, encrypted secrets and customer data, a queue/worker boundary, observability, explicit consent ingestion, channel-provider delivery, frequency caps, and post-campaign outcome ingestion.
