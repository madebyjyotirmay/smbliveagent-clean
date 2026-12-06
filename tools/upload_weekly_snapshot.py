#!/usr/bin/env python3
"""Upload one complete weekly CRM snapshot through the dashboard API.

The dashboard's "Run uploaded snapshot" button calls the same endpoint. The
dashboard server owns SQLite writes and Cloud Run notification credentials; this
script deliberately carries neither.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


DEFAULT_API_URL = "http://127.0.0.1:8787/api/run-agent"


def read_csv(path: Path, label: str) -> str:
    if not path.is_file():
        raise ValueError(f"{label} CSV was not found: {path}")
    text = path.read_text(encoding="utf-8-sig")
    if not text.strip():
        raise ValueError(f"{label} CSV is empty: {path}")
    return text


def upload(api_url: str, customers_csv: str, appointments_csv: str, timeout: float) -> dict[str, Any]:
    body = json.dumps({
        "customers_csv": customers_csv,
        "appointments_csv": appointments_csv,
    }).encode("utf-8")
    request = urllib.request.Request(
        api_url,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read())


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Upload a complete weekly CRM snapshot through /api/run-agent."
    )
    parser.add_argument("--customers", required=True, type=Path, help="Path to the customer CSV")
    parser.add_argument("--appointments", required=True, type=Path, help="Path to the appointments CSV")
    parser.add_argument("--api-url", default=DEFAULT_API_URL, help=f"Dashboard endpoint (default: {DEFAULT_API_URL})")
    parser.add_argument("--timeout", type=float, default=90, help="Request timeout in seconds (default: 90)")
    args = parser.parse_args()

    try:
        result = upload(
            args.api_url,
            read_csv(args.customers, "Customers"),
            read_csv(args.appointments, "Appointments"),
            args.timeout,
        )
    except ValueError as exc:
        print(f"Upload not started: {exc}", file=sys.stderr)
        return 2
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        print(f"Upload failed: dashboard returned HTTP {exc.code}: {detail}", file=sys.stderr)
        return 1
    except urllib.error.URLError as exc:
        print(f"Upload failed: cannot reach dashboard API at {args.api_url}: {exc.reason}", file=sys.stderr)
        return 1
    except TimeoutError:
        print("Upload failed: dashboard API request timed out.", file=sys.stderr)
        return 1

    summary = {
        "run_id": result.get("run_id"),
        "run_status": result.get("run_status"),
        "idempotent_replay": bool(result.get("idempotent_replay")),
        "campaign_count": len(result.get("campaigns", [])),
        "notification": result.get("notification"),
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
