# Project agent instructions

## Localhost deployment verification

- Follow the official [Chrome DevTools for agents workflow](https://developer.chrome.com/docs/devtools/agents/get-started) when starting, changing, or reviewing a localhost web deployment.
- Use the `chrome-devtools` MCP server and a live Chrome instance to verify the rendered UI and interactive behavior. Use the connected Chrome controller only as a complementary surface when the MCP server is unavailable in the current session.
- Inspect relevant network requests and responses, browser console errors, visible application state, and—when performance is in scope—a recorded performance trace. Do not treat a successful server process or `curl` response alone as deployment verification.
- Exercise the user-visible workflow that was changed, capture evidence of failures, and report any browser inspection that could not be completed.
- Keep command-line tests as complementary verification; they do not replace Chrome inspection for localhost UI work.

## SMB Live Agent scope

- The Live API implementation is authorized; follow docs/live-api for architecture and scope.
- Follow docs/live-api/README.md for the current architecture and ordered tickets.
- Telegram messaging and its notifier are excluded. Earlier inherited instructions are historical.
- Do not run inherited notification paths before ticket 0 isolates the fork runtime.
- New work must keep Google Cloud credentials and project/account identifiers out of Git.
