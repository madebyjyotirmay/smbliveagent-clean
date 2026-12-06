# Live API verification plan

> Implementation update: see [current runtime status, verification evidence and remaining evaluation](implementation-status.md). Planning-only statements below describe the original planning delivery.
This is a future test plan. Live audio and browser interaction have not been implemented or validated.

## Baseline and regression

Use disposable data and the committed synthetic CSV fixtures. Keep the existing Python analytics, planning, policy and privacy tests. A baseline suite run establishes inherited behavior, not Live API correctness. Normal tests must use a fake Live client and must not call Google Cloud or Telegram.

## Required acceptance scenarios

| Scenario | Expected evidence |
| --- | --- |
| Hindi/Hinglish question about overdue customers | Read tool bound to the displayed run, matching sanitized facts and spoken response |
| Campaign focus through speech | Correct authorized campaign opens without a manual click |
| Campaign draft preparation | Committed ID/status appears in already-open dashboard through an outbox event |
| “Discount mat do” interruption | Old output stops immediately, supported revision becomes a new pending readback |
| Explicit confirmation | One atomic state transition, one receipt and one dashboard event |
| Readback interrupted or ambiguous “yes” | No write, clarification or fresh readback |
| Dashboard edit after voice readback | Version conflict, no approval of the outdated proposal |
| Two confirmations, tabs or retried requests | One mutation; repeated requests return the original receipt |
| Disconnect during commit | Reconnect queries action status rather than retrying blindly |
| Voice off while another tab changes a campaign | Dashboard event connection still refreshes committed state |
| New dataset arrives during conversation | Active run remains explicit; stale pending actions fail safely |
| Long planning job | Audio receive/playback stay responsive and final queue uses validated plan output |
| No mic permission / model quota / IAM / network failure | Visible precise error and dashboard controls remain available |
| Stop session | Microphone tracks, playback, background tasks and cloud connection close |
| Legacy Telegram environment present | Active dashboard and voice paths make no notification request |

## Automated checks to build

Test PCM framing, sample-rate conversion, output queue clearing, session lifecycle, unknown/oversized events, origin/auth rejection, tool allowlists, run ownership, strict arguments and privacy filtering. Test all terminal action statuses and crash boundaries with a temporary SQLite database. Use concurrent confirmation requests to verify uniqueness and transaction atomicity. Simulate canceled tool IDs, out-of-order events, receipt recovery and cursor expiry. No test should assert a model's wording as the proof that a write succeeded.

## Browser and cloud verification

Follow the repository AGENTS.md browser workflow when implementing. Use Chrome DevTools MCP and live Chrome to inspect requests, WebSocket frames, console errors, visible UI changes and microphone controls. CLI tests do not replace this browser check. Test keyboard access, mute/end-session, text transcript visibility and dashboard fallback controls. Measure end-of-speech to first audio, tool latency, queue depth and dashboard commit-to-display delay. Do not promise a specific latency before measuring.

Use an opt-in Google Cloud smoke test with ADC, the selected regional model, one audio round trip and a read-only tool. Record SDK/model/region configuration and sanitized success/failure categories without tokens or raw audio. Evaluate accents, code switching and salon background noise with speakers. Confirm language quality instead of assuming a listed language guarantees Hinglish/Tanglish performance.

No browser check or real Live API test is required to validate this documentation-only delivery. Those tests are gates for the later implementation. Never label an approved campaign as delivered, because external customer messaging is out of scope.
