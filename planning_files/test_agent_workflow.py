from __future__ import annotations

import os
import sqlite3
import tempfile
import threading
import unittest
import urllib.request
import json
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import agent_runtime
from planning_files.server import service_family, validate_campaign_plan, validate_message_template
from planning_files.server import Handler
from planning_files.assistant_tools import OwnerAnalysisTools


CUSTOMERS = """customer_id,name
1,Aarav Shah
2,Maya Rao
"""

APPOINTMENTS = """transaction_id,customer_id,appointment_date,service,amount
1,1,2026-01-01,Haircut,1000
2,1,2026-02-01,Haircut,1000
3,2,2026-02-15,Facial,1500
"""


class AgentWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_data_dir = agent_runtime.DATA_DIR
        self.old_db_path = agent_runtime.DB_PATH
        agent_runtime.DATA_DIR = Path(self.temp_dir.name)
        agent_runtime.DB_PATH = Path(self.temp_dir.name) / "growth.sqlite3"

    def tearDown(self) -> None:
        agent_runtime.DATA_DIR = self.old_data_dir
        agent_runtime.DB_PATH = self.old_db_path
        self.temp_dir.cleanup()

    def run_without_vertex(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            return agent_runtime.run_agent(CUSTOMERS, APPOINTMENTS)

    def test_repeated_source_reuses_completed_run(self) -> None:
        first = self.run_without_vertex()
        second = self.run_without_vertex()

        self.assertEqual(first["run_id"], second["run_id"])
        self.assertTrue(second["idempotent_replay"])
        with sqlite3.connect(agent_runtime.DB_PATH) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM agent_runs").fetchone()[0], 1)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM cohort_snapshots").fetchone()[0], 2)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM campaigns").fetchone()[0], len(first["campaigns"]))
            self.assertEqual(con.execute("SELECT COUNT(*) FROM opportunities").fetchone()[0], len(first["opportunities"]))

    def test_completed_run_without_weekly_snapshot_is_rerun(self) -> None:
        first = self.run_without_vertex()
        with sqlite3.connect(agent_runtime.DB_PATH) as con:
            con.execute("DELETE FROM weekly_snapshots WHERE run_id=?", (first["run_id"],))

        second = self.run_without_vertex()

        self.assertNotEqual(first["run_id"], second["run_id"])
        self.assertNotIn("idempotent_replay", second)
        self.assertIsNotNone(second["weekly_snapshot"])

    def test_existing_database_receives_campaign_migration(self) -> None:
        with sqlite3.connect(agent_runtime.DB_PATH) as con:
            con.execute(
                """CREATE TABLE agent_runs (
                       id INTEGER PRIMARY KEY, started_at TEXT NOT NULL, completed_at TEXT,
                       status TEXT NOT NULL, customer_source_hash TEXT NOT NULL,
                       appointment_source_hash TEXT NOT NULL, summary_json TEXT, error TEXT
                   )"""
            )
            con.execute(
                """CREATE TABLE campaigns (
                       id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL,
                       status TEXT NOT NULL, cohort TEXT NOT NULL,
                       objective TEXT NOT NULL, offer TEXT NOT NULL,
                       channel TEXT NOT NULL, message TEXT NOT NULL,
                       source TEXT NOT NULL, created_at TEXT NOT NULL
                   )"""
            )
        con = agent_runtime.connect()
        con.close()
        with sqlite3.connect(agent_runtime.DB_PATH) as con:
            columns = {row[1] for row in con.execute("PRAGMA table_info(campaigns)")}
            indexes = {row[1] for row in con.execute("PRAGMA index_list(campaigns)")}
        self.assertIn("fingerprint", columns)
        self.assertIn("owner_decision", columns)
        self.assertIn("ux_campaign_active_fingerprint", indexes)
        with sqlite3.connect(agent_runtime.DB_PATH) as con:
            run_columns = {row[1] for row in con.execute("PRAGMA table_info(agent_runs)")}
            tables = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertIn("policy_version", run_columns)
        self.assertIn("trigger", run_columns)
        self.assertTrue({"opportunities", "agent_events", "run_campaigns", "campaign_recipients"}.issubset(tables))

    def test_run_builds_ranked_portfolio_and_proactive_inbox(self) -> None:
        result = self.run_without_vertex()
        selected = [item for item in result["opportunities"] if item["selected"]]

        self.assertGreaterEqual(len(result["campaigns"]), 1)
        self.assertLessEqual(len(result["campaigns"]), 3)
        available_types = {item["offer_type"] for item in result["opportunities"]}
        self.assertEqual(len({item["offer_type"] for item in selected}), min(len(available_types), len(selected)))
        self.assertTrue(all(campaign["delivery_readiness"] == "ready" for campaign in result["campaigns"]))
        self.assertFalse(any(item["kind"] == "safety" for item in result["agent_inbox"]))
        self.assertTrue(any(event["event_type"] == "portfolio_ranked" for event in result["growth_pulse"]))
        with sqlite3.connect(agent_runtime.DB_PATH) as con:
            self.assertGreater(con.execute("SELECT COUNT(*) FROM campaign_recipients").fetchone()[0], 0)

    def test_growth_pulse_contains_campaign_analysis_not_chat_interactions(self) -> None:
        result = self.run_without_vertex()
        agent_runtime.record_assistant_interaction(
            "Why was this campaign recommended?", "deterministic_fallback", ["campaigns"]
        )

        dashboard = agent_runtime.latest_dashboard()
        event_types = [event["event_type"] for event in dashboard["growth_pulse"]]

        self.assertNotIn("owner_question_answered", event_types)
        self.assertIn("portfolio_ranked", event_types)
        self.assertIn("campaign_prepared", event_types)
        self.assertEqual(event_types[-1], "run_completed")
        self.assertEqual(dashboard["run_id"], result["run_id"])

    def test_owner_can_edit_then_approve(self) -> None:
        result = self.run_without_vertex()
        campaign_id = result["recommended_campaign"]["id"]

        suggested = next(item for item in result["campaigns"] if item["id"] == campaign_id)
        self.assertEqual(suggested["status"], "suggested")
        created = agent_runtime.record_owner_decision(campaign_id, "create")
        self.assertEqual(created["status"], "awaiting_approval")
        self.assertIsNotNone(created["draft_created_at"])

        edited = agent_runtime.record_owner_decision(
            campaign_id, "edit", "Hi {{first_name}}, it is time to book your next visit. Reply to reserve a time."
        )
        self.assertEqual(edited["status"], "awaiting_approval")
        self.assertEqual(edited["owner_decision"], "edited")
        with self.assertRaisesRegex(ValueError, "unsupported price or discount"):
            agent_runtime.record_owner_decision(
                campaign_id, "edit", "Hi {{first_name}}, come back for 35% off. Reply to book."
            )

        approved = agent_runtime.record_owner_decision(campaign_id, "approve")
        self.assertEqual(approved["status"], "approved")
        self.assertIsNotNone(approved["send_authorized_at"])
        with self.assertRaisesRegex(ValueError, "already approved"):
            agent_runtime.record_owner_decision(campaign_id, "reject")

    def test_weekly_snapshot_reports_incremental_visits_and_cohort_transitions(self) -> None:
        weekly_appointments = """transaction_id,customer_id,appointment_date,service,amount
1,1,2026-01-01,Haircut,1000
2,1,2026-02-01,Haircut,1000
3,2,2026-01-10,Facial,1500
4,2,2026-02-10,Facial,1500
"""
        with mock.patch.dict(os.environ, {}, clear=True):
            first = agent_runtime.run_agent(CUSTOMERS, weekly_appointments)
        baseline = first["weekly_snapshot"]
        self.assertTrue(baseline["baseline"])
        self.assertEqual(baseline["customers_visited"], 2)

        with sqlite3.connect(agent_runtime.DB_PATH) as con:
            first_key = con.execute(
                "SELECT customer_key FROM cohort_snapshots WHERE run_id=? ORDER BY customer_key LIMIT 1",
                (first["run_id"],),
            ).fetchone()[0]
            con.execute(
                "UPDATE cohort_snapshots SET cohort='At risk' WHERE run_id=? AND customer_key=?",
                (first["run_id"], first_key),
            )
        updated_appointments = weekly_appointments + "5,1,2026-08-28,Haircut,1200\n"
        with mock.patch.dict(os.environ, {}, clear=True):
            second = agent_runtime.run_agent(CUSTOMERS, updated_appointments)
        weekly = second["weekly_snapshot"]
        self.assertFalse(weekly["baseline"])
        self.assertEqual(weekly["appointment_count"], 1)
        self.assertEqual(weekly["customers_visited"], 1)
        self.assertEqual(weekly["revenue"], 1200)
        self.assertEqual(weekly["relapsed_customers"], 1)
        self.assertEqual(weekly["reactivated_customers"], 1)
        self.assertGreaterEqual(len(weekly["metrics"]["suggested_campaigns"]), 1)

    def test_owner_assistant_context_contains_only_aggregate_data(self) -> None:
        result = self.run_without_vertex()
        campaign_id = result["recommended_campaign"]["id"]
        context = OwnerAnalysisTools().execute(
            "get_campaign_details", {"campaign_id": campaign_id},
        )
        encoded = json.dumps(context).casefold()
        self.assertIn(f'"id": {campaign_id}', encoded)
        self.assertNotIn("aarav", encoded)
        self.assertNotIn("maya", encoded)
        self.assertNotIn("customer_key", encoded)

    def test_guardrails_reject_policy_changes(self) -> None:
        envelope = {
            "cohort": "At risk",
            "objective": "Win back a lapsed regular",
            "offer": "Complimentary consultation",
            "channel": "WhatsApp",
            "message": "Hi {{first_name}}, we would love to see you again.",
            "service_family": "Haircut",
        }
        changed = {
            "cohort": envelope["cohort"],
            "objective": envelope["objective"],
            "offer": "20% off",
            "channel": envelope["channel"],
            "message": envelope["message"],
        }
        with self.assertRaisesRegex(ValueError, "fixed offer"):
            validate_campaign_plan(changed, envelope)

        unsupported_discount = {
            "cohort": envelope["cohort"],
            "objective": envelope["objective"],
            "offer": envelope["offer"],
            "channel": envelope["channel"],
            "message": "Hi {{first_name}}, come back for 20% off. Reply to book.",
        }
        with self.assertRaisesRegex(ValueError, "unsupported price or discount"):
            validate_campaign_plan(unsupported_discount, envelope)

    def test_message_contract_allows_only_first_name(self) -> None:
        self.assertEqual(
            validate_message_template("Hi {{first_name}}, welcome back. Reply to reserve a time."),
            "Hi {{first_name}}, welcome back. Reply to reserve a time.",
        )
        with self.assertRaisesRegex(ValueError, "exactly once"):
            validate_message_template("Hi Aarav, welcome back.")
        with self.assertRaisesRegex(ValueError, "exactly once"):
            validate_message_template("Hi {{first_name}}, call {{phone}}.")
        with self.assertRaisesRegex(ValueError, "approved channel"):
            validate_message_template("Hi {{first_name}}, welcome back.")
        with self.assertRaisesRegex(ValueError, "unsupported claim"):
            validate_message_template("Hi {{first_name}}, book online for a perfect look. Reply when ready.")

    def test_staff_specific_services_collapse_into_stable_families(self) -> None:
        self.assertEqual(service_family("HAIRCUT WOMAN BY ROHAN"), "Women's Haircut")
        self.assertEqual(service_family("HAIRCUT MEN WITH YASH"), "Men's Haircut")
        self.assertEqual(service_family("ROOT TOUCHUP STYLIST 4"), "Root Touch-up")

    def test_campaign_queue_and_decision_api(self):
        from fastapi.testclient import TestClient
        from live_agent.app import app
        result=self.run_without_vertex()
        cid=result['recommended_campaign']['id']
        with TestClient(app) as client:
            client.get('/')
            self.assertEqual(client.get('/api/campaigns',headers={'Origin':'null'}).status_code,403)
            queue=client.get('/api/campaigns').json()
            self.assertIn(cid,{c['id'] for c in queue['campaigns']})
            response=client.post(f'/api/campaigns/{cid}/decision',json={'action':'reject','expected_version':result['recommended_campaign']['version']},headers={'Origin':'http://testserver'})
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(response.json()['status'],'rejected')

    def test_uploaded_snapshot_endpoint_never_notifies(self):
        from fastapi.testclient import TestClient
        from live_agent.app import app
        with TestClient(app) as client, mock.patch('agent_runtime.notify_weekly_update') as notify:
            client.get('/')
            response=client.post('/api/run-agent',json={'customers_csv':CUSTOMERS,'appointments_csv':APPOINTMENTS},headers={'Origin':'http://testserver'})
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(response.json()['run_status'],'completed')
            notify.assert_not_called()

    def test_planning_endpoint_returns_background_job_without_notifying(self):
        import time
        from fastapi.testclient import TestClient
        from live_agent.app import app
        self.run_without_vertex()
        with TestClient(app) as client, mock.patch.dict(os.environ,{'PROACTIVE_PLANNER_ENABLED':'1'}), mock.patch('growth_agent.runtime.run_proactive_planning',return_value={'plan_id':12}), mock.patch('agent_runtime.notify_planning_update') as notify:
            client.get('/')
            result=client.post('/api/planning-runs',json={},headers={'Origin':'http://testserver'}).json()
            for _ in range(100):
                job=client.get('/api/jobs/'+result['job_id']).json()
                if job['status']!='running': break
                time.sleep(.01)
            self.assertEqual(job['status'],'completed')
            notify.assert_not_called()


if __name__ == "__main__":
    unittest.main()
