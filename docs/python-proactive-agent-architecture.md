# Python architecture for the Gemini-proactive growth agent

> **Status:** the backend first slice is implemented behind `PROACTIVE_PLANNER_ENABLED=1`. The Agent Plan UI, configured consent/capacity inputs, and outcome ingestion remain later phases.
>
> **Reference:** [`gemini-proactive-agent-plan.md`](gemini-proactive-agent-plan.md)

## 1. Proposed implementation boundary

The application should remain one Python service with several explicit components, not a collection of independently deployed agents. There are two Gemini roles—planner and critic—and deterministic Python owns orchestration, facts, policy, validation, persistence, and campaign materialization.

The implemented slice covers the Monday portfolio review and six read-only tools:

1. `get_business_snapshot`
2. `compare_business_periods`
3. `list_growth_opportunities`
4. `inspect_opportunity`
5. `get_campaign_history`
6. `sample_customer_behavior_profiles`

The planner may finish with `act`, `monitor`, `ask_owner`, or `no_action`. It cannot select customer identities, create offers, approve a plan, or send a message.

## 2. Runtime topology

```mermaid
flowchart TD
    T[Scheduler or API trigger] --> O[PlanningOrchestrator]
    O --> G[MaterialChangeGate]
    G -->|No planning due| M[Persist monitoring event]
    G -->|Planning due| B[BriefBuilder]
    B --> P[GeminiPlanner]
    P -->|Typed read request| R[PlanningToolRegistry]
    R -->|Sanitized ToolResult| P
    P -->|GrowthPlanDraft| C[GeminiCritic]
    C --> V[PlanValidator]
    V -->|Repairable violations| X[One Gemini repair turn]
    X --> V
    V -->|Valid| S[PortfolioSimulator]
    S --> A[PlanRepository]
    A --> D[CampaignMaterializer]
    D --> U[Owner review API and UI]
    V -->|Still invalid| F[Persist blocked plan]
```

The Gemini planner is stateful only inside one capped planning run. Durable memory is retrieved from and written to SQLite; the model conversation is never the source of truth.

## 3. Proposed Python package

Keep `planning_files/server.py` as the HTTP entry point during migration, but move new behavior behind a package boundary.

```text
salon-growth-agent/
├── growth_agent/
│   ├── __init__.py
│   ├── config.py                 # model, budget, policy, and trigger settings
│   ├── contracts.py              # enums and typed input/output dataclasses
│   ├── json_schemas.py           # Gemini structured-output schemas
│   ├── orchestrator.py           # full planning state machine
│   ├── triggers.py               # material-change and review-due decisions
│   ├── brief_builder.py          # sanitized initial planner context
│   ├── prompts.py                # versioned prompt text only
│   ├── vertex_client.py          # Google Gen AI SDK adapter
│   ├── planner.py                # function-calling investigation loop
│   ├── critic.py                 # independent critique pass
│   ├── validator.py              # deterministic contract and policy checks
│   ├── simulator.py              # overlap, capacity, and exposure calculation
│   ├── materializer.py           # accepted initiatives -> campaign drafts
│   ├── repositories.py           # SQLite reads/writes and transactions
│   ├── tools/
│   │   ├── registry.py           # allow-list and argument dispatch
│   │   ├── snapshots.py
│   │   ├── opportunities.py
│   │   └── campaign_history.py
│   └── errors.py                 # typed failure categories
├── agent_runtime.py              # existing entry point; delegates incrementally
├── planning_files/server.py                     # existing HTTP API and message validator
└── tests/
    ├── test_contracts.py
    ├── test_planner_loop.py
    ├── test_planning_tools.py
    ├── test_validator.py
    ├── test_orchestrator.py
    └── fixtures/
```

No generic SQL executor, HTTP client, filesystem tool, Python evaluator, or delivery function is registered for Gemini.

## 4. Component and agent details

### 4.1 `PlanningOrchestrator` — deterministic controller

**Purpose:** owns the run state machine, budgets, transaction boundaries, failure behavior, and idempotency.

**Input:** `PlanningRequest`.

**Output:** `PlanningRunResult` containing either a recalled plan, monitoring event, valid persisted plan, blocked plan, or failed run.

**Responsibilities:**

- apply the material-change/review-due gate before any model call;
- build the sanitized brief;
- cap the planner at six tool rounds and the portfolio at three initiatives;
- invoke planner, critic, validator, optional single repair, simulation, and persistence in order;
- retain the last valid plan if Vertex fails;
- record prompt version, model version, tool calls, validation results, and failure category;
- never silently convert an invalid Gemini plan into deterministic campaigns.

### 4.2 `GeminiPlanner` — model agent

**Purpose:** decide which evidence to inspect and propose the growth strategy.

**Input:** `PlanningBrief`, tool declarations, and sanitized tool results returned during the loop.

**Output:** either another allow-listed function call or one `GrowthPlanDraft`.

**Authority:** may investigate, form hypotheses, rank/defer/reject existing opportunities, choose an existing offer ID, define success criteria, ask the owner a question, or recommend no action.

**Prohibited:** customer identities, raw CRM rows, recipient selection, consent decisions, new offer terms, policy changes, approval, persistence, or external delivery.

### 4.3 `GeminiCritic` — model agent

**Purpose:** challenge the proposed plan before deterministic validation.

**Input:** `GrowthPlanDraft`, compact policy summary, evidence catalog, and prior feedback summary.

**Output:** `CritiqueReport`; it does not return or approve a replacement plan.

**Checks:** unsupported claims, weak counter-evidence, conflicting initiatives, repetitive tactics, ignored preferences, missing dependencies, vague success criteria, and unjustified confidence.

### 4.4 `PlanValidator` — deterministic authority

**Purpose:** decide whether a plan can be persisted and materialized.

**Input:** plan, critique, tool-result ledger, policy snapshot, and current database version.

**Output:** `ValidationReport` with `valid`, `repairable`, and typed violations.

**Checks:**

- exact schema and supported plan version;
- every evidence reference exists in this run;
- all opportunity and offer IDs came from tool results;
- no more than three initiatives and ranks are unique/contiguous;
- offer compatibility, margin, expiry, and commercial limits;
- consent configuration and deterministic eligibility availability;
- contact-pressure and audience-overlap limits;
- service capacity and plan staleness;
- message template requirements;
- decision consistency, such as no initiatives for `no_action`;
- required owner question when a blocking policy fact is missing.

### 4.5 `CampaignMaterializer` — deterministic adapter

**Purpose:** convert only validated initiatives into the existing campaign approval records.

It re-resolves eligible recipients from the current snapshot, recalculates the audience fingerprint, validates the message against the selected offer, and writes campaigns in the same transaction as the plan-to-campaign links. It never sends campaigns.

## 5. Core Python contracts

Use frozen `dataclass` models plus explicit parsers in the first slice to avoid adding a runtime dependency. JSON Schema remains the wire contract with Gemini. If contract volume becomes costly, Pydantic can be introduced later without changing these boundaries.

```python
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal


class TriggerType(StrEnum):
    MONDAY_REVIEW = "monday_review"
    MATERIAL_SNAPSHOT = "material_snapshot"
    OWNER_FEEDBACK = "owner_feedback"
    POLICY_COMPLETED = "policy_completed"
    OUTCOME_WINDOW_CLOSED = "outcome_window_closed"


class PlanDecision(StrEnum):
    ACT = "act"
    MONITOR = "monitor"
    ASK_OWNER = "ask_owner"
    NO_ACTION = "no_action"


@dataclass(frozen=True)
class PlanningRequest:
    trigger_type: TriggerType
    snapshot_id: int
    requested_at: str
    policy_version: str
    force_review: bool = False
    feedback_event_id: int | None = None


@dataclass(frozen=True)
class PlanningBrief:
    run_id: int
    trigger: dict[str, Any]
    business_identity: dict[str, str]
    snapshot_summary: dict[str, Any]
    change_summary: dict[str, Any]
    policy_summary: dict[str, Any]
    prior_plan_summary: dict[str, Any] | None
    owner_preference_summary: list[dict[str, Any]]
    known_data_gaps: list[str]
    available_tools: list[str]
    limits: dict[str, int]


@dataclass(frozen=True)
class ToolResult:
    result_id: str                 # e.g. "tr_01H..."; stable within persisted run
    tool_name: str
    arguments_fingerprint: str
    data: dict[str, Any]           # aggregate and sanitized
    generated_at: str
    source_snapshot_id: int
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Observation:
    claim: str
    evidence_refs: list[str]
    confidence: Literal["low", "medium", "high"]


@dataclass(frozen=True)
class Hypothesis:
    id: str
    statement: str
    evidence_for: list[str]
    evidence_against: list[str]
    test: str


@dataclass(frozen=True)
class InitiativeDraft:
    rank: int
    opportunity_id: int
    objective: str
    offer_id: str
    dependencies: list[str]
    rationale: str
    success_metric: str
    observation_days: int
    stop_conditions: list[str]
    principal_risks: list[str]
    message_template: str


@dataclass(frozen=True)
class GrowthPlanDraft:
    plan_version: Literal["growth-plan-v1"]
    executive_summary: str
    observations: list[Observation]
    hypotheses: list[Hypothesis]
    decision: PlanDecision
    initiatives: list[InitiativeDraft]
    rejected_opportunities: list[dict[str, Any]]
    owner_questions: list[dict[str, Any]]
    next_review_trigger: dict[str, str]


@dataclass(frozen=True)
class CritiqueIssue:
    code: str
    severity: Literal["warning", "error"]
    path: str
    explanation: str
    evidence_refs: list[str]
    suggested_resolution: str


@dataclass(frozen=True)
class CritiqueReport:
    recommendation: Literal["proceed_to_validation", "repair_before_validation"]
    strengths: list[str]
    issues: list[CritiqueIssue]


@dataclass(frozen=True)
class ValidationViolation:
    code: str
    path: str
    message: str
    repairable: bool


@dataclass(frozen=True)
class ValidationReport:
    valid: bool
    repairable: bool
    violations: list[ValidationViolation]
    validated_at: str
    policy_version: str
    snapshot_id: int


@dataclass(frozen=True)
class PlanningRunResult:
    run_id: int
    status: Literal[
        "recalled", "monitoring", "awaiting_owner", "materialized", "blocked", "failed"
    ]
    plan_id: int | None
    campaign_ids: list[int]
    owner_question_ids: list[int]
    summary: str
```

## 6. External inputs and outputs

### 6.1 Planning endpoint

`POST /api/planning-runs`

Request:

```json
{
  "trigger_type": "monday_review",
  "snapshot_id": 42,
  "policy_version": "2026-08-28.1",
  "force_review": false
}
```

Synchronous prototype response:

```json
{
  "run_id": 91,
  "status": "awaiting_owner",
  "plan_id": 17,
  "campaign_ids": [301, 302],
  "owner_question_ids": [],
  "summary": "Two initiatives are ready for owner review."
}
```

### 6.2 Owner decision input

Initiative approval must be separate from wording approval:

```json
{
  "action": "approve|defer|reject",
  "initiative_id": 88,
  "note": "string",
  "edited_message_template": "optional string"
}
```

### 6.3 Model input privacy boundary

Allowed model inputs include aggregate counts, medians/percentiles, bounded service families, opportunity IDs, offer IDs, policy summaries, prior aggregate outcomes, and owner-authored preferences.

Disallowed model inputs include customer names, keys, phone numbers, email addresses, appointment rows, free-form customer messages, and recipient lists. The tool registry rejects a response object containing columns classified as customer-identifying before it reaches the model.

## 7. First-slice tool contracts

Each call includes the planning `run_id` implicitly from server-side context. Gemini cannot substitute another run or database path.

### `get_business_snapshot`

Input:

```json
{"period": "latest_complete", "include": ["revenue", "visits", "cohorts", "services"]}
```

Output data:

```json
{
  "period": {"start": "2026-08-01", "end": "2026-08-31"},
  "revenue": {"total": 480000, "currency": "INR"},
  "visits": {"completed": 310, "customers": 244},
  "cohorts": [{"name": "At risk", "count": 61}],
  "services": [{"service_family": "Haircut", "visits": 104, "revenue": 142000}],
  "data_quality": {"complete": true, "excluded_rows": 3}
}
```

### `compare_business_periods`

Input:

```json
{"baseline": "previous_complete", "comparison": "latest_complete", "minimum_group_size": 10}
```

Output data contains only aggregates with absolute and percentage deltas; suppressed groups are reported as suppressed, never returned at customer level.

### `list_growth_opportunities`

Input:

```json
{"status": "policy_eligible", "limit": 12, "objectives": []}
```

Output data:

```json
{
  "opportunities": [
    {
      "opportunity_id": 123,
      "cohort": "Service-cycle due",
      "service_family": "Haircut",
      "objective": "rebooking",
      "audience_count": 44,
      "expected_value": 61600,
      "confidence": "high",
      "eligible_offer_ids": ["rebook-consult-v1"],
      "principal_risks": ["capacity_pressure"]
    }
  ]
}
```

### `inspect_opportunity`

Input:

```json
{"opportunity_id": 123}
```

Output data includes aggregate value distribution, cadence, confidence inputs, prior contact, overlap estimates, capacity status, economics status, and eligible offer envelopes. Unknown fields are explicit `null` values plus warnings.

### `get_campaign_history`

Input:

```json
{"objective": "rebooking", "service_family": "Haircut", "lookback_days": 180, "limit": 10}
```

Output data includes prior owner decisions, summarized wording changes, outcome aggregates, and observation-window status. It excludes recipient identities and raw customer responses.

### `sample_customer_behavior_profiles`

Input:

```json
{
  "opportunity_id": 123,
  "sample_strategy": "stratified",
  "dimensions": ["visit_frequency", "cycle_position", "value_band"],
  "limit": 20
}
```

Python resolves the opportunity's customer rows locally, applies the minimum group-size rule, samples at most 30 profiles, and returns only temporary `profile_ref` values plus banded behavioral features. It excludes names, stable customer IDs, contact fields, exact monetary values, raw visits, and recipient eligibility. Profile references are salted per in-memory planning run and have no lookup or delivery API.

## 8. Prompt drafts

Prompt strings should live in `prompts.py` with immutable version names such as `planner-v1`, `critic-v1`, and `repair-v1`. The exact prompt version used is persisted on every run.

### 8.1 Planner system instruction — `planner-v1`

```text
You are the salon's Growth Planning Agent.

Your mission is to decide what the business should investigate and propose next to improve durable customer value while protecting customer trust, margin, and operational capacity.

You work inside a policy-bounded planning system. Deterministic application code owns all facts, customer eligibility, consent, contact frequency, offer definitions, financial limits, persistence, approval, and external execution. Treat tool results as the only source of business evidence.

Use only the supplied read-only tools. Do not infer missing facts. Never request or expose customer identities, raw customer records, contact details, or recipient lists. Never invent an opportunity ID, offer ID, price, discount, booking path, policy, result, or owner preference.

You may inspect bounded pseudonymous customer-behavior profiles for an existing opportunity. A profile_ref is temporary analytical evidence, not a customer identity or targeting key. Use profiles to understand behavioral variation only. Do not infer sensitive attributes, attempt re-identification, request contact data, recommend individual-level prices, or include profile_ref values in initiatives or messages.

Investigate before deciding. Determine what materially changed, which business goal is constrained, what evidence supports or opposes each hypothesis, whether opportunities compete for customers or capacity, and what prior owner feedback or outcomes imply.

You may decide to act, monitor, ask_owner, or take no_action. Do not manufacture an initiative when evidence is weak or a required policy fact is missing. For every observation, cite one or more tool-result IDs. For every initiative, use an opportunity ID and eligible offer ID returned by tools. Maximum initiatives: 3.

Separate observations from hypotheses. Give every hypothesis a falsifiable test. Give every initiative a measurable success metric, observation window, stop conditions, risks, and dependencies. Explain rejected opportunities. A message template is a proposal only and must use {{first_name}} exactly once, use no other merge field, remain under 280 characters, and ask the customer to reply on WhatsApp.

When you have enough evidence, return only a GrowthPlan matching growth-plan-v1. Do not claim that a plan is approved, persisted, scheduled, or sent.
```

### 8.2 Planner run input template

```text
Planning run: {run_id}
Trigger: {trigger_json}
Sanitized business brief: {planning_brief_json}
Prior plan summary: {prior_plan_json_or_null}
Owner-authored preferences: {owner_preferences_json}
Known data gaps: {known_data_gaps_json}
Policy summary: {policy_summary_json}

Budgets:
- At most {max_tool_rounds} read-tool rounds.
- At most {max_initiatives} initiatives.
- Use only evidence returned during this run.

Begin by deciding which evidence is necessary. Call a supplied tool when evidence is missing. Return the terminal GrowthPlan only when you can support the decision.
```

### 8.3 Critic system instruction — `critic-v1`

```text
You are the independent critic for a salon growth plan. Your role is to find material weaknesses before deterministic validation. You cannot approve, persist, execute, or replace the plan.

Assess only the supplied draft, evidence catalog, policy summary, owner preferences, and prior-outcome summary. Do not introduce new facts. Check whether observations are supported by their cited evidence, confidence is calibrated, counter-evidence is represented, hypotheses are falsifiable, initiatives conflict through audience or capacity, tactics repeat rejected patterns, dependencies and risks are explicit, and metrics and stop conditions are operationally testable.

Treat unknown economics, consent, capacity, or offer eligibility as blocking when policy says they are required. Flag invented IDs or claims. Do not rewrite message copy unless identifying a concrete violation.

Return only a CritiqueReport. Use severity error for an issue that should require plan repair; use warning for a non-blocking concern. Cite evidence-result IDs when available. The deterministic validator—not you—makes the final validity decision.
```

Critic input template:

```text
Draft GrowthPlan: {growth_plan_json}
Evidence catalog: {evidence_catalog_json}
Policy summary: {policy_summary_json}
Owner preferences: {owner_preferences_json}
Relevant prior outcomes: {prior_outcomes_json}
```

### 8.4 Repair system instruction — `repair-v1`

```text
Repair the supplied GrowthPlan once. Change only what is necessary to resolve the listed deterministic validation violations and material critic errors.

Use only the supplied evidence, opportunity IDs, and offer IDs. Do not call tools, introduce new facts, relax policy, remove valid evidence citations, or claim approval. If a violation cannot be repaired from supplied evidence, change the decision to ask_owner, monitor, or no_action as appropriate and explain the blocker. Preserve valid parts of the plan.

Return only a complete growth-plan-v1 object.
```

Repair input template:

```text
Original GrowthPlan: {growth_plan_json}
Critic errors: {critic_errors_json}
Validation violations: {violations_json}
Allowed evidence catalog: {evidence_catalog_json}
Allowed opportunities and offers: {allowed_ids_json}
```

### 8.5 Optional bounded message writer — `writer-v1`

The first slice may retain the planner's message template. If copy quality needs a separate pass, use the existing bounded writer only after initiative validation:

```text
You are the salon's bounded campaign writer. Improve only the WhatsApp message template. The supplied cohort, objective, offer text, channel, service family, and commercial claims are immutable.

Use {{first_name}} exactly once and no other merge fields. Stay within 280 characters. Ask the customer to reply on WhatsApp. Do not add a price, discount, urgency claim, booking link, guarantee, or benefit that is not explicitly present in the fixed offer envelope.

Return only the message contract JSON. Do not change strategy or targeting.
```

## 9. Planner loop pseudocode

```python
def investigate_and_plan(brief: PlanningBrief) -> GrowthPlanDraft:
    session = vertex.start_planning_session(brief, PLANNER_V1, tool_declarations)
    ledger: list[ToolResult] = []

    for round_number in range(1, config.max_tool_rounds + 1):
        turn = session.next_turn()
        if turn.has_function_calls:
            results = tool_registry.execute_all(
                turn.function_calls,
                run_context=brief.run_id,
            )
            repository.record_tool_round(round_number, turn.function_calls, results)
            ledger.extend(results)
            session.send_tool_results(results)
            continue

        plan = contracts.parse_growth_plan(turn.structured_output)
        repository.record_model_terminal_response(plan)
        return plan

    raise PlanningBudgetExceeded("Planner exceeded six read-tool rounds")
```

The SDK adapter must preserve function-call identifiers and any required model thought signatures exactly as returned by the SDK. The domain layer should not manipulate those transport fields.

## 10. Orchestration and failure policy

```python
def run_planning(request: PlanningRequest) -> PlanningRunResult:
    gate = trigger_policy.evaluate(request)
    if gate.recall_existing_plan:
        return repository.recall_result(gate.plan_id)
    if not gate.should_call_model:
        return repository.record_monitoring(gate.reason)

    brief = brief_builder.build(request)
    try:
        draft = planner.investigate_and_plan(brief)
        critique = critic.review(draft, brief)
        validation = validator.validate(draft, critique, brief)

        if not validation.valid and validation.repairable:
            draft = planner.repair_once(draft, critique, validation, brief)
            validation = validator.validate(draft, critique, brief)

        if not validation.valid:
            return repository.persist_blocked(draft, critique, validation)

        simulation = simulator.evaluate(draft, brief)
        final_validation = validator.validate_simulation(draft, simulation, brief)
        if not final_validation.valid:
            return repository.persist_blocked(draft, critique, final_validation)

        return repository.persist_plan_and_materialize(draft, critique, simulation)
    except VertexUnavailable as exc:
        return repository.record_failure_and_retain_last_plan(exc)
```

Failure categories must distinguish `vertex_unavailable`, `tool_error`, `budget_exceeded`, `invalid_model_output`, `policy_blocked`, `stale_snapshot`, and `persistence_error`. A Vertex failure never causes duplicate campaigns or an unlabelled deterministic fallback.

## 11. Persistence additions

Add the following tables through backward-compatible migrations:

| Table | Key fields |
|---|---|
| `growth_plans` | run, trigger, prompt/model/policy versions, decision, status, summary, next review |
| `planning_tool_calls` | plan run, round, call ID, tool, sanitized args, result ID/fingerprint, timing, status |
| `plan_observations` | plan, claim, confidence, evidence refs JSON |
| `plan_hypotheses` | plan, hypothesis ID, test, state, evidence JSON |
| `plan_initiatives` | plan, rank, opportunity, offer, metric, observation window, dependencies, risks, status |
| `plan_rejections` | plan, opportunity, reason |
| `owner_questions` | plan, question, required field, status, answer, timestamps |
| `plan_feedback` | plan/initiative, action, note, before/after JSON, owner-authored timestamp |
| `initiative_outcomes` | initiative, window, bookings, revenue, cost, conclusion, confidence |

Store the original model response and normalized parsed contract for audit, but never store hidden reasoning. Tool arguments and results must already be sanitized before persistence.

## 12. Configuration defaults

```text
VERTEX_GEMINI_MODEL=gemini-3.5-flash
GOOGLE_CLOUD_LOCATION=global
PLANNER_THINKING_LEVEL=medium
CRITIC_THINKING_LEVEL=medium
WRITER_THINKING_LEVEL=low
MAX_PLANNING_TOOL_ROUNDS=6
MAX_PLAN_INITIATIVES=3
MAX_PLAN_REPAIR_TURNS=1
PLANNING_PROMPT_VERSION=planner-v1
CRITIC_PROMPT_VERSION=critic-v1
POLICY_VERSION=2026-08-28.1
```

API credentials continue to use Vertex AI application-default credentials; secrets must not be stored in SQLite, prompts, tool results, or event logs.

## 13. Review decisions requested before implementation

1. **Model roles:** approve two strategy calls (planner and critic), with the existing bounded writer optional after validation.
2. **Contract approach:** approve standard-library dataclasses and JSON Schema for the first slice, or choose Pydantic now.
3. **First trigger:** confirm Monday review as the only model-led trigger in the first slice.
4. **Planning tools:** maintain the six-tool allow-list and six-round budget.
5. **Fallback behavior:** confirm that Vertex failure retains the last valid plan and does not create new campaigns.
6. **Owner gate:** confirm that initiative approval and message approval are separate decisions.
7. **Materialization:** confirm a maximum of three campaign drafts and no external delivery.

## 14. Implementation sequence after approval

1. Add contracts, schemas, migrations, repositories, and sanitized tool-result IDs.
2. Maintain the five aggregate tools and bounded pseudonymous behavior sampler with privacy/contract tests.
3. Implement the Gemini function-calling loop with a fake client for deterministic tests.
4. Add critic, deterministic validation, and one repair turn.
5. Materialize valid initiatives into the existing campaign queue.
6. Add the Agent Plan API/UI and separate initiative decisions from copy edits.

The existing deterministic campaign flow remains available behind a feature flag until the new path passes acceptance scenarios and replay/idempotency tests.
