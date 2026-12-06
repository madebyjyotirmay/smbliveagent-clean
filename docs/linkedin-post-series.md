# Anatomy of an Agent: Agent for Humans — LinkedIn series

Six standalone posts, in sequence. Copy only the text inside each block. Character counts include the series footer, spaces, punctuation, and line breaks, excluding a trailing file newline. Each is below [LinkedIn's 3,000-character limit](https://www.linkedin.com/help/linkedin/answer/a528176). No hashtags, placeholder links, or engagement questions are included.

## Post 1/6 — 1035 characters

```text
I built a salon growth agent for a hackathon. I may have missed the submission deadline, but I came away with a question I wanted to keep working on:

How would a salon owner actually use this between appointments?

Watching projects like OpenClaw, Hermes Agent, and Instinct had got me interested in agents. Building one made me think much more about the person expected to operate it.

For this prototype, the job was to look at customer history and bring the owner a few campaigns worth considering.

I started with four questions:

• What should it do?
• How should it communicate?
• What should it not execute on its own?
• How should it interact with its user?

Those led to fairly ordinary product choices: Telegram messages, campaign cards, a place to inspect the evidence, and a confirmation step before accepting a change.

The harder work was making those familiar interactions behave reliably.

I'm writing up the implementation and the things I had to reconsider along the way.

Anatomy of an Agent: Agent for Humans · 1/6
```

## Post 2/6 — 1054 characters

```text
“Grow my business” is a difficult job to give an agent. “Show me which customer relationships need attention this week” gives it somewhere to start.

For Salon Growth Agent, I narrowed the output to at most three campaign proposals.

Each needs to explain who it is for, why now, what the offer is, what could go wrong, and how the owner would judge the result.

That changed the implementation.

Python and SQL calculate visit frequency, return cadence, and customer groups from CRM exports. Gemini gets those facts and tools to investigate the opportunities.

A customer who usually returns every few weeks needs different attention from someone who visited once. The agent has to inspect that context before proposing an action.

I also had to handle a less exciting case: the same export being uploaded twice. Source hashes let the runtime recognise an unchanged snapshot and reuse the completed run.

An owner should be able to repeat an upload without accidentally filling the queue with duplicate work.

Anatomy of an Agent: Agent for Humans · 2/6
```

## Post 3/6 — 1019 characters

```text
At one point, Telegram showed new campaign proposals while the dashboard's queue looked unchanged.

The campaigns had been saved correctly. The browser refreshed the Gemini planning trace but hadn't reloaded the approval queue.

A straightforward UI bug. From the owner's side, though, the agent was giving two different accounts of its work.

I had chosen Telegram because receiving a message and asking a follow-up felt familiar. The dashboard was there for reviewing campaigns and their supporting evidence.

That choice came with an obligation: both surfaces had to agree.

The fix was to reload the persisted campaigns and related counters after each Gemini review. Both channels use the same SQLite state.

The same principle applies when the owner asks why a campaign was proposed. The answer needs to use the evidence stored with that plan.

Once an agent communicates in more than one place, keeping those places consistent becomes part of earning the user's trust.

Anatomy of an Agent: Agent for Humans · 3/6
```

## Post 4/6 — 1088 characters

```text
In the first version of Salon Growth Agent, Python made most of the decisions. Gemini improved the wording.

I wanted to explore what happened if the model could choose what to investigate.

So I gave it tools to compare periods, inspect opportunities, check seasonal context, and review campaign history. It could follow the evidence before proposing a campaign.

That raised a useful implementation question: which customer details did it actually need?

Names and phone numbers didn't help it assess whether a group was overdue for a service. Those stayed local, along with raw appointment rows and recipient lists.

The tools return aggregate facts and, where useful, temporary profile references with values grouped into bands.

Each result gets an evidence ID. A proposed initiative must cite evidence, and the selected opportunity must have been inspected.

This also gives the owner's “Why this campaign?” question something concrete to refer back to.

I could expand the model's role while keeping targeting and offer rules in Python.

Anatomy of an Agent: Agent for Humans · 4/6
```

## Post 5/6 — 1080 characters

```text
“Make this campaign more premium. No discount.”

That is the kind of request I wanted a salon owner to make in Telegram.

It sounds like a copy edit. But changing a campaign can also change the offer, the promise to the customer, or what the owner thinks they approved.

In Salon Growth Agent, the proposed revision is shown for confirmation. The owner reviews the specific change before it is accepted.

There are checks before a proposal reaches that point, too. Gemini returns a structured plan; a separate critic reviews it; Python checks evidence references, allowed offers, and message rules. There is one repair attempt for an invalid plan.

Then the owner separately authorizes draft creation and final send permission. The prototype currently stops there: it has no customer messaging connector.

I wanted the approval step to mean something precise. The owner needs to see the audience, offer, message, and risk attached to the decision.

Otherwise, it is difficult to know what an “Approve” button is asking them to approve.

Anatomy of an Agent: Agent for Humans · 5/6
```

## Post 6/6 — 1146 characters

```text
A prefilled dashboard was a poor way to demonstrate an agent that was supposed to notice change.

For the Salon Growth Agent demo, I used cumulative weekly CRM snapshots. The earlier weeks established customer history; Week 4 introduced new activity.

The demo data contained 24 newly observed appointments, 12 new profiles, six reactivations, and nine customers still at risk.

Those reactivations were already in the data. They weren't results produced by the agent's campaigns.

The demonstration was about what happened next: process the snapshot, run the Gemini investigation, check the plan, and put three campaign proposals in front of the owner.

The owner could then ask about a recommendation, examine the risk, and confirm a revision.

That sequence was much closer to what I wanted to test: whether someone could understand what the agent had done and decide what to do with it.

I still need real campaign outcomes to know whether its recommendations help the business. The prototype let me work through the earlier problem: making the recommendations inspectable and the decisions clear.

Anatomy of an Agent: Agent for Humans · 6/6
```
