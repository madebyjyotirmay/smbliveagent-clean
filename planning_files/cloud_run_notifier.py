"""Small stateless Cloud Run service that relays authenticated messages to Telegram."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


MAX_BODY_BYTES = 64 * 1024
ALLOWED_KEYS = {"event_id", "text", "inline_keyboard"}


def _json(handler: BaseHTTPRequestHandler, status: int, payload: dict[str, Any]) -> None:
    body = json.dumps(payload).encode()
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        # Avoid logging request bodies or secrets; Cloud Run still records status and latency.
        print(f"{self.command} {self.path} {args[1] if len(args) > 1 else ''}")

    def do_GET(self) -> None:
        if self.path == "/health":
            _json(self, 200, {"status": "ok", "service": "salon-telegram-notifier"})
        else:
            _json(self, 404, {"error": "not_found"})

    def do_POST(self) -> None:
        if self.path != "/notify":
            _json(self, 404, {"error": "not_found"})
            return
        secret = os.environ.get("NOTIFIER_SHARED_SECRET", "")
        token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
        owner = os.environ.get("TELEGRAM_OWNER_CHAT_ID", "")
        if not secret or not token or not owner:
            _json(self, 503, {"error": "service_not_configured"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            _json(self, 400, {"error": "invalid_content_length"})
            return
        if length <= 0 or length > MAX_BODY_BYTES:
            _json(self, 413, {"error": "invalid_body_size"})
            return
        body = self.rfile.read(length)
        timestamp = self.headers.get("X-Salon-Timestamp", "")
        signature = self.headers.get("X-Salon-Signature", "")
        try:
            if abs(time.time() - int(timestamp)) > 300:
                raise ValueError
        except ValueError:
            _json(self, 401, {"error": "expired_request"})
            return
        expected = hmac.new(
            secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(signature, expected):
            _json(self, 401, {"error": "invalid_signature"})
            return
        try:
            payload = json.loads(body)
            if not isinstance(payload, dict) or not set(payload).issubset(ALLOWED_KEYS):
                raise ValueError("Unsupported notification fields")
            text = payload.get("text")
            if not isinstance(text, str) or not text.strip() or len(text) > 4096:
                raise ValueError("Notification text is invalid")
            telegram_payload: dict[str, Any] = {"chat_id": int(owner), "text": text}
            keyboard = payload.get("inline_keyboard")
            if keyboard:
                telegram_payload["reply_markup"] = {"inline_keyboard": keyboard}
            request = urllib.request.Request(
                f"https://api.telegram.org/bot{token}/sendMessage",
                data=json.dumps(telegram_payload).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=15) as response:
                telegram_result = json.loads(response.read())
            if not telegram_result.get("ok"):
                raise RuntimeError("Telegram rejected the notification")
            _json(self, 200, {"ok": True, "event_id": payload.get("event_id")})
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            _json(self, 400, {"error": "invalid_payload", "detail": str(exc)[:160]})
        except Exception:
            _json(self, 502, {"error": "telegram_delivery_failed"})


if __name__ == "__main__":
    raise SystemExit("Telegram and notifier entry points are disabled in smbliveagent. Run python -m planning_files.server.")
    port = int(os.environ.get("PORT", "8080"))
    print(f"Cloud Run notifier listening on container port {port}")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
