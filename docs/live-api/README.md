# SMB Live Agent planning package

> Implementation update: see [current runtime status, verification evidence and remaining evaluation](implementation-status.md). Planning-only statements below describe the original planning delivery.
Prepared 6 December 2026. Status: researched design, not an implemented Live API integration.

The owner speaks to a personal growth assistant through Google Cloud Gemini Live API. The Growth Command Center shows the evidence, campaign changes and authoritative outcomes. Telegram messaging is outside this project scope.

| Artifact | Purpose |
| --- | --- |
| [Implementation plan](implementation-plan.md) | Product boundary, architecture, reuse decisions and ordered delivery tickets |
| [Protocol and action contracts](protocol-and-actions.md) | Audio framing, UI events, cancellation and confirmed actions |
| [Cloud credentials](cloud-credentials.md) | Earlier credential usage, current observations and future setup |
| [Research](research.md) | Official Google sources, checked facts and unresolved questions |
| [Verification plan](verification-plan.md) | Acceptance scenarios, automated checks and browser verification |
| [Repository provenance](repository-provenance.md) | Source commit, copied files and remote arrangement |
| [Submission artifacts](../../submissions/README.md) | Decks, PDFs, reference attachments and previews |

Runtime code is inherited unchanged from the source repository. Planned files, endpoints, environment options and contracts in this package do not exist as working features yet. The first implementation ticket must remove notification calls from the active entry points before running the fork with any inherited environment configuration. Legacy Telegram files remain only as inherited source history, not an implementation target.
