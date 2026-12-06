# Blog layout plan — Salon Growth Agent

## Working angle

**Anatomy of an Agent: Agent for Humans**

**Implementation: What goes behind an AI Agent?**

Use the author's hackathon learning experience as the opening. Establish four agent primitives—job, communication, execution limits, and user interaction—before explaining how Salon Growth Agent implements them. Familiar UX and verifiable decisions should connect every technical section back to the person using the agent.

Suggested dek:

> Building an agent that gets work done through familiar interactions, with outputs people can inspect and decisions they can control.

## Page composition

1. **Article masthead**
   - Small eyebrow: `AGENT IMPLEMENTATION`
   - Headline, dek, author/date/read time
   - Keep the text above the image rather than baked into it.

2. **Hero illustration**
   - Use `docs/assets/salon-growth-agent-blog-hero-draft.png` edge-to-edge within the article column.
   - The three cards stand for the bounded campaign portfolio; rhythm lines stand for customer cadence; the brass check makes human approval the visual conclusion.
   - Caption: *An AI model can suggest. An agent must observe, investigate, remember, act safely, and know when to stop.*

3. **Opening: an agent for humans**
   - Introduce the author's interest in OpenClaw, Hermes Agent, and Instinct without unsupported comparisons of their capabilities.
   - Correct the timeline: ReAct appeared in October 2022 and was published at ICLR 2023; agents have a longer history.
   - Connect the hackathon experience to familiar UX, verifiable outputs, and human decisions.
   - Explain the four primitives: what it does, how it communicates, what requires authorization, and how the user interacts.

4. **The complete agent loop**
   - Present as a clean horizontal sequence on desktop and a vertical sequence on mobile:
   - `Observe → Detect → Investigate → Propose → Validate → Ask for approval → Remember`
   - Follow with seven anatomy sections: senses, memory, tools, brain, skeleton, immune system, and hands.

5. **Implementation anatomy**
   - Give each layer a consistent module: metaphor, engineering responsibility, and one concrete project example.
   - Add a compact model-versus-deterministic-authority comparison beside the reasoning section.

6. **Architecture reveal**
   - Place `docs/architecture-diagram.svg` after the action-boundary section, once every component in the diagram has been introduced.
   - Use three callouts: `Raw CRM stays local`, `Gemini sees sanitized evidence`, `Every campaign stops at owner review`.

7. **End-to-end proof**
   - Use the Week 4 run to recombine the anatomy into one narrative: trigger, analysis, tools, plan, critic, validation, persistence, Telegram, and dashboard.
   - Pair it with the proof points: 24 appointments, 12 profiles, 6 reactivations, 9 still at risk, and 3 proposals.

8. **Implementation checklist and close**
   - Finish with a concise checklist readers can reuse when evaluating another agent system.
   - Close on the line: *The model supplies reasoning. The surrounding system supplies context, authority, memory, safety, and accountability.*

## Visual rhythm

- Article text column: roughly 720–780 px for comfortable reading.
- Hero and architecture diagram: break out wider than the body column.
- Use Georgia-style editorial headlines with a clean sans serif for labels and metadata, matching the product UI.
- Background: parchment `#f7f4ec`; body text: charcoal `#25312d`; links and positive states: leaf `#376850`; sparing accents: clay `#a94f36` and brass `#806523`.
- Avoid a long run of screenshots. Alternate prose, one evidence block, one visual, and one takeaway.

## LinkedIn adaptation

- Link-preview asset: `docs/assets/salon-growth-agent-linkedin-preview-draft.png` at 1200 × 627 (1.91:1).
- Keep the post copy outside the image. Use the title *Anatomy of an Agent: Agent for Humans*.
- Structure the post as: personal motivation → hackathon experience → four agent primitives → implementation choices → article link.
- If publishing as a native LinkedIn article rather than a link post, prepare a separate shallow cover crop after the headline is final.

## Accessibility

Suggested alt text:

> Editorial illustration of a salon owner reviewing three campaign recommendation cards. Customer-rhythm lines flow from a contained local data store toward the cards, and the owner holds a brass approval marker.

Do not repeat the full caption in the alt text. The illustration contains no embedded copy, logos, customer identities, or decorative text.

## Illustration generation record

- Mode: built-in ImageGen
- Use case: `illustration-story`

Final prompt:

> Create a polished, wide 1.91:1 editorial illustration for the Salon Growth Agent blog and LinkedIn preview. In a calm pre-opening salon workspace blended subtly with an abstract data landscape, show one thoughtful salon owner reviewing exactly three neatly arranged campaign recommendation cards. Gentle customer-rhythm arcs and cadence dots should flow from a contained private local data ledger toward the recommendations. A clear brass approval marker should show that the owner remains in control. Use a sophisticated contemporary editorial style with clean geometric forms, tactile paper texture, restrained depth, soft morning light, and a premium business-publication feel. Keep the central narrative safe in a square center crop and leave balanced open space for flexible cropping. Use parchment `#f7f4ec`, deep leaf `#376850`, pale leaf `#dbe8de`, clay `#a94f36`, charcoal `#25312d`, and muted brass `#806523`. Include no words, letters, numbers, logos, trademarks, watermarks, identifiable customer faces, or personal data. Avoid robots, neon gradients, holograms, dense dashboard UI, generic corporate stock style, and beauty-glamour advertising.
