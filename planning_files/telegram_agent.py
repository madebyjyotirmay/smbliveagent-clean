"""Local, owner-only Telegram interface for campaign analysis and approval."""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from collections import deque
from typing import Any

import agent_runtime
from planning_files.campaign_assistant import answer_owner_question


class TelegramAPI:
    def __init__(self, token: str):
        self.base = f"https://api.telegram.org/bot{token}"

    def call(self, method: str, payload: dict[str, Any] | None = None, timeout: int = 40) -> Any:
        request = urllib.request.Request(
            f"{self.base}/{method}",
            data=json.dumps(payload or {}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read())
        if not body.get("ok"):
            raise RuntimeError(body.get("description", "Telegram request failed"))
        return body.get("result")

    def send(self, chat_id: int, text: str, keyboard: list[list[dict[str, str]]] | None = None) -> None:
        payload: dict[str, Any] = {"chat_id": chat_id, "text": text[:4096]}
        if keyboard:
            payload["reply_markup"] = {"inline_keyboard": keyboard}
        self.call("sendMessage", payload)


def campaign_text(campaign: dict[str, Any], *, draft: bool = False) -> str:
    heading = "Campaign draft created" if draft else "Campaign suggestion"
    return (
        f"{heading} #{campaign['id']}\n\n"
        f"Objective: {campaign['objective']}\n"
        f"Cohort: {campaign['cohort']} · {campaign.get('service_family') or 'Service'}\n"
        f"Audience: {campaign.get('audience_count') or 0}\n"
        f"Offer: {campaign['offer']}\n"
        f"Expected planning value: ₹{(campaign.get('expected_value') or 0):,.0f}\n"
        f"Risk: {campaign.get('principal_risk') or 'Owner relevance review required'}\n\n"
        f"Message:\n{campaign['message']}"
    )


def weekly_text() -> str:
    snapshot = agent_runtime.latest_weekly_snapshot()
    if not snapshot:
        return "No weekly snapshot exists yet. Run a complete CRM analysis first."
    baseline = "Baseline import" if snapshot["baseline"] else "Incremental update"
    change = snapshot.get("revenue_change_pct")
    change_text = "No prior weekly revenue comparison" if change is None else f"Revenue change: {change:+.1f}%"
    period = ""
    if snapshot.get("period_start") and snapshot.get("period_end"):
        period = f"\nObserved visits: {snapshot['period_start']} to {snapshot['period_end']}"
    suggestions = snapshot.get("metrics", {}).get("suggested_campaigns", [])
    lines = [
        f"📊 Weekly growth snapshot · {baseline}{period}",
        "",
        f"• {snapshot['customers_visited']} customers visited",
        f"• {snapshot['appointment_count']} appointments appeared",
        f"• {snapshot['new_customers']} customers entered the snapshot",
        f"• {snapshot['relapsed_customers']} customers became at risk",
        f"• {snapshot['reactivated_customers']} at-risk customers returned",
        f"• Incremental revenue: ₹{snapshot['revenue']:,.0f}",
        f"• {change_text}",
        "",
        f"{len(suggestions)} campaign opportunities were suggested.",
    ]
    return "\n".join(lines)


class OwnerTelegramAgent:
    def __init__(self, api: TelegramAPI, owner_id: int):
        self.api = api
        self.owner_id = owner_id
        durable_history = agent_runtime.conversation_history(owner_id)
        self.history: deque[dict[str, Any]] = deque(durable_history, maxlen=8)
        self.active_campaign_id: int | None = next(
            (
                int(item["campaign_id"]) for item in reversed(durable_history)
                if item.get("campaign_id") is not None
            ),
            None,
        )

    def proposal_keyboard(self, campaign_id: int) -> list[list[dict[str, str]]]:
        return [[
            {"text": "Create draft", "callback_data": f"request_create:{campaign_id}"},
            {"text": "Reject", "callback_data": f"request_reject:{campaign_id}"},
        ]]

    def draft_keyboard(self, campaign_id: int) -> list[list[dict[str, str]]]:
        return [[
            {"text": "Approve for sending", "callback_data": f"request_approve:{campaign_id}"},
            {"text": "Reject", "callback_data": f"request_reject:{campaign_id}"},
        ]]

    def send_review_queue(self) -> None:
        campaigns = agent_runtime.list_campaigns("reviewable")
        if not campaigns:
            self.api.send(self.owner_id, "No campaign suggestion or draft currently needs your review.")
            return
        self.api.send(self.owner_id, f"{len(campaigns)} campaign items need your review.")
        for campaign in campaigns[:5]:
            if campaign["status"] == "suggested":
                self.api.send(self.owner_id, campaign_text(campaign), self.proposal_keyboard(campaign["id"]))
            else:
                self.api.send(self.owner_id, campaign_text(campaign, draft=True), self.draft_keyboard(campaign["id"]))

    def handle_message(self, message: dict[str, Any]) -> None:
        if message.get("chat", {}).get("type") != "private":
            return
        if (
            int(message.get("from", {}).get("id", 0)) != self.owner_id
            or int(message.get("chat", {}).get("id", 0)) != self.owner_id
        ):
            return
        text = (message.get("text") or "").strip()
        command = text.split(maxsplit=1)[0].casefold() if text.startswith("/") else ""
        if command in {"/start", "/help"}:
            self.api.send(
                self.owner_id,
                "I can explain weekly changes and campaign recommendations.\n\n"
                "Commands:\n/weekly — incremental snapshot\n/review — suggestions and drafts\n"
                "/help — this guide\n\nYou can also ask natural-language questions such as "
                "‘Why did customers relapse?’ or ‘Compare campaign #2 and #3’."
            )
            return
        if command == "/weekly":
            self.api.send(self.owner_id, weekly_text())
            return
        if command in {"/review", "/pending"}:
            self.send_review_queue()
            return

        action_match = re.fullmatch(
            r"\s*(create|approve|reject)\s+(?:campaign\s*)?#?(\d+)\s*", text, re.I
        )
        if action_match:
            action, campaign_id = action_match.group(1).casefold(), int(action_match.group(2))
            label = {"create": "Create this campaign draft?", "approve": "Grant final send permission?", "reject": "Reject this item?"}[action]
            token = agent_runtime.create_owner_confirmation(campaign_id, action)
            self.api.send(
                self.owner_id, f"{label} Campaign #{campaign_id}",
                [[
                    {"text": "Confirm", "callback_data": f"confirm:{token}"},
                    {"text": "Cancel", "callback_data": f"cancel:{token}"},
                ]],
            )
            return

        campaign_match = re.search(r"(?:campaign\s*)?#(\d+)|campaign\s+(\d+)", text, re.I)
        if campaign_match:
            self.active_campaign_id = int(campaign_match.group(1) or campaign_match.group(2))
        if re.search(r"\b(make|change|update|edit)\b", text, re.I) and self.active_campaign_id:
            try:
                proposal = agent_runtime.propose_campaign_change(self.active_campaign_id, text)
            except ValueError as exc:
                self.api.send(self.owner_id, str(exc))
                return
            self.api.send(
                self.owner_id,
                f"Proposed premium revision for Campaign #{self.active_campaign_id}:\n"
                f"Offer: {proposal['after']['offer']}\n\nApply this change?",
                [[
                    {"text": "Apply change", "callback_data": f"apply_change:{proposal['token']}"},
                    {"text": "Cancel", "callback_data": f"cancel_change:{proposal['token']}"},
                ]],
            )
            return

        result = answer_owner_question(text, list(self.history), self.active_campaign_id)
        answer = result["answer"]
        self.api.send(self.owner_id, answer)
        self.history.append({
            "role": "owner", "text": text[:500], "campaign_id": self.active_campaign_id,
        })
        self.history.append({
            "role": "assistant", "text": answer[:500], "campaign_id": self.active_campaign_id,
        })
        agent_runtime.record_conversation_turn(self.owner_id, "owner", text, self.active_campaign_id)
        agent_runtime.record_conversation_turn(self.owner_id, "assistant", answer, self.active_campaign_id)

    def handle_callback(self, callback: dict[str, Any]) -> None:
        callback_id = callback.get("id")
        callback_chat = callback.get("message", {}).get("chat", {})
        if (
            int(callback.get("from", {}).get("id", 0)) != self.owner_id
            or (callback_chat and (
                callback_chat.get("type") != "private"
                or int(callback_chat.get("id", 0)) != self.owner_id
            ))
        ):
            if callback_id:
                self.api.call("answerCallbackQuery", {"callback_query_id": callback_id, "text": "Not authorized"})
            return
        data = callback.get("data", "")
        action, _, value = data.partition(":")
        if action == "cancel":
            agent_runtime.cancel_owner_confirmation(value)
            self.api.call("answerCallbackQuery", {"callback_query_id": callback_id, "text": "Cancelled"})
            return
        if action == "cancel_change":
            agent_runtime.cancel_campaign_change(value)
            self.api.call("answerCallbackQuery", {"callback_query_id": callback_id, "text": "Cancelled"})
            return
        if action == "apply_change":
            campaign = agent_runtime.apply_campaign_change(value)
            self.api.send(self.owner_id, f"Campaign #{campaign['id']} was revised and remains ready for your review.")
            self.api.call("answerCallbackQuery", {"callback_query_id": callback_id, "text": "Revision applied"})
            return
        if action == "open_review":
            self.api.call("answerCallbackQuery", {"callback_query_id": callback_id})
            self.send_review_queue()
            return
        if action.startswith("request_"):
            requested = action.removeprefix("request_")
            campaign_id = int(value or 0)
            prompt = {
                "create": "Confirm creation of this exact campaign draft?",
                "approve": "Confirm final permission for this campaign to be sent?",
                "reject": "Confirm rejection of this campaign item?",
            }[requested]
            token = agent_runtime.create_owner_confirmation(campaign_id, requested)
            self.api.send(self.owner_id, f"{prompt} Campaign #{campaign_id}", [[
                {"text": "Confirm", "callback_data": f"confirm:{token}"},
                {"text": "Cancel", "callback_data": f"cancel:{token}"},
            ]])
            self.api.call("answerCallbackQuery", {"callback_query_id": callback_id})
            return
        if action == "confirm":
            decision, campaign = agent_runtime.consume_owner_confirmation(value)
            campaign_id = campaign["id"]
            if decision == "create":
                self.api.send(self.owner_id, campaign_text(campaign, draft=True), self.draft_keyboard(campaign_id))
            elif decision == "approve":
                readiness = campaign.get("delivery_readiness", "blocked")
                self.api.send(
                    self.owner_id,
                    f"Campaign #{campaign_id} has final owner permission. Delivery readiness: {readiness}. "
                    "No customer messages are sent automatically by this prototype.",
                )
            else:
                self.api.send(self.owner_id, f"Campaign #{campaign_id} was rejected.")
            self.api.call("answerCallbackQuery", {"callback_query_id": callback_id, "text": "Recorded"})

    def handle_update(self, update: dict[str, Any]) -> None:
        try:
            if update.get("message"):
                self.handle_message(update["message"])
            elif update.get("callback_query"):
                self.handle_callback(update["callback_query"])
        except ValueError as exc:
            self.api.send(self.owner_id, f"Action not recorded: {str(exc)[:240]}")
            callback_id = update.get("callback_query", {}).get("id")
            if callback_id:
                self.api.call(
                    "answerCallbackQuery",
                    {"callback_query_id": callback_id, "text": "Not recorded"},
                )


def run() -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    owner = os.environ.get("TELEGRAM_OWNER_CHAT_ID", "").strip()
    if not token or not owner:
        raise SystemExit("Set TELEGRAM_BOT_TOKEN and TELEGRAM_OWNER_CHAT_ID")
    api = TelegramAPI(token)
    webhook = api.call("getWebhookInfo")
    if webhook.get("url"):
        raise SystemExit("Telegram webhook is configured. Call deleteWebhook before using local polling.")
    agent = OwnerTelegramAgent(api, int(owner))
    offset: int | None = None
    print("Telegram owner agent is polling securely over outbound HTTPS.")
    while True:
        try:
            updates = api.call(
                "getUpdates",
                {"offset": offset, "timeout": 30, "allowed_updates": ["message", "callback_query"]},
                timeout=40,
            )
            for update in updates:
                update_id = int(update["update_id"])
                if agent_runtime.telegram_update_processed(update_id):
                    offset = update_id + 1
                    continue
                agent.handle_update(update)
                agent_runtime.mark_telegram_update_processed(update_id)
                offset = update_id + 1
        except KeyboardInterrupt:
            print("Telegram owner agent stopped.")
            return
        except (urllib.error.URLError, TimeoutError) as exc:
            print(f"Telegram connection interrupted; retrying: {exc}")
            time.sleep(3)
        except Exception as exc:
            print(f"Telegram update failed safely; retrying: {exc}")
            time.sleep(3)


if __name__ == "__main__":
    raise SystemExit("Telegram and notifier entry points are disabled in smbliveagent. Run python -m planning_files.server.")
    run()
