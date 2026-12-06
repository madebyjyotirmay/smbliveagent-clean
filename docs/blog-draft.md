# Anatomy of an Agent: Agent for Humans

## Implementation: What goes behind an AI Agent?

*Building an agent that gets work done through familiar interactions, with outputs people can inspect and decisions they can control.*

![A salon owner reviews three campaign recommendations as customer-rhythm signals flow from a private local data store.](assets/salon-growth-agent-blog-hero-draft.png)

*An AI model can suggest. An agent must observe, investigate, remember, act safely, and know when to stop.*

With projects like OpenClaw, Hermes Agent, and Instinct, AI agents feel as though they are taking on a new lease of life.

The idea of an agent has a much longer history. For language models, ReAct was an influential milestone: it demonstrated how reasoning and actions could be interleaved so a model could gather information and adjust its approach as it worked. The paper first appeared in October 2022 and was published at ICLR 2023. [ReAct paper](https://arxiv.org/abs/2210.03629)

Watching this wave of agents, I kept coming back to the experience of the person expected to use them. Much of the setup and operation can still feel technical. What happens when that person is a busy business owner with little time to learn another system?

How do we build an agent that gets work done, uses familiar UX patterns, and makes its outputs easy to verify? How do we keep a human involved at the moments where a mistake could be costly?

I explored these questions by building an agent for hackathons. I may have missed the submission deadline, but building it was a valuable learning experience. It forced me to turn ideas about autonomy, usability, and trust into actual implementation decisions.

The result was **Salon Growth Agent**, a prototype that watches salon CRM activity, investigates growth opportunities, and prepares campaigns for an owner to review. The salon is the case study; the broader question is how to build an agent for humans.

## First, define the agent primitives

Before choosing the model or connecting tools, I needed answers to four questions:

- What should it do?
- How should it communicate?
- What should it not execute on its own?
- How should it interact with its user?

### What should it do?

The agent needs a specific job. For a salon owner, that job is to notice customer relationships that need attention and prepare a small number of relevant growth actions.

A regular might be overdue for their usual service. A first-time customer might never have returned. A seasonal booking window might be approaching. The agent should investigate these signals and explain which ones deserve action, with evidence the owner can inspect.

That gives the implementation a concrete output: up to three campaign proposals, each with an audience, a reason to act now, an allowed offer, a message, a risk, and a way to measure the result.

### How should it communicate?

The owner should receive a brief that answers: what changed, why it matters, and what needs a decision.

I used Telegram for notifications and follow-up conversation. It offers a familiar place to receive an update and ask questions. The Growth Command Center provides more detail: the evidence behind recommendations, validation findings, and the campaign queue.

Both surfaces use the same stored plan and campaign state. A recommendation discussed in Telegram must be the same recommendation the owner sees in the dashboard.

### What should it not execute on its own?

The agent can inspect evidence and propose an action. Contacting customers requires a separate decision. So does accepting a specific campaign draft and its commercial offer.

I implemented separate steps for authorizing draft creation and granting final send permission. The prototype stops at an authorization record; it has no customer-delivery connector.

This makes the autonomy boundary explicit before adding more capabilities. A persuasive recommendation does not acquire permission merely because it sounds sensible.

### How should it interact with its user?

Communication is about what the agent says. Interaction is about what the user can do next.

The owner should be able to review a proposal, ask why it was selected, inspect its risks, request a revision, and confirm the exact change. Familiar patterns—messages, campaign cards, and confirmation buttons—make those decisions visible.

For example, the owner can request a premium, no-discount revision and review the proposed wording before confirming it. The conversation remains connected to a specific campaign and its stored evidence.

Human review only helps when the person has enough context to judge the output. The interface therefore needs to show the reason, offer, message, and risk alongside the decision controls.

With those four primitives defined, the technical anatomy becomes easier to explain. Each component exists to support a specific part of that experience.

## The whole loop

At the highest level, the agent follows this workflow:

**Observe → Detect → Investigate → Propose → Validate → Ask for approval → Remember**

Each step has a different implementation responsibility. Some steps benefit from model judgment. Others need deterministic code. Treating all of them as “the AI” makes the architecture harder to reason about and much harder to trust.

For Salon Growth Agent, the division looks like this:

| Layer | Implementation responsibility |
|---|---|
| Senses | Notice new CRM snapshots, schedules, and seasonal windows |
| Memory | Persist runs, evidence, plans, campaigns, and decisions |
| Tools | Expose bounded, privacy-safe ways to inspect the business |
| Brain | Choose investigations, connect evidence, and form hypotheses |
| Skeleton | Force the plan into an explicit contract |
| Immune system | Critique and deterministically reject unsafe or unsupported output |
| Hands | Materialize proposals and route decisions—without sending autonomously |

The model is important, but it is one organ in a larger system.

## 1. Senses: how the agent notices

An agent needs a reason to begin. A chat message is one possible trigger, but a proactive agent cannot depend on the owner knowing exactly when or what to ask.

Salon Growth Agent watches complete CRM exports containing customers and appointments. A local runtime can run manually or on a schedule. It validates and normalizes the files, hashes the source snapshot, and avoids creating duplicate runs when the same data is processed again under the same policy version.

The analytical layer then computes facts such as visit frequency, revenue, preferred service, normal return cadence, and days since the last visit. From those facts it assigns explainable cohorts: service-cycle due, at risk, loyal regular, VIP regular, or one-time customer.

This is the first important implementation boundary: the model does not calculate customer facts from raw rows. SQL and Python do. The agent begins its reasoning from stable business facts rather than asking the model to recreate analytics probabilistically.

The agent also has a second kind of sensor: an owner-configured seasonal calendar. A festival such as Navratri can open a planning window before demand peaks. Seasonality therefore becomes an observable business event, not a topical guess made by the model.

## 2. Memory: how the agent stays coherent

Without memory, every run is a fresh conversation. The system may sound intelligent while repeatedly suggesting the same action, forgetting an owner’s decision, or explaining a campaign differently each time.

I use local SQLite as the durable memory shared by the analytical runtime, dashboard, and Telegram assistant. It records:

- source snapshots and completed runs;
- cohort and weekly movement summaries;
- ranked opportunities and campaign proposals;
- tool evidence inspected during planning;
- structured plans, critic results, and validation outcomes;
- owner edits, approvals, rejections, and audit events.

Source hashes make unchanged imports idempotent. Campaign audience fingerprints prevent a second active draft for the same audience, service, offer, channel, and recipients. Follow-up questions use the original persisted evidence rather than asking the model to invent a fresh rationale.

Memory is not chat history. It is application state with identifiers, constraints, and lifecycle rules.

## 3. Tools: how the agent investigates

A useful agent needs access to the world beyond its prompt, but giving a model unrestricted access to a database is neither necessary nor safe.

Salon Growth Agent exposes an allow-listed set of local tools. They let Gemini compare business periods, run deterministic opportunity analysis, check the seasonal calendar, inspect a selected opportunity, review campaign history, and examine bounded samples of customer behavior.

The tool design is intentionally narrow. Gemini never receives customer names, phone numbers, email addresses, raw appointment rows, or recipient lists. Aggregate evidence is sufficient for most strategic questions. When behavioral variation is useful, the tool returns temporary pseudonymous profile references and banded values rather than exact identity, money, or timing fields.

Every tool response is assigned an evidence ID. The plan must cite those IDs, and a selected opportunity must be inspected before it can become an initiative.

That turns tool calling from “the model looked something up” into an auditable evidence trail.

Privacy follows from the same design. The strongest protection is not a warning inside the prompt; it is refusing to expose data the reasoning layer does not need.

## 4. Brain: where model judgment helps

Once the tools are bounded, Gemini can do the work that benefits from flexible reasoning.

It decides which evidence to inspect, connects changes across periods, forms falsifiable hypotheses, compares opportunities, considers seasonal context, rejects weaker alternatives, and explains tradeoffs to the owner.

This was a meaningful evolution in the project. The earlier workflow performed nearly every decision in Python and asked Gemini to polish campaign copy. I expanded the model's role so it could choose tools and investigate evidence before proposing campaigns.

In the current architecture, the model leads the investigation while deterministic services retain authority over facts and policy.

| Gemini can decide | Gemini cannot redefine |
|---|---|
| Which allowed tool to call next | Customer facts or cohort membership |
| Which inspected opportunity deserves attention | Eligible recipients or suppression rules |
| What hypothesis explains the evidence | The approved offer envelope |
| How initiatives form a balanced portfolio | Campaign state transitions |
| How to explain rationale and risk | Whether customer delivery is permitted |

This is a practical definition of bounded autonomy: freedom inside a deliberately designed decision space.

## 5. Skeleton: why the output needs a contract

Free-form prose is easy to generate and difficult to operate.

The planner therefore returns an explicit `growth-plan-v1` structure. The contract requires the trigger, evidence-backed observations, testable hypotheses, one to three initiatives, rejected alternatives, risks, success metrics, owner questions, and the next review condition.

Each initiative must refer to known opportunity and offer identifiers. It must name supporting evidence, define a measurement window, and include a stop condition. The campaign message is only one field inside a much larger decision record.

The contract acts like a skeleton: it gives the reasoning a shape that other parts of the application can inspect and use. The dashboard can render the plan, the validator can check it, the campaign materializer can act on it, and Telegram can answer follow-up questions against it.

Structured output does not guarantee correctness. It makes correctness testable.

## 6. Immune system: critique and deterministic validation

Model output enters the application as untrusted input—even when it looks convincing.

Salon Growth Agent passes the proposed plan through two defensive layers. First, a separate Gemini critic challenges the evidence, risks, and internal consistency. Then deterministic Python validation checks the parts where ambiguity is unacceptable.

Those checks include:

- whether cited evidence exists;
- whether selected opportunities were actually inspected;
- whether opportunity and offer IDs are valid;
- whether initiative ordering is supported;
- whether risks, metrics, windows, and stop conditions are present;
- whether campaign copy preserves the allowed audience, objective, offer, and channel;
- whether message length, merge fields, and unsupported claims violate policy.

The system allows one bounded repair turn. If the plan still fails, it does not enter the approval queue.

This layer is what separates plausible output from executable output. The critic improves judgment; deterministic validation enforces authority.

## 7. Hands: what the agent is allowed to do

An agent becomes consequential when it can change state. That makes its terminal actions as important as its reasoning.

The agent can materialize a valid initiative as a durable campaign proposal. It can show that proposal in the Growth Command Center and notify the owner through an owner-only Telegram assistant. It can answer questions against the stored evidence and prepare a confirmable copy revision within the approved policy envelope.

It cannot silently contact customers.

The workflow separates three moments:

1. The agent recommends an initiative.
2. The owner authorizes creation of the exact draft.
3. The owner separately grants final send permission.

The current prototype deliberately contains no customer-delivery connector. An approved item is an authorization record, not a false delivery state. Production delivery would require explicit consent and channel preferences, contact-frequency controls, authenticated services, and a messaging-provider integration.

Human control is therefore implemented as state transitions—not added later as a disclaimer.

![Salon Growth Agent architecture showing local CRM processing, privacy-safe Gemini investigation, deterministic guardrails, and owner channels.](architecture-diagram.svg)

## A complete run: Week 4

The best way to test the anatomy is to watch all of it work together.

For the demo, I used cumulative weekly CRM snapshots. Earlier weeks establish historical customer rhythm. Week 4 introduces the following fixture results, which illustrate the workflow rather than measured campaign impact:

- 24 newly observed appointments;
- 12 new customer profiles;
- 6 at-risk customers reactivated;
- 9 customers still at risk; and
- 3 owner-reviewable campaign proposals.

The runtime processes the new snapshot and deterministic analytics calculate the change. When the Gemini review runs, the agent decides which privacy-safe tools to call, inspects the ranked opportunities and seasonal context, and produces a structured plan. The critic challenges it. The validator checks it. Valid initiatives are persisted and appear in both Telegram and the dashboard.

The owner can then ask why a campaign was selected, inspect its risks, request a premium no-discount revision, and confirm the exact change.

What looks like one intelligent response is actually a coordinated system of observation, memory, evidence, reasoning, validation, state, and interface.

## What goes behind an AI agent?

Not just a prompt. Not just tools. Not just a capable model.

A production-minded agent needs:

- a trigger that represents a meaningful event;
- deterministic facts it can rely on;
- durable memory shared across every surface;
- tools designed around least privilege;
- model judgment focused on genuinely ambiguous decisions;
- a structured contract for its output;
- independent criticism and deterministic validation;
- explicit terminal actions and approval boundaries;
- an interface that tells the user what changed and what decision is needed.

The broader lesson extends well beyond salons. Any appointment-led business—spas, clinics, studios, tutors, repair services—has customer rhythms and time-sensitive decisions. The agent pattern remains the same even when the business policy changes.

The model supplies reasoning. The surrounding system supplies context, authority, memory, safety, and accountability.

Building this prototype helped me connect the implementation back to the four questions I started with: a clear job, useful communication, explicit execution limits, and interactions a person can understand. An agent for humans needs all four to work together.

---

## LinkedIn post draft

**Anatomy of an Agent: Agent for Humans**

With projects like OpenClaw, Hermes Agent, and Instinct, AI agents feel as though they are taking on a new lease of life. I keep thinking about what it takes to make them usable for someone who does not want to manage a technical system.

How do we build an agent that gets work done, uses familiar UX patterns, and lets a human verify its outputs before a costly mistake?

I explored this by building Salon Growth Agent for hackathons. I may have missed the submission deadline, but it was a valuable learning experience.

I started with four agent primitives:

- What should it do?
- How should it communicate?
- What should it not execute on its own?
- How should it interact with its user?

Those questions shaped the implementation: CRM analysis to notice opportunities, Telegram for familiar conversation, campaign cards for review, and explicit confirmation before accepting changes.

The key design choice was separating model judgment from business authority.

Gemini can decide what to investigate and how to explain it. Python remains authoritative for customer facts, eligibility, offers, validation, persistence, and approval state. Raw identities and appointment rows stay local. No campaign is sent autonomously.

The demo uses weekly CRM fixtures to show the full flow: new data, an investigation, three campaign proposals, and an owner who can ask questions and confirm a revision. These are demo results, not measured campaign returns.

I wrote a practical implementation teardown of every layer:

**[ARTICLE LINK]**

What would make you comfortable delegating a recurring task to an agent?

#AIAgents #AgentArchitecture #Gemini #Python #ProductEngineering
