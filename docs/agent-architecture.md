# Salon Growth Agent — agent architecture

> **Current-state note:** the implemented runtime is proactive, but Gemini currently has only a bounded wording role after deterministic portfolio selection. The intended model-led planning evolution is specified in [`gemini-proactive-agent-plan.md`](gemini-proactive-agent-plan.md).

## Short answer: why this is agentic

This is agentic because the software operates a repeated **observe → reason → act → remember → escalate** loop in pursuit of a standing business goal. It does more than answer a prompt: it watches a source on a cadence, detects whether the world changed, chooses among possible growth actions, creates bounded artifacts, records its work, and asks the owner only for decisions that require human authority.

This is proactive because the loop can start from a schedule or watched inbox without the owner opening the dashboard or requesting a campaign. The dashboard is an approval and audit surface, not the thing that gives the agent its initiative.

## Agent contract

**Goal:** identify explainable opportunities to improve repeat visits and relevant customer value.

**Inputs:** complete customer and appointment snapshots, the current policy version, historical agent memory, and owner decisions.

**Actions:** import facts, calculate features, classify cohorts, compare snapshots, rank opportunities, create draft campaigns, evaluate readiness, publish attention items, and persist decisions.

**Terminal boundary:** create an owner-reviewable approval record. The prototype has no external send action.

**Non-goals:** autonomous pricing, unconstrained discounting, customer eligibility decided by an LLM, invented booking paths, or contacting customers without consent evidence.

## The agent loop

```mermaid
flowchart TD
    TRIGGER["Schedule, watched inbox, or explicit proactive run"] --> OBSERVE["Observe complete CRM snapshot"]
    OBSERVE --> DEDUPE{"Same source hashes and policy version?"}
    DEDUPE -- Yes --> RECALL["Recall completed run"]
    RECALL --> REPORT["Report idempotent replay"]
    DEDUPE -- No --> MODEL["Calculate features, cadence, cohorts, and changes"]
    MODEL --> RANK["Rank cohort-service opportunities"]
    RANK --> SELECT["Select up to three diverse opportunities"]
    SELECT --> ENVELOPE["Create fixed offer and channel envelopes"]
    ENVELOPE --> GEMINI["Ask Gemini to refine wording"]
    GEMINI --> VALIDATE{"Local guardrails pass?"}
    VALIDATE -- No --> FALLBACK["Use deterministic fallback"]
    VALIDATE -- Yes --> READY["Evaluate recipient readiness"]
    FALLBACK --> READY
    READY --> MEMORY["Persist campaigns, recipients, blockers, and events"]
    MEMORY --> ESCALATE["Surface only owner decisions and safety needs"]
    ESCALATE --> NEXT["Wait for decision or next cadence"]
    NEXT --> TRIGGER
```

## Where agency lives

Agency is distributed across deterministic components rather than delegated wholesale to Gemini:

| Capability | Implementation | Why it matters |
|---|---|---|
| Standing objective | Runtime and campaign policy | The system has a continuing purpose beyond one user prompt. |
| Initiative | `launchd`, watched inbox, `/api/run-proactive` | A cycle can begin without a campaign-specific instruction. |
| Perception | CSV import and historical appointment facts | The agent observes the latest business state. |
| Memory | SQLite run, snapshot, campaign, recipient, and event tables | It can compare the present with prior completed cycles. |
| Reasoning | Cohort SQL, change detection, opportunity scoring, and portfolio selection | It chooses what deserves attention using explainable rules. |
| Tool use | Importer, SQL, persistence, Vertex API, and local HTTP API | It performs multi-step work across specialized tools. |
| Action | Draft creation, readiness calculation, inbox publication, and durable decisions | It changes its own operational state and produces reviewable work. |
| Feedback | Owner decisions and later source snapshots | Decisions and observed customer behavior can inform subsequent cycles. |
| Restraint | Guardrails and delivery suppression | It stops at authority and safety boundaries instead of maximizing autonomy. |

## What “proactive” means here

Proactivity has four concrete parts:

1. **Triggering:** a scheduled job or explicit proactive endpoint reads the watched exports even when the dashboard is closed.
2. **Change awareness:** the runtime compares the new snapshot with the previous completed snapshot and records whether cohorts materially moved.
3. **Selective initiative:** the agent ranks all eligible cohort-service groups, selects a small diverse portfolio, and avoids filling the owner’s queue with every possible action.
4. **Attention routing:** it publishes an inbox containing only decisions, safety blockers, and monitoring conclusions such as “no material movement.”

Proactive does not mean uncontrolled. The agent may prepare work in advance, but it may not invent policy or send externally.

## How proactivity currently uses Gemini

Gemini is used **inside** the proactive cycle, but Gemini does not cause the cycle to be proactive.

The scheduler, source watcher, change detection, opportunity ranking, and portfolio selection are deterministic. Once the agent has selected an opportunity and fixed its campaign envelope, it automatically invokes Vertex AI Gemini to improve the wording before placing the draft in the approval queue.

```mermaid
flowchart LR
    PROACTIVE["Deterministic proactive loop"] --> CHOICE["Selected opportunity"]
    CHOICE --> FIXED["Fixed cohort + objective + offer + channel"]
    FIXED --> GEMINI["Gemini refines message only"]
    GEMINI --> GUARD["Deterministic validation"]
    GUARD --> QUEUE["Owner approval queue"]
```

Gemini receives:

- aggregate cohort counts;
- aggregate service mix;
- the chosen cohort and objective;
- the fixed offer and WhatsApp channel;
- the deterministic fallback draft.

Gemini does not receive:

- names, customer IDs, phone numbers, or email addresses;
- raw appointment rows;
- authority to choose recipients;
- authority to change the offer or channel;
- delivery credentials or a send tool.

Its response must preserve the fixed cohort, objective, offer, and channel; use `{{first_name}}` exactly once; stay within 280 characters; include a WhatsApp reply instruction; and avoid unsupported claims, numeric offers, booking links, and extra merge fields. If validation fails or Vertex is unavailable, the deterministic fallback remains usable.

The owner can later request **Refine with Gemini** for one pending campaign. That is a manual re-run of the same bounded wording step, not a broader planning action.

## Deterministic decision policy

Customer eligibility is calculated before Gemini is called:

1. One visit and at least 14 days since visit → `One-time customer`
2. At least 1.35× beyond personal service cadence → `At risk`
3. At least 0.85× beyond cadence → `Service-cycle due`
4. Top-spend quintile and at least three visits → `VIP regular`
5. At least four visits → `Loyal regular`
6. Otherwise → `Growing customer`

The order is intentional: immediate retention signals take precedence over loyalty labels. Opportunities are then grouped by cohort, normalized service family, and offer type. Their ranking combines analytical audience, planning value, urgency, confidence, and risk. The portfolio selects up to three distinct useful actions where possible.

## Memory, idempotency, and time

The agent’s memory is not the Gemini conversation. It is the SQLite history:

- source hashes identify the observed world state;
- `POLICY_VERSION` identifies the reasoning rules;
- run records preserve trigger, lifecycle, outcome, and error state;
- cohort snapshots enable change comparison;
- campaigns and recipient fingerprints prevent duplicate pending work;
- agent events explain what happened and why;
- stale-after timestamps prevent old drafts from remaining actionable indefinitely.

Re-running identical sources under the same policy returns the existing completed run. A changed export or deliberate policy-version change creates a new evaluation. This makes repeated proactive checks safe rather than duplicative.

## Human authority and safety boundary

| Decision | Authority |
|---|---|
| Normalize facts and calculate features | Deterministic runtime |
| Assign cohorts and rank opportunities | Deterministic policy |
| Fix objective, offer, expiry, channel, and success metric | Deterministic policy |
| Refine draft wording | Gemini within a validated schema |
| Determine consent and channel readiness | Deterministic delivery policy |
| Edit, approve, or reject a draft | Salon owner |
| Send an external message | Not implemented |

Approval is necessary but not sufficient for delivery. The current CRM source lacks marketing-consent and channel-preference fields, so every analytical recipient is stored with a suppression reason. This is a core agent property: it can identify what it wants to do while recognizing that it lacks permission to do it.

## Current autonomy level

The prototype is a **bounded, human-in-the-loop operational agent**:

- autonomous observation, analysis, prioritization, drafting, and reporting;
- human-controlled editing and campaign disposition;
- policy-controlled recipient readiness;
- no autonomous external execution.

It is more agentic than a dashboard because it maintains a goal-directed loop and produces work without a page interaction. It is less autonomous than a production marketing agent because it intentionally stops before delivery and does not yet ingest campaign outcomes as a closed-loop reward signal.

## What would complete the feedback loop

A production increment would ingest booking and revenue outcomes attributed to approved campaigns, compare expected with realized results, update fatigue and frequency state, and use that evidence to adjust deterministic ranking weights. Gemini could summarize those outcomes or generate wording variants, but eligibility, policy, and optimization constraints should remain locally testable and auditable.
