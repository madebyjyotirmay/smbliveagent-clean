from __future__ import annotations

import os
import sys
import tempfile
import types as pytypes
import unittest
from pathlib import Path
from unittest import mock

import agent_runtime
from planning_files.campaign_assistant import answer_owner_question
from planning_files.cloud_notifier import (
    _message,
    _planning_message,
    notify_planning_review,
    notify_weekly_snapshot,
)
from planning_files.telegram_agent import OwnerTelegramAgent


CUSTOMERS = """customer_id,name
1,Aarav Shah
2,Maya Rao
"""

APPOINTMENTS = """transaction_id,customer_id,appointment_date,service,amount
1,1,2026-01-01,Haircut,1000
2,1,2026-02-01,Haircut,1000
3,2,2026-02-15,Facial,1500
"""


class FakeTelegramAPI:
    def __init__(self):
        self.sent = []
        self.calls = []

    def send(self, chat_id, text, keyboard=None):
        self.sent.append({"chat_id": chat_id, "text": text, "keyboard": keyboard})

    def call(self, method, payload=None, timeout=40):
        self.calls.append({"method": method, "payload": payload, "timeout": timeout})
        return True


class FakeGenaiValue:
    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)


class FakeGenaiResponse:
    def __init__(self, *, text="", tool_name=None, tool_args=None):
        self.text = text
        part = FakeGenaiValue(
            text=text or None,
            function_call=(
                FakeGenaiValue(id="tool-call-1", name=tool_name, args=tool_args or {})
                if tool_name else None
            ),
        )
        self.candidates = [FakeGenaiValue(content=FakeGenaiValue(role="model", parts=[part]))]


class FakeGenaiModels:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def generate_content(self, **kwargs):
        self.requests.append(kwargs)
        return self.responses.pop(0)


class FakeGenaiClient:
    def __init__(self, responses):
        self.models = FakeGenaiModels(responses)

    def close(self):
        return None


def fake_google_modules(client):
    fake_types = pytypes.SimpleNamespace(
        FunctionDeclaration=FakeGenaiValue,
        HttpOptions=FakeGenaiValue,
        Content=FakeGenaiValue,
        Part=FakeGenaiValue,
        FunctionResponse=FakeGenaiValue,
        Tool=FakeGenaiValue,
        ToolConfig=FakeGenaiValue,
        FunctionCallingConfig=FakeGenaiValue,
        GenerateContentConfig=FakeGenaiValue,
        ThinkingConfig=FakeGenaiValue,
        AutomaticFunctionCallingConfig=FakeGenaiValue,
    )
    genai = pytypes.ModuleType("google.genai")
    genai.Client = lambda **_kwargs: client
    genai.types = fake_types
    google = pytypes.ModuleType("google")
    google.genai = genai
    return {"google": google, "google.genai": genai}


class TelegramAssistantTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_data_dir, self.old_db_path = agent_runtime.DATA_DIR, agent_runtime.DB_PATH
        agent_runtime.DATA_DIR = Path(self.temp_dir.name)
        agent_runtime.DB_PATH = Path(self.temp_dir.name) / "growth.sqlite3"
        with mock.patch.dict(os.environ, {}, clear=True):
            self.snapshot = agent_runtime.run_agent(CUSTOMERS, APPOINTMENTS)
        self.campaign_id = self.snapshot["recommended_campaign"]["id"]
        self.api = FakeTelegramAPI()
        self.agent = OwnerTelegramAgent(self.api, 7013844017)

    def tearDown(self):
        agent_runtime.DATA_DIR, agent_runtime.DB_PATH = self.old_data_dir, self.old_db_path
        self.temp_dir.cleanup()

    def callback(self, data):
        self.agent.handle_callback({"id": "callback-1", "from": {"id": 7013844017}, "data": data})

    def test_non_owner_message_is_ignored(self):
        self.agent.handle_message({
            "chat": {"id": 99, "type": "private"}, "from": {"id": 99}, "text": "/weekly",
        })
        self.assertEqual(self.api.sent, [])

    def test_weekly_command_returns_incremental_snapshot(self):
        self.agent.handle_message({
            "chat": {"id": 7013844017, "type": "private"},
            "from": {"id": 7013844017}, "text": "/weekly",
        })
        self.assertIn("Weekly growth snapshot", self.api.sent[-1]["text"])
        self.assertNotIn("Aarav", self.api.sent[-1]["text"])

    def test_callback_requires_creation_then_send_permission(self):
        create_token = agent_runtime.create_owner_confirmation(self.campaign_id, "create")
        self.callback(f"confirm:{create_token}")
        created = next(item for item in agent_runtime.list_campaigns("all") if item["id"] == self.campaign_id)
        self.assertEqual(created["status"], "awaiting_approval")
        self.assertIn("Campaign draft created", self.api.sent[-1]["text"])

        approve_token = agent_runtime.create_owner_confirmation(self.campaign_id, "approve")
        self.callback(f"confirm:{approve_token}")
        approved = next(item for item in agent_runtime.list_campaigns("all") if item["id"] == self.campaign_id)
        self.assertEqual(approved["status"], "approved")
        self.assertIn("final owner permission", self.api.sent[-1]["text"])

    def test_confirmation_is_rejected_if_campaign_changes(self):
        agent_runtime.record_owner_decision(self.campaign_id, "create")
        token = agent_runtime.create_owner_confirmation(self.campaign_id, "approve")
        agent_runtime.record_owner_decision(
            self.campaign_id,
            "edit",
            "Hi {{first_name}}, it is time for your next visit. Reply to reserve a time.",
        )
        with self.assertRaisesRegex(ValueError, "changed after confirmation"):
            agent_runtime.consume_owner_confirmation(token)

    def test_assistant_returns_only_availability_notice_without_vertex(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            result = answer_owner_question("What happened this week?")
        self.assertEqual(result["source"], "gemini_unavailable")
        self.assertIn("can’t access the Gemini analysis agent", result["answer"])
        self.assertNotIn("customers visited", result["answer"])

    def test_gemini_routes_bare_what_changed_to_weekly_tool(self):
        client = FakeGenaiClient([
            FakeGenaiResponse(tool_name="get_weekly_snapshot", tool_args={}),
            FakeGenaiResponse(text="The latest increment had verified weekly movement."),
        ])
        with mock.patch.dict(os.environ, {"GOOGLE_CLOUD_PROJECT": "test-project"}, clear=True), \
             mock.patch.dict(sys.modules, fake_google_modules(client)):
            result = answer_owner_question("What changed?")

        self.assertIn("Vertex AI Gemini", result["source"])
        self.assertEqual(result["tools"], ["get_weekly_snapshot"])
        self.assertIn("verified weekly movement", result["answer"])
        self.assertEqual(len(client.models.requests), 2)

    def test_assistant_does_not_explain_planning_value_without_vertex(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            result = answer_owner_question("Tell me about how expected planning value is calculated")
        self.assertEqual(result["source"], "gemini_unavailable")
        self.assertNotIn("18%", result["answer"])

    def test_owner_can_propose_and_confirm_a_premium_campaign_revision_in_chat(self):
        self.agent.handle_message({
            "chat": {"id": 7013844017, "type": "private"},
            "from": {"id": 7013844017},
            "text": f"Make campaign #{self.campaign_id} more premium and remove discounts",
        })
        sent = self.api.sent[-1]
        self.assertIn("Proposed premium revision", sent["text"])
        callback = sent["keyboard"][0][0]["callback_data"]
        self.callback(callback)

        campaign = next(item for item in agent_runtime.list_campaigns("all") if item["id"] == self.campaign_id)
        self.assertEqual(campaign["owner_decision"], "assistant_revision")
        self.assertIn("Priority booking", campaign["offer"])

    def test_campaign_question_requires_gemini_instead_of_local_answer(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            result = answer_owner_question(f"Why is campaign #{self.campaign_id} eligible?")
        self.assertEqual(result["source"], "gemini_unavailable")
        self.assertNotIn("Eligibility basis", result["answer"])

    def test_active_campaign_context_is_restored_after_bot_restart(self):
        agent_runtime.record_conversation_turn(
            7013844017, "owner", f"Why campaign #{self.campaign_id}?", self.campaign_id,
        )
        agent_runtime.record_conversation_turn(
            7013844017, "assistant", "I inspected that campaign.", self.campaign_id,
        )
        restored = OwnerTelegramAgent(FakeTelegramAPI(), 7013844017)
        self.assertEqual(restored.active_campaign_id, self.campaign_id)

    def test_cloud_notification_is_disabled_without_configuration(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            delivered = notify_weekly_snapshot(self.snapshot["weekly_snapshot"], self.snapshot["campaigns"])
        self.assertFalse(delivered)

    def test_cloud_notification_reports_missing_configuration_without_secrets(self):
        from planning_files.cloud_notifier import configuration_error

        with mock.patch.dict(os.environ, {"CLOUD_RUN_NOTIFY_URL": "https://notifier.example.run.app"}, clear=True):
            diagnostic = configuration_error()

        self.assertEqual(
            diagnostic,
            "missing CLOUD_RUN_NOTIFY_SECRET, CLOUD_RUN_CALLER_SERVICE_ACCOUNT",
        )

    def test_proactive_run_exposes_notification_failure_to_the_dashboard(self):
        environment = {
            "CLOUD_RUN_NOTIFY_URL": "https://notifier.example.run.app",
            "CLOUD_RUN_NOTIFY_SECRET": "shared-secret",
            "CLOUD_RUN_CALLER_SERVICE_ACCOUNT": "caller@example.iam.gserviceaccount.com",
        }
        result = {"weekly_snapshot": self.snapshot["weekly_snapshot"], "campaigns": []}
        with mock.patch.dict(os.environ, environment, clear=True), \
             mock.patch("planning_files.cloud_notifier.notify_weekly_snapshot", return_value=False):
            delivered = agent_runtime.notify_weekly_update(result)

        self.assertFalse(delivered)
        self.assertNotIn("notification", result)

    def test_cloud_notification_counts_all_reviewable_campaign_statuses(self):
        message = _message(
            self.snapshot["weekly_snapshot"],
            [{"status": "suggested"}, {"status": "awaiting_approval"}, {"status": "approved"}],
        )
        self.assertIn(
            "Campaigns awaiting review: 2 (suggested: 1; drafts awaiting approval: 1)",
            message,
        )

    def test_planning_notification_combines_customer_and_gemini_facts(self):
        message = _planning_message(
            self.snapshot["weekly_snapshot"],
            [{
                "id": 17,
                "objective": "Bring due Hair Spa customers back",
                "expected_value": 18360,
                "principal_risk": "Offer may not create urgency",
            }],
            {"plan_id": 9, "summary": "Prioritize the strongest rebooking opportunity."},
        )

        self.assertIn("📊 Latest customer data", message)
        self.assertIn(f"Snapshot #{self.snapshot['weekly_snapshot']['run_id']}", message)
        self.assertIn("🧠 New Gemini campaign review", message)
        self.assertIn("Plan #9", message)
        self.assertIn("Campaigns proposed: 1", message)
        self.assertIn("#17: Bring due Hair Spa customers back", message)
        self.assertIn("expected value ₹18,360", message)

    def test_planning_notification_uses_plan_specific_event_id(self):
        response = mock.MagicMock()
        response.status = 200
        response.__enter__.return_value = response
        environment = {
            "CLOUD_RUN_NOTIFY_URL": "https://notifier.example.run.app",
            "CLOUD_RUN_NOTIFY_SECRET": "shared-secret",
            "CLOUD_RUN_CALLER_SERVICE_ACCOUNT": "caller@example.iam.gserviceaccount.com",
        }
        campaign = {"id": 17, "objective": "Win back customers", "status": "suggested"}
        with mock.patch.dict(os.environ, environment, clear=True), \
             mock.patch("planning_files.cloud_notifier._identity_token", return_value="short-lived-token"), \
             mock.patch("planning_files.cloud_notifier.urllib.request.urlopen", return_value=response) as urlopen:
            delivered = notify_planning_review(
                self.snapshot["weekly_snapshot"], [campaign],
                {"plan_id": 9, "summary": "One proposal is ready."},
            )

        self.assertTrue(delivered)
        request = urlopen.call_args.args[0]
        payload = __import__("json").loads(request.data)
        self.assertEqual(payload["event_id"], "planning-run-9")
        self.assertIn("📊 Latest customer data", payload["text"])
        self.assertIn("🧠 New Gemini campaign review", payload["text"])

    def test_cloud_notification_uses_audience_restricted_identity_token(self):
        response = mock.MagicMock()
        response.status = 200
        response.__enter__.return_value = response
        completed = mock.Mock(stdout="short-lived-token\n")
        environment = {
            "CLOUD_RUN_NOTIFY_URL": "https://notifier.example.run.app",
            "CLOUD_RUN_NOTIFY_SECRET": "shared-secret",
            "CLOUD_RUN_CALLER_SERVICE_ACCOUNT": "caller@example.iam.gserviceaccount.com",
        }
        with mock.patch.dict(os.environ, environment, clear=True), \
             mock.patch("planning_files.cloud_notifier.subprocess.run", return_value=completed) as run, \
             mock.patch("planning_files.cloud_notifier.urllib.request.urlopen", return_value=response) as urlopen:
            delivered = notify_weekly_snapshot(self.snapshot["weekly_snapshot"], self.snapshot["campaigns"])

        self.assertTrue(delivered)
        self.assertEqual(
            run.call_args.args[0],
            [
                "gcloud", "auth", "print-identity-token",
                "--impersonate-service-account=caller@example.iam.gserviceaccount.com",
                "--audiences=https://notifier.example.run.app",
            ],
        )
        request = urlopen.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer short-lived-token")


if __name__ == "__main__":
    unittest.main()
