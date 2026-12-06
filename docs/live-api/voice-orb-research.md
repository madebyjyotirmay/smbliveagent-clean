# Floating voice orb options

Researched 6 December 2026. The in-page floating microphone button and expandable controls are now implemented. Audio-reactive orb graphics and separate pop-out windows remain design options.

## Recommended for this app: floating in-page widget

Keep the existing Gemini WebSocket, microphone capture and PCM playback. A compact fixed-position button in the lower-right of the dashboard can open the existing voice controls and transcript. Its orb can reflect connecting, listening, working, speaking, muted and error states. Keep mute/end controls and a text status alongside the visualization.

The browser's [Web Audio AnalyserNode](https://developer.mozilla.org/en-US/docs/Web/API/AnalyserNode) supplies real-time frequency/time-domain data without changing the audio stream. Inference for this application: tap the microphone and playback graphs separately and derive a bounded audio level for an SVG or canvas orb. No voice-provider migration is needed. Use one existing AudioContext per audio graph, not an additional microphone stream. Pause visualization when offscreen or voice is off and respect [reduced-motion preferences](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/At-rules/@media/prefers-reduced-motion).

This would fit the current vanilla JavaScript stack with less integration work than adopting a React component library. It is a recommendation, not a measured performance claim. A floating in-page widget stays within the dashboard and does not float over unrelated apps.

## Existing component options

- [ElevenLabs UI](https://elevenlabs.io/blog/elevenlabs-ui) provides an open-source React/shadcn component library with an interactive Orb. It is a useful visual reference; integration into this app would require adapting its UI/state layer to Gemini or introducing the component's frontend dependencies.
- [LiveKit Agents UI](https://docs.livekit.io/reference/components/agents-ui/) includes a popup layout and radial/aura/wave visualizers, controls and transcript components. Its components are built around LiveKit platform primitives. Using them directly would require an adapter or broader frontend/transport changes; the current Gemini connection alone does not establish plug-and-play compatibility.

## Floating above other windows

Chrome's [Document Picture-in-Picture API](https://developer.chrome.com/docs/web-platform/document-picture-in-picture) can open an always-on-top window containing arbitrary HTML controls. Opening it requires a user gesture. A feature-detected “Pop out voice” control could host the orb and mute/end buttons, falling back to the in-page widget when unsupported. This needs separate browser and embedded-webview compatibility testing; it is not a universal desktop overlay.

## Proposed next implementation

Start with a small in-page widget using the existing audio/session objects. Keep exact-action confirmation readable in the expanded panel rather than compressing approval into the orb. Offer pop-out as an optional enhancement after browser verification. None of these options changes Google Cloud authentication or campaign action safeguards.
