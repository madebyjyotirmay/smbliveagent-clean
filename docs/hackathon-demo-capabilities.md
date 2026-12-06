# Historical source-project demo capabilities

> For current Live capabilities and the verified presentation sequence, use the [SMB Live demo runbook](hackathon-demo-runbook.md). Telegram and arbitrary timing/audience edits described below are not supported by the Live demo.

The Salon Growth Agent is a proactive AI growth assistant for appointment-led SMBs. It turns CRM history, customer rhythms, and seasonal context into explainable, owner-reviewable growth actions.

## What the demo shows

### Proactive growth monitoring

The agent runs in the background when a new weekly CRM snapshot arrives. It compares the latest business state with the previous week, identifies changes in customer behaviour, and sends the owner a Telegram notification only when attention is needed.

### Three campaign strategies

The agent prepares a small, diverse campaign portfolio rather than a generic customer blast:

- **Service rebooking:** brings back customers who are becoming due for their regular service.
- **Win-back:** re-engages valuable customers who have become overdue.
- **Seasonal promotion:** plans timely, service-relevant campaigns for events such as New Year, using the festival planning window and customer service history.

Every campaign includes its audience, offer, timing, expected value, risks, and owner approval status.

### Explainable customer eligibility

For every campaign, the owner can ask why customers were included. Eligibility is determined by local, auditable rules—not by the AI model—including service relevance, expected service date, future bookings, campaign overlap, recent outreach, and capacity.

The assistant explains the audience as clear segments, for example: service-cycle-due customers, at-risk regulars, loyal/VIP customers, and recent first-time customers suitable for a second visit.

### Free-flowing owner chat on Telegram

The owner can ask natural questions instead of using rigid commands:

> “Why are haircut bookings down?”
>
> “What should we do for New Year?”
>
> “Why is this customer group eligible?”
>
> “Make this campaign more premium and remove discounts.”

The assistant investigates using safe business tools, provides evidence-backed answers, and remembers the current campaign context for follow-up questions.

### Owner-led campaign refinement and approval

The owner can edit a campaign from Telegram or the dashboard: change the offer positioning, timing, audience focus, or message. Every change is recorded as a revision, recalculated against eligibility rules where needed, and returned for approval.

The agent prepares and recommends; the owner remains in control of approval.

### Growth Command Center

The SaaS-style dashboard provides an at-a-glance view of business health, customer risks, campaign pipeline, seasonal opportunities, and agent activity. It functions as a command center for reviewing priorities and drilling into individual campaigns.

### Transparent agent activity

Instead of exposing hidden model reasoning, the demo shows an auditable activity trace:

```text
CRM snapshot analysed
→ customer cohorts updated
→ seasonal event detected
→ opportunities ranked
→ eligibility rules evaluated
→ campaign drafts prepared
→ owner approval requested
```

Each step shows the business evidence and deterministic rule behind the decision, making the agent’s work understandable and trustworthy.

## Core value

The demo positions the product as an AI growth operator: proactive enough to identify what needs attention, conversational enough to answer an owner’s questions, and controlled enough to keep customer targeting and campaign decisions transparent.
