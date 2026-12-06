# Google Cloud Gemini Live API research

Checked against official documentation on 6 December 2026. This records capabilities, not a successful call from this project.

## Verified platform facts

| Topic | Finding | Design implication |
| --- | --- | --- |
| Transport | Live API provides a stateful WSS conversation with native audio and function calls. | Browser audio passes through our Python gateway. |
| Audio | Input is signed 16-bit little-endian PCM at 16 kHz. Output is PCM at 24 kHz. | Use an AudioWorklet and explicit resampling. Do not forward MediaRecorder WebM as raw PCM. |
| Model | The current overview lists `gemini-3.8-live` and `gemini-live-2.5-flash-native-audio` as GA conversational models. | Start by validating `gemini-3.8-live` in the intended project. Keep the model configurable. |

Sources: [Live API overview](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/live-api), [Gemini 3.8 Live model details](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/3-8-live).

The Gemini 3.8 Live model page lists `asia-south1` and `us-central1`, as well as `us` and `eu` multi-regions. Recommend `asia-south1` as the first candidate for an India-focused prototype, subject to project access and latency validation. Do not reuse the source planner's `global` location for Live sessions. This regional recommendation is an engineering choice, not a measured latency result. [Model availability](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/3-8-live).

Google's SDK tutorial uses a Python backend, browser WebSocket client and PCM AudioWorklet, with `client.aio.live.connect(...)`. That is a close match for the current Python and plain-JavaScript application. We choose the direct SDK route rather than add ADK or a telephony framework for this scope. [SDK tutorial](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/live-api/get-started-sdk).

## Tools, interruptions and sessions

The application executes declared functions and returns results with matching function-call IDs. Declare business tools at session setup. Optional MCP discovery is unnecessary because this application already owns the Python functions. [Capabilities and function calling](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/live-api/configure-gemini-capabilities).

Explicitly mark reads as `NON_BLOCKING` and state-changing actions as `BLOCKING` for models that support those behaviors. Run slow tool work outside the audio receive loop. A blocking call can still be canceled by new input, so application idempotency remains necessary. [Asynchronous function calling](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/live-api/asynchronous-function-calling).

Voice activity detection supports barge-in. On interruption, clear local queued playback immediately and process canceled tool-call IDs. Canceling a model call does not reverse a database transaction that already committed. [Language, voice and VAD](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/live-api/configure-language-voice), [Live API server events](https://docs.cloud.google.com/gemini-enterprise-agent-platform/reference/models/live-api).

The session guide distinguishes audio context limits from connection lifetime, describes `goAway`, and supports opt-in session resumption. It gives both a longer restoration period and a shorter typical reconnect window. Do not build a contractual retention or reconnect guarantee from those differing statements. Keep business state independent of model context, test brief reconnects and fall back to a fresh session when a handle is rejected. Resumption caches conversation content, so leave it disabled for the first prototype unless that retention is intentionally accepted. [Session management](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/live-api/start-manage-session).

Hindi, English (India), Marathi and Tamil appear in the language guide. Hinglish, regional accent robustness, salon noise and Tanglish still need product evaluation with speakers. No comprehension or latency guarantee is implied. [Supported languages](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/live-api/configure-language-voice).

## Authentication and deployment

ADC can use local user credentials or an attached service account. CLI login and ADC are separate credential sets. Keep cloud credentials in the backend. [ADC behavior](https://docs.cloud.google.com/docs/authentication/application-default-credentials).

Cloud Run supports WebSockets, but request timeouts still apply. Clients must reconnect, session affinity is best effort, and separate instances require shared state. A remotely hosted gateway cannot directly read the salon owner's laptop SQLite file. The first prototype therefore keeps the gateway and authoritative database local while calling Google Cloud. Hosting and a new data boundary are later work. [Cloud Run WebSockets](https://docs.cloud.google.com/run/docs/triggering/websockets).

## SDK and validation gates

The source development environment has `google-genai` 2.20.0. Its `Client` signature includes both `enterprise` and `vertexai`. Current SDK documentation uses `enterprise=True`; older application code uses `vertexai=True`. Prefer the current documented cloud mode for the new adapter and retain the planner's compatibility path until tested. Pin a tested SDK version during implementation. [Official Python SDK](https://googleapis.github.io/python-genai/).

Before implementation proceeds beyond a connection spike, validate model/region access, API version, tool behavior support, live event field placement, transcriptions, quotas and token accounting in the selected project. None of those project-level permissions or billable calls were tested during this planning task.
