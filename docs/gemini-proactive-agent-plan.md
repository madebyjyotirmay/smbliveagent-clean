# Gemini-proactive growth agent — implementation plan

## Product correction

The current runtime is proactive, but Gemini is not yet a proactive planner. Deterministic code selects the opportunities and fixes the portfolio; Gemini mainly rewrites each message. That is useful, but it does not satisfy the intended product.

The target is a **Gemini-led, policy-bounded growth planner**. On each material business event, Gemini should investigate the state through read-only tools, form hypotheses, choose or defer initiatives, explain trade-offs, request missing information, and maintain a multi-step plan. Deterministic code must continue to own facts, eligibility, offers, consent, financial limits, persistence, and external execution.

The target model is **Gemini 3.5 Flash** (`gemini-3.5-flash`) through **Google Gen AI SDK 2.x** in Vertex AI mode. Planning turns use medium thinking by default; the runtime may raise this to high for weekly portfolio planning and lower it for bounded message refinement.

## Target responsibility split

| Responsibility | Target owner |
|---|---|
| Scheduling and event detection | Deterministic runtime |
| Facts, metrics, cohort membership, and data quality | Deterministic tools |
| Decide what questions to investigate | Gemini planner |
| Form growth hypotheses | Gemini planner |
| Choose, sequence, defer, or reject opportunities | Gemini planner within policy |
| Propose experiments and success criteria | Gemini planner within policy |
| Audience eligibility, consent, frequency, and margin | Deterministic policy |
| Offer envelope and maximum commercial exposure | Deterministic policy |
| Campaign wording | Gemini planner/writer within envelope |
| Validate and persist a plan | Deterministic runtime |
| Approve consequential actions | Owner |
| Send externally | Not implemented |

## Target agent loop

```mermaid
flowchart TD
    EVENT["Scheduled, source, decision, or outcome event"] --> GATE["Deterministic material-change gate"]
    GATE --> BRIEF["Build sanitized business brief"]
    BRIEF --> PLAN["Gemini sets investigation plan"]
    PLAN --> TOOLS{"Gemini needs evidence?"}
    TOOLS -- Yes --> READ["Execute allow-listed read tool"]
    READ --> PLAN
    TOOLS -- No --> PROPOSE["Gemini returns structured growth plan"]
    PROPOSE --> CRITIC["Gemini policy-aware critique"]
    CRITIC --> VALIDATE["Deterministic validation and simulation"]
    VALIDATE -->|Invalid| REPAIR["Return violations for one repair turn"]
    REPAIR --> VALIDATE
    VALIDATE -->|Valid| MATERIALIZE["Persist plan, questions, and campaign drafts"]
    MATERIALIZE --> OWNER["Owner decides or supplies missing information"]
    OWNER --> MEMORY["Record feedback and later outcomes"]
    MEMORY --> EVENT
```

## What Gemini should proactively think about

Gemini should be responsible for these planning judgments:

1. What materially changed since the last accepted plan?
2. Which business goal is currently most constrained: retention, second visit, rebooking, value, or referrals?
3. Which aggregate evidence is still needed before choosing an action?
4. Which opportunities compete for the same customers or salon capacity?
5. Should the agent act, monitor, ask the owner a question, or deliberately do nothing?
6. What are the strongest hypotheses behind the proposed actions?
7. What metric and observation window would falsify each hypothesis?
8. What should happen first, and what should wait until a dependency is resolved?
9. What did previous owner edits, rejections, and observed outcomes imply for this plan?

This gives Gemini real planning authority while keeping commercial and customer-level authority outside the model.

## Read-only planning tools

Gemini should choose among a small, typed tool set. Application code executes the calls and returns aggregate, sanitized results.

| Tool | Purpose | Important limits |
|---|---|---|
| `get_business_snapshot` | Revenue, visit, cohort, service, and capacity overview for a period. | Aggregates only. |
| `compare_business_periods` | Explain material changes between two completed snapshots. | Minimum group size enforced. |
| `list_growth_opportunities` | Retrieve policy-eligible cohort-service opportunities. | No customer identities. |
| `inspect_opportunity` | Retrieve cadence, value distribution, confidence, overlap, and risks for one opportunity. | Bounded to an existing opportunity ID. |
| `get_campaign_history` | Retrieve prior decisions, wording edits, and outcome aggregates. | No raw messages from customers. |
| `sample_customer_behavior_profiles` | Inspect bounded behavioral variation inside an existing opportunity. | Temporary salted profile references, banded values, minimum group size, maximum 30 rows, and no identity or recipient access. |
| `get_service_economics` | Retrieve configured price, margin class, capacity, and allowed offer families. | Missing facts are explicit, never inferred. |
| `get_contact_pressure` | Retrieve recent campaign exposure and overlap aggregates. | Recipient decisions remain deterministic. |
| `get_owner_preferences` | Retrieve saved strategic priorities and rejected patterns. | Owner-authored facts only. |
| `simulate_portfolio` | Calculate overlap, expected planning value, capacity pressure, and policy violations for a proposed set. | Simulation does not persist or approve. |
| `request_missing_business_input` | Create an owner question when a necessary policy fact is absent. | No guessing a value. |

No generic SQL, filesystem, HTTP, delivery, or arbitrary code-execution tool should be exposed to the planner.

## Structured planning contract

Gemini's terminal response should be a versioned `GrowthPlan`, not a list of message drafts:

```json
{
  "plan_version": "growth-plan-v1",
  "executive_summary": "string",
  "observations": [
    {"claim": "string", "evidence_refs": ["tool-result-id"], "confidence": "low|medium|high"}
  ],
  "hypotheses": [
    {"id": "H1", "statement": "string", "evidence_for": [], "evidence_against": [], "test": "string"}
  ],
  "decision": "act|monitor|ask_owner|no_action",
  "initiatives": [
    {
      "rank": 1,
      "opportunity_id": 123,
      "objective": "string",
      "offer_id": "policy-owned-id",
      "dependencies": [],
      "rationale": "string",
      "success_metric": "string",
      "observation_days": 14,
      "stop_conditions": [],
      "principal_risks": [],
      "message_template": "string"
    }
  ],
  "rejected_opportunities": [
    {"opportunity_id": 456, "reason": "string"}
  ],
  "owner_questions": [],
  "next_review_trigger": {"type": "date|data_change|outcome", "value": "string"}
}
```

Every observation must cite a tool-result ID. Every initiative must reference a precomputed opportunity and policy-owned offer ID. The model may choose `monitor`, `ask_owner`, or `no_action`; forced campaign creation would be performative rather than intelligent.

## Planning prompt

The planner instruction should express a mission and decision process rather than ask for campaign copy:

```text
You are the salon's Growth Planning Agent.

Your job is to decide what the business should investigate and propose next to improve durable customer value while protecting trust, margin, and operational capacity.

Inspect evidence using only the supplied tools. Do not assume missing facts. Distinguish observations from hypotheses. Consider recent plans, owner feedback, customer contact pressure, capacity, and competing opportunities. You may act, monitor, ask the owner for a missing business input, or recommend no action.

For proposed initiatives, use only opportunity IDs and offer IDs returned by tools. Never choose individual recipients, change consent, exceed commercial limits, or send anything. Produce a GrowthPlan only after you have enough evidence.
```

## Trigger and re-planning policy

Gemini should not be invoked merely because a timer fired. The deterministic runtime should first establish whether planning work is warranted.

| Event | Gemini behavior |
|---|---|
| New complete CRM snapshot with material change | Full investigate-and-plan loop. |
| Monday portfolio review | Full loop even when changes are modest, with prior plan and owner feedback. |
| Identical source and policy version | No model call; recall the existing plan. |
| Owner rejects or materially edits an initiative | Short re-plan using the feedback event. |
| Required margin/capacity/consent configuration added | Resume blocked plan dependencies. |
| Campaign outcome window closes | Reflection loop, then re-plan if evidence changes the strategy. |
| No material movement and no due review | Record monitoring event without calling Gemini. |

This makes the model proactive when there is a reason to think, rather than expensive background narration.

## Planner, critic, and validator

Use three distinct layers:

1. **Gemini planner:** investigates and proposes the strategy.
2. **Gemini critic:** receives the proposed plan plus a compact policy summary and looks for weak evidence, audience conflicts, repetitive tactics, missing counter-evidence, and overconfident claims. It cannot approve or execute.
3. **Deterministic validator:** enforces schema, allowed IDs, portfolio size, consent, frequency, overlap, offer, margin, expiry, message, staleness, and action permissions.

Only the validator can materialize campaigns. Permit at most one model repair turn after validation errors. A second failure produces a recorded blocked plan and owner-visible explanation, not a silent fallback that disguises the problem.

## Durable planning memory

Add these records instead of treating the generated text as memory:

| Record | Purpose |
|---|---|
| `growth_plans` | Plan version, trigger, model version, decision, summary, status, next review, and token/tool budget. |
| `planning_tool_calls` | Tool name, sanitized arguments, result fingerprint, timing, and result reference. |
| `plan_observations` | Evidence-backed claims and confidence. |
| `plan_hypotheses` | Hypothesis, test, state, and later result. |
| `plan_initiatives` | Ranked actions, dependencies, success metric, stop conditions, and linked campaigns. |
| `plan_feedback` | Owner approval, edits, rejection reasons, and requested changes. |
| `initiative_outcomes` | Bookings, revenue, redemptions, cost, observation window, and confidence. |

The next planning run should receive a compact retrieval of relevant memory, not the entire historical transcript.

## Safety and autonomy budget

Each planning run should have explicit limits:

- maximum six read-only tool rounds;
- maximum three initiatives;
- maximum one repair turn;
- maximum planning context size and model cost;
- no customer-level identifiers in tool results;
- no write tool except validated plan publication;
- no external delivery tool;
- no initiative when required economics or consent policy is unknown;
- all tool calls, model responses, validation results, and fallbacks recorded.

## Owner experience changes

The dashboard should show an **Agent Plan** above the campaign queue:

- what changed;
- what Gemini investigated;
- current hypotheses and confidence;
- recommended sequence and dependencies;
- why alternatives were rejected;
- questions blocking a better plan;
- next review trigger;
- campaign drafts produced from accepted initiatives.

The owner should approve an initiative separately from approving its wording. This distinguishes strategic consent from copy editing.

## Implementation phases

### Phase 1 — Evidence and planning memory

- Add the planning tables and stable tool-result IDs.
- Extract aggregate read APIs from the current ranking and history queries.
- Add material-change gating and run budgets.
- Keep current deterministic campaigns as the fallback path.

**Exit criterion:** a complete sanitized planning brief and tool trace can be generated without calling Gemini.

### Phase 2 — Gemini investigation loop

- Implement Google Gen AI SDK function declarations for the read-only planning tools using a Vertex AI client.
- Add a capped chat-session `AUTO` function-calling loop and preserve required thought signatures and function-call IDs.
- Require the versioned `GrowthPlan` structured output.
- Persist tool calls, observations, hypotheses, rejected alternatives, and owner questions.

**Exit criterion:** Gemini can choose which evidence to inspect and can validly return `act`, `monitor`, `ask_owner`, or `no_action`.

### Phase 3 — Critique, validation, and materialization

- Add the critic pass and one repair turn.
- Implement portfolio simulation, overlap checks, dependencies, and stop conditions.
- Convert validated initiatives into the existing campaign approval records.
- Keep recipient calculation and all delivery policy deterministic.

**Exit criterion:** no model output can bypass an offer, audience, consent, overlap, or campaign guardrail.

### Phase 4 — Owner planning interface

- Add the Agent Plan view and evidence drawer.
- Add owner answers, initiative approval/defer/reject, and explicit rationale capture.
- Re-plan on material owner feedback without rerunning unchanged analytics.

**Exit criterion:** the owner can understand what Gemini investigated, why it chose the plan, and what remains uncertain.

### Phase 5 — Outcome reflection

- Ingest attributed campaign outcomes and observation windows.
- Resolve hypotheses as supported, unsupported, or inconclusive.
- Ask Gemini to reflect on aggregate outcomes before the next plan.
- Keep ranking-weight changes proposed and versioned; do not let the model silently rewrite policy.

**Exit criterion:** later plans visibly use prior outcomes and owner feedback, with evidence links.

## Acceptance scenarios

1. A service-cycle cohort grows sharply. Gemini inspects service mix, capacity, contact pressure, and prior campaigns before proposing an initiative.
2. A large win-back audience has unknown margin. Gemini asks the owner for economics or chooses a non-cash policy-approved path; it does not invent a discount.
3. Two attractive initiatives overlap heavily. Gemini uses portfolio simulation and sequences or rejects one.
4. Nothing material changes. The agent records a monitoring decision rather than manufacturing campaigns.
5. The owner rejects discount-led messaging twice. The next plan cites that preference and proposes a value-add or asks for direction.
6. Vertex fails mid-loop. The run records the failure and retains the last valid plan; it does not duplicate campaigns.
7. Gemini proposes an unknown opportunity or offer ID. Validation blocks materialization and permits one repair turn.
8. Outcomes show weak response after the observation window. Gemini marks the hypothesis unsupported and recommends a bounded next experiment.

## Recommended first implementation slice

Build Phases 1 and 2 together for one planning event: the Monday portfolio review. The implemented allow-list contains the original five aggregate tools—business snapshot, period comparison, opportunity list, opportunity inspection, and campaign history—plus a bounded pseudonymous customer-behavior sampler approved after the initial design. Allow the four terminal decisions `act`, `monitor`, `ask_owner`, and `no_action`.

Do not begin with autonomous execution or dozens of tools. The meaningful leap is letting Gemini decide **what to investigate and what plan to propose**, then making that reasoning observable and testable.

## Vertex implementation basis

Gemini 3.5 Flash and the Google Gen AI SDK support function calling, where the model selects declared tools and the application executes them, as well as schema-constrained JSON responses. Those capabilities match the proposed investigation loop and `GrowthPlan` contract:

- [Vertex AI function calling](https://cloud.google.com/vertex-ai/generative-ai/docs/multimodal/function-calling)
- [Controlled JSON generation](https://cloud.google.com/vertex-ai/generative-ai/docs/samples/generativeaionvertexai-gemini-controlled-generation-response-schema-2)
- [Google Gen AI Python SDK](https://googleapis.github.io/python-genai/)
- [Gemini 3.5 Flash migration guidance](https://ai.google.dev/gemini-api/docs/whats-new-gemini-3.5)
