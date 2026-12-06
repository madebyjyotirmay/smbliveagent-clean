"""Send sanitized local agent notifications to the Cloud Run Telegram gateway."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import subprocess
import time
import urllib.request
from typing import Any


def configuration_error() -> str | None:
    """Return a safe diagnostic when the local notification client is not ready."""
    required = {
        "CLOUD_RUN_NOTIFY_URL": os.environ.get("CLOUD_RUN_NOTIFY_URL", ""),
        "CLOUD_RUN_NOTIFY_SECRET": os.environ.get("CLOUD_RUN_NOTIFY_SECRET", ""),
        "CLOUD_RUN_CALLER_SERVICE_ACCOUNT": os.environ.get(
            "CLOUD_RUN_CALLER_SERVICE_ACCOUNT", ""
        ),
    }
    missing = [name for name, value in required.items() if not value]
    if missing:
        return "missing " + ", ".join(missing)
    return None


def _message(snapshot: dict[str, Any], campaigns: list[dict[str, Any]]) -> str:
    baseline = "Baseline import" if snapshot.get("baseline") else "Weekly incremental update"
    change = snapshot.get("revenue_change_pct")
    change_text = "No prior comparison" if change is None else f"{change:+.1f}% vs prior increment"
    suggested = sum(1 for item in campaigns if item.get("status") == "suggested")
    awaiting_approval = sum(1 for item in campaigns if item.get("status") == "awaiting_approval")
    reviewable = suggested + awaiting_approval
    return "\n".join([
        f"📊 {baseline}",
        f"Customers visited: {snapshot.get('customers_visited', 0)}",
        f"Appointments: {snapshot.get('appointment_count', 0)}",
        f"New customers: {snapshot.get('new_customers', 0)}",
        f"Became at risk: {snapshot.get('relapsed_customers', 0)}",
        f"At-risk customers reactivated: {snapshot.get('reactivated_customers', 0)}",
        f"Incremental revenue: ₹{snapshot.get('revenue', 0):,.0f} ({change_text})",
        f"Campaigns awaiting review: {reviewable} "
        f"(suggested: {suggested}; drafts awaiting approval: {awaiting_approval})",
        "Open the bot and use /review, or ask me what changed.",
    ])


def _planning_message(
    snapshot: dict[str, Any], campaigns: list[dict[str, Any]], planning_result: dict[str, Any],
) -> str:
    """Combine the latest CRM facts with the newly committed Gemini review."""
    change = snapshot.get("revenue_change_pct")
    change_text = "No prior comparison" if change is None else f"{change:+.1f}% vs prior increment"
    lines = [
        "📊 Latest customer data",
        f"Snapshot #{snapshot.get('run_id')}",
        f"Customers visited: {snapshot.get('customers_visited', 0)}",
        f"Appointments: {snapshot.get('appointment_count', 0)}",
        f"New customers: {snapshot.get('new_customers', 0)}",
        f"Became at risk: {snapshot.get('relapsed_customers', 0)}",
        f"At-risk customers reactivated: {snapshot.get('reactivated_customers', 0)}",
        f"Incremental revenue: ₹{snapshot.get('revenue', 0):,.0f} ({change_text})",
        "",
        "🧠 New Gemini campaign review",
        f"Plan #{planning_result.get('plan_id')}",
        f"Campaigns proposed: {len(campaigns)}",
    ]
    summary = str(planning_result.get("summary") or "").strip()
    if summary:
        lines.append(f"Summary: {summary}")
    for campaign in campaigns:
        value = campaign.get("expected_value")
        value_text = f" · expected value ₹{value:,.0f}" if isinstance(value, (int, float)) else ""
        lines.append(
            f"#{campaign.get('id')}: {campaign.get('objective', 'Campaign proposal')}{value_text}"
        )
        if campaign.get("principal_risk"):
            lines.append(f"Risk: {campaign['principal_risk']}")
    lines.append("Open the bot and use /review, or ask about a campaign number.")
    return "\n".join(lines)


def _identity_token(url: str, caller_service_account: str) -> str:
    """Mint a short-lived, audience-restricted Cloud Run identity token."""
    try:
        result = subprocess.run(
            [
                "gcloud",
                "auth",
                "print-identity-token",
                f"--impersonate-service-account={caller_service_account}",
                f"--audiences={url}",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return ""
    return result.stdout.strip()


def _send_notification(event_id: str, text: str) -> bool:
    url = os.environ.get("CLOUD_RUN_NOTIFY_URL", "").rstrip("/")
    secret = os.environ.get("CLOUD_RUN_NOTIFY_SECRET", "")
    caller_service_account = os.environ.get("CLOUD_RUN_CALLER_SERVICE_ACCOUNT", "")
    if configuration_error():
        return False
    identity_token = _identity_token(url, caller_service_account)
    if not identity_token:
        return False
    keyboard = [[{"text": "Review in bot", "callback_data": "open_review:0"}]]
    body = json.dumps({
        "event_id": event_id,
        "text": text,
        "inline_keyboard": keyboard,
    }, separators=(",", ":")).encode()
    timestamp = str(int(time.time()))
    signature = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    request = urllib.request.Request(
        f"{url}/notify",
        data=body,
        headers={
            "Authorization": f"Bearer {identity_token}",
            "Content-Type": "application/json",
            "X-Salon-Timestamp": timestamp,
            "X-Salon-Signature": signature,
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        return 200 <= response.status < 300


def notify_weekly_snapshot(
    snapshot: dict[str, Any] | None, campaigns: list[dict[str, Any]] | None = None
) -> bool:
    if configuration_error() or not snapshot:
        return False
    reviewable = [
        item for item in (campaigns or [])
        if item.get("status") in {"suggested", "awaiting_approval"}
    ]
    return _send_notification(
        f"weekly-run-{snapshot.get('run_id')}", _message(snapshot, reviewable),
    )


def notify_planning_review(
    snapshot: dict[str, Any] | None,
    campaigns: list[dict[str, Any]],
    planning_result: dict[str, Any],
) -> bool:
    """Notify the owner about a new plan without implying a new CRM import."""
    plan_id = planning_result.get("plan_id")
    if configuration_error() or not snapshot or not plan_id or not campaigns:
        return False
    return _send_notification(
        f"planning-run-{plan_id}",
        _planning_message(snapshot, campaigns, planning_result),
    )
