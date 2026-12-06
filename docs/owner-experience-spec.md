# Small Business Owner Experience Specification

## Product promise

In five minutes, a busy owner should know:

1. Which customer relationships need attention today.
2. Which one to three growth actions are worth approving.
3. Why each action is relevant, financially bounded, and safe to send.

The product is an **owner’s growth desk**, not an analytics dashboard or a campaign composer. It converts data work into a short, confident business decision.

## Primary user

### The owner-operator

They run a salon, barbershop, med spa, massage centre, or wellness studio. They open the product between clients, often before staff arrive or after closing. They understand their best customers intimately but do not have time to clean exports, build segments, or decide what offer fits whom.

Their questions are practical:

- “Who is slipping away?”
- “What should my team offer this week?”
- “Will this discount hurt my margin?”
- “Which customers deserve special treatment rather than another coupon?”
- “Did last week’s campaign actually help?”

### Secondary user: front-desk or marketing manager

They review a queue the owner has approved, prepare messages, and record outcomes. They should not be able to change margin rules, campaign policy, or approval thresholds.

## Experience direction

### Domain vocabulary

Appointment rhythm, service ritual, preferred provider, return window, treatment plan, regulars, reactivation, pack, membership, care routine, referral, and next visit.

### Color world

- Parchment and warm linen: appointment books, treatment menus, and a calm pre-opening desk.
- Deep leaf: healthy returning relationships and approved action.
- Clay: a customer relationship needing attention, without emergency-red alarm.
- Soft charcoal: operational certainty and readable accounting.
- Brass/tan: premium membership and trusted regulars.

### Signature interaction

**Today’s Growth Decisions** is a short vertical stack of at most three campaign cards. Each card reads like a treatment recommendation, not an email blast: *who it is for, why now, the exact offer, message, expected result, and risk*. The owner can approve, edit, defer, or reject from the card.

### Defaults intentionally rejected

| Common dashboard default | Product replacement |
|---|---|
| Large grid of detached KPI cards | A decision-first morning brief, with metrics supporting the decision beneath it. |
| A generic campaign table | A compact treatment-plan stack with one visible action per card. |
| Filters and segments exposed first | The agent’s ranked opportunities, with cohort details available only when needed. |
| Aggressive notification badges | A quiet “needs attention” rail and a clear next decision. |

## Core navigation

The owner sees four destinations. On mobile, this is a bottom navigation; on desktop, a slim left rail or top strip.

| Destination | Owner’s mental model | Primary question |
|---|---|---|
| Today | The morning desk | “What should I decide now?” |
| Customers | Relationship health | “Who is due, at risk, or valuable?” |
| Campaigns | Approval and execution | “What is waiting, live, or finished?” |
| Learn | Results and rules | “What worked, and what should change?” |

Settings remains secondary and contains data sources, service taxonomy, margins, discounts, consent, team roles, and integrations.

## Primary journey

```text
New CRM data arrives
  → Agent refreshes overnight
  → Owner opens Today
  → Reads one-sentence business brief
  → Reviews up to three growth decisions
  → Approves, edits, defers, or rejects
  → Front desk prepares approved messages
  → Outcomes return to Learn
```

### Morning brief

The first screen must answer before the owner scrolls:

```text
Good morning. Three growth decisions are ready.

637 regulars are at risk of missing their usual return window.
The largest recoverable opportunity is Servicing: 70 customers are overdue.
```

Below this brief, show only:

- Decisions ready for approval.
- Customer relationships needing attention.
- One concise result from the previous campaign cycle.

Do not lead with total historical revenue, raw appointment counts, or generic charts.

## Screen specifications

### 1. Data arrival and first-run setup

**Owner job:** establish trust that the CRM export was understood correctly.

**Layout:** a simple import receipt, not a multi-step technical wizard.

**Show:**

- Data period detected: “Records through 31 Jan 2026.”
- Number of customer profiles and closed service lines read.
- Rows excluded and why: open visits, missing identities, staff/test records, unknown services.
- Service names needing review: for example, multiple provider-specific haircut labels grouped into one service family.
- A single primary action: “Confirm service families.”

**Trust detail:** use a plain-language, expandable “How we decided this” panel. It must make clear that the agent is working from the day after the latest CRM record, not the computer’s date.

### 2. Today — decision-first home

**Owner job:** approve the highest-value actions in under five minutes.

**Hero area:** one sentence of business context and a compact run status.

**Decision stack:** maximum three cards, ordered by expected incremental contribution after policy checks. A card contains:

- Campaign label: “Reactivate overdue Servicing regulars.”
- Audience: “70 customers · average 11.8× past their usual return interval.”
- Offer: exact service-specific offer, expiry, and discount/value-add.
- Message preview with `{{first_name}}` as a merge tag, not a real customer name.
- Expected measure: “Booked return visits in 7 days.”
- Risk or constraint: “20% discount cap; approval needed.”
- Actions: `Approve`, `Edit`, `Defer`, `Reject`.

**Supporting area:** a narrow relationship rail showing counts for At risk, Due, VIP, Loyal, and One-time. Selecting a label opens Customers filtered to that cohort.

### 3. Campaign decision detail

**Owner job:** feel safe approving an offer without needing an analyst.

**Structure:**

1. Why this, why now: cohort movement, service cadence, and eligible audience count.
2. Offer anatomy: service, discount/value, expiry, intended booking action, margin rule.
3. Message preview: WhatsApp text in a realistic conversation-shaped surface, but no fake delivery state.
4. Audience definition: inclusions and suppressions, such as future bookings and contact-frequency exclusions.
5. Success definition: booked appointment, package purchase, upgrade attachment, or referral conversion.
6. Decision controls: approve, edit, defer, reject.

**Editing:** owners may change copy, expiry within a policy range, and a provided value-add option. They cannot type an arbitrary discount outside the approved envelope. The UI explains the limit where the edit occurs.

### 4. Customer relationships

**Owner job:** investigate an opportunity only when necessary.

**Default view:** cohorts, not a raw customer table.

For each cohort, show:

- What the cohort means in plain language.
- Count and trend from the prior run.
- Top service families and average return rhythm.
- Best permitted action.
- A “view customers” drill-down only for users with permission.

**Customer detail:** a compact timeline of appointments, habitual service family, value, expected next visit, past offers, and current suppression status. Do not score a person with opaque “AI probability” labels.

### 5. Campaign queue

**Owner job:** manage lifecycle without losing the decision context.

Use four states: `Needs review`, `Approved`, `In measurement`, and `Finished`.

Each row/card preserves its original reason, offer, and expected metric. Do not move an approved campaign into an opaque sent-history list.

### 6. Learn

**Owner job:** understand whether the agent earned trust.

Lead with statements, not charts:

- “The 5+1 pedicure pack generated more repeat bookings than the 15% discount.”
- “Win-back offers worked for beard trim but not for hair colour.”
- “Referral invitations are pending enough results; do not scale yet.”

Charts appear only after the takeaway and show conversion, incremental booking/revenue, AOV, redemption, discount cost, and margin contribution. Every result names its comparison baseline or holdout.

### 7. Business rules

**Owner job:** teach the agent the commercial boundaries once, then trust it.

Organize rules as approachable cards:

- Services and families.
- Complementary services and upgrade paths.
- Margin class and maximum discount.
- Allowed packs and membership benefits.
- Contact frequency and quiet periods.
- Consent and excluded audiences.
- Referral policy.

Each rule includes one short business example. Avoid raw database terminology.

## Campaign experience by business pillar

| Pillar | User experience emphasis | Example owner decision |
|---|---|---|
| Repeat trust | Care continuity and preferred provider | “Invite 53 due facial regulars to reserve their usual slot.” |
| AOV | Relevance before discount | “Offer hair-spa add-on to the eligible haircut family.” |
| LTV | Commitment and convenience | “Approve a 5+1 beard-trim pack for regulars with an 18-day rhythm.” |
| Referral | Appreciation, not desperation | “Invite loyal customers to share a dual-sided first-visit credit.” |

## Content style

- Write in calm, direct business language: “ready to return”, “usual routine”, “worth reviewing”, “not eligible yet”.
- Avoid AI language: no “model confidence,” “machine-generated insight,” or “optimization score.”
- Explain calculations as a relationship fact: “38 days since a typical 18-day visit cycle.”
- Use money only when it supports an action, such as offer cost, expected value, or observed result.
- Keep owner-facing text concise; details belong behind a “Why?” disclosure.

## States and edge cases

| State | Experience response |
|---|---|
| No new CRM export | Show the last successful run, its data-through date, and one action: “Add latest export.” |
| Data quality issue | State what was excluded, impact on confidence, and the smallest repair needed. |
| No eligible campaign | Celebrate restraint: “No campaign is worth sending today; current rules protected customers from unnecessary outreach.” |
| Vertex unavailable | Show the policy-safe deterministic draft with a clear “copy not AI-refined” note. |
| Campaign rejected | Capture a short optional reason; use it to avoid repeating the same recommendation. |
| Contact limit reached | Explain the suppression in the audience summary, never as an error after approval. |

## Interaction and accessibility

- The morning brief and approval controls work at mobile width first; the owner may be standing at reception.
- Use explicit text actions, not icon-only approve/reject controls.
- Every message preview can be copied without editing it.
- Approval and rejection require a visible confirmation state but do not use celebratory animation.
- Use readable type, real labels, keyboard focus, visible error text, and sufficient contrast.
- Do not rely only on colour to distinguish At risk, Due, or Approved.

## Success measures for the experience

- Median time from opening Today to first owner decision: under five minutes.
- Percentage of campaigns approved without opening customer drill-down: measures clarity of recommendation.
- Owner edit/reject rate by campaign type: measures recommendation quality.
- Percentage of active campaigns with a clear baseline and success metric: measures trustworthiness.
- Returning weekly owners: measures recurring operational value.

## Future extension

When external delivery is enabled, add a separate Delivery step after approval. It must show recipient count, consent status, scheduled time, and an explicit final confirmation. The owner should never discover that a draft was sent merely because it was approved.
