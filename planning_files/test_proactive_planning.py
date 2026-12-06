from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import agent_runtime
from planning_files.assistant_tools import OwnerAnalysisTools
from growth_agent.config import PlanningConfig
from growth_agent.contracts import (
    CritiqueReport, GrowthPlanDraft, Hypothesis, InitiativeDraft, Observation,
    PlanDecision, PlanningRequest, TriggerType,
)
from growth_agent.orchestrator import PlanningOrchestrator
from growth_agent.prompts import PLANNER_SYSTEM, PLANNER_VERSION, REPAIR_SYSTEM
from growth_agent.repositories import PlanningRepository
from growth_agent.tools import PlanningToolRegistry
from growth_agent.tools.privacy import assert_model_safe
from growth_agent.errors import InvalidModelOutput, PrivacyBoundaryError


def crm_fixture(count: int = 12) -> tuple[str, str]:
    customers = ["customer_id,name,phone,email"]
    appointments = ["transaction_id,customer_id,appointment_date,service,amount"]
    for index in range(1, count + 1):
        customers.append(f"{index},Customer {index},900000{index:04d},customer{index}@example.test")
        appointments.append(f"{index},{index},2026-08-01,Haircut,1000")
    return "\n".join(customers), "\n".join(appointments)


class EmptyCritic:
    def review(self, plan, brief, evidence):
        return CritiqueReport(recommendation="proceed_to_validation", strengths=[], issues=[])


class EvidenceDrivenPlanner:
    def investigate(self, brief, registry, repository):
        listed = registry.execute(
            "list_growth_opportunities",
            {"status": "policy_eligible", "limit": 12, "objectives": []},
        )
        repository.record_tool_result(brief.planning_run_id, 1, "call-list", {}, listed)
        opportunity = listed.data["opportunities"][0]
        inspected = registry.execute(
            "inspect_opportunity", {"opportunity_id": opportunity["opportunity_id"]}
        )
        repository.record_tool_result(
            brief.planning_run_id, 2, "call-inspect",
            {"opportunity_id": opportunity["opportunity_id"]}, inspected,
        )
        behavior = registry.execute(
            "sample_customer_behavior_profiles",
            {
                "opportunity_id": opportunity["opportunity_id"],
                "sample_strategy": "stratified",
                "dimensions": ["visit_frequency", "cycle_position", "value_band"],
                "limit": 10,
            },
        )
        repository.record_tool_result(
            brief.planning_run_id, 3, "call-behavior",
            {"opportunity_id": opportunity["opportunity_id"]}, behavior,
        )
        return GrowthPlanDraft(
            plan_version="growth-plan-v1",
            executive_summary="One bounded initiative is ready for owner review.",
            observations=[Observation(
                claim="A policy-eligible opportunity has inspectable behavioral variation.",
                evidence_refs=[inspected.result_id, behavior.result_id], confidence="high",
            )],
            hypotheses=[Hypothesis(
                id="H1", statement="A timely reminder may increase bookings.",
                evidence_for=[inspected.result_id], evidence_against=[],
                test="Compare booked appointments during the next 14 days with the prior period.",
            )],
            decision=PlanDecision.ACT,
            initiatives=[InitiativeDraft(
                rank=1, opportunity_id=opportunity["opportunity_id"],
                objective=opportunity["objective"], offer_id=opportunity["eligible_offer_ids"][0],
                dependencies=[], rationale="The aggregate cohort is large enough and policy eligible.",
                success_metric="Relevant service bookings", observation_days=14,
                stop_conditions=["Stop if contact policy changes"],
                principal_risks=["Recommendation relevance"],
                message_template=(
                    "Hi {{first_name}}, your Haircut rhythm is coming up. "
                    "Reply to reserve a suitable time."
                ),
            )],
            rejected_opportunities=[], owner_questions=[],
            next_review_trigger={"type": "date", "value": "2026-09-11"},
        )

    def repair(self, *args, **kwargs):
        raise AssertionError(f"A valid plan should not require repair: {args[2]}")


class SeasonalEvidencePlanner:
    def investigate(self, brief, registry, repository):
        generated = registry.execute(
            "seasonal_policy_generator", {"event_status": "active", "limit": 3},
        )
        repository.record_tool_result(brief.planning_run_id, 1, "call-seasonal", {}, generated)
        opportunity = generated.data["opportunities"][0]
        inspected = registry.execute(
            "inspect_opportunity", {"opportunity_id": opportunity["opportunity_id"]},
        )
        repository.record_tool_result(
            brief.planning_run_id, 2, "call-seasonal-inspect",
            {"opportunity_id": opportunity["opportunity_id"]}, inspected,
        )
        return GrowthPlanDraft(
            plan_version="growth-plan-v1",
            executive_summary="One seasonal campaign is ready for owner review.",
            observations=[Observation(
                claim="An active seasonal event has a policy-eligible audience.",
                evidence_refs=[generated.result_id, inspected.result_id], confidence="high",
            )],
            hypotheses=[Hypothesis(
                id="H1", statement="Early festive planning may increase seasonal bookings.",
                evidence_for=[generated.result_id], evidence_against=[],
                test="Compare seasonal bookings during the next 14 days with the prior period.",
            )],
            decision=PlanDecision.ACT,
            initiatives=[InitiativeDraft(
                rank=1, opportunity_id=opportunity["opportunity_id"],
                objective=opportunity["objective"],
                offer_id=opportunity["eligible_offer_ids"][0], dependencies=[],
                rationale="The local seasonal policy found an active event and eligible audience.",
                success_metric="Seasonal service bookings", observation_days=14,
                stop_conditions=["Stop when the seasonal booking window closes"],
                principal_risks=opportunity["principal_risks"],
                message_template=(
                    "Hi {{first_name}}, plan your festive Haircut early with a complimentary "
                    "finishing touch. Reply on WhatsApp to reserve a suitable time."
                ),
            )],
            rejected_opportunities=[], owner_questions=[],
            next_review_trigger={"type": "date", "value": "2026-08-16"},
        )

    def repair(self, *args, **kwargs):
        raise AssertionError(f"A valid seasonal plan should not require repair: {args[2]}")


class ProactivePlanningTests(unittest.TestCase):
    def test_planner_prompt_enumerates_terminal_and_tool_contracts(self):
        required_plan_fields = {
            "plan_version", "executive_summary", "observations", "hypotheses", "decision",
            "initiatives", "rejected_opportunities", "owner_questions", "next_review_trigger",
        }
        for field in required_plan_fields:
            self.assertIn(f"`{field}`", PLANNER_SYSTEM)
        for tool in (
            "get_business_snapshot", "compare_business_periods", "list_growth_opportunities",
            "run_opportunity_analysis", "seasonal_policy_generator", "inspect_opportunity",
            "get_campaign_history", "sample_customer_behavior_profiles",
        ):
            self.assertIn(f"`{tool}`", PLANNER_SYSTEM)
        self.assertIn("Investigation is finished only when", PLANNER_SYSTEM)
        self.assertIn("exactly the nine top-level fields", REPAIR_SYSTEM)
        self.assertEqual(PLANNER_VERSION, "planner-v3-explicit-contract")

    def test_growth_plan_contract_logs_structural_mismatch(self):
        invalid = {
            "plan_version": "growth-plan-v1",
            "executive_summary": "Incomplete output",
            "decision": "act",
            "initiatives": [],
            "campaigns": [],
        }

        with self.assertLogs("growth_agent.contracts", level="ERROR") as captured:
            with self.assertRaisesRegex(InvalidModelOutput, "missing fields: hypotheses"):
                GrowthPlanDraft.from_dict(invalid)

        diagnostic = "\n".join(captured.output)
        self.assertIn("missing=", diagnostic)
        self.assertIn("unexpected=['campaigns']", diagnostic)
        self.assertNotIn("Incomplete output", diagnostic)

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_data_dir, self.old_db_path = agent_runtime.DATA_DIR, agent_runtime.DB_PATH
        agent_runtime.DATA_DIR = Path(self.temp_dir.name)
        agent_runtime.DB_PATH = Path(self.temp_dir.name) / "growth.sqlite3"
        customers, appointments = crm_fixture()
        with mock.patch.dict(os.environ, {}, clear=True):
            self.snapshot = agent_runtime.run_agent(customers, appointments)

    def tearDown(self):
        agent_runtime.DATA_DIR, agent_runtime.DB_PATH = self.old_data_dir, self.old_db_path
        self.temp_dir.cleanup()

    def test_tools_release_aggregates_without_customer_identifiers(self):
        registry = PlanningToolRegistry(agent_runtime.DB_PATH, self.snapshot["run_id"], 10)
        self.assertIn("run_opportunity_analysis", registry.names)
        self.assertIn("seasonal_policy_generator", registry.names)
        result = registry.execute(
            "get_business_snapshot",
            {"period": "latest_complete", "include": ["revenue", "visits", "cohorts", "services"]},
        )
        encoded = json.dumps(result.model_payload()).casefold()
        self.assertNotIn("customer_key", encoded)
        self.assertNotIn("@example.test", encoded)
        self.assertEqual(result.data["visits"]["customer_count"], 12)

        opportunities = registry.execute(
            "list_growth_opportunities",
            {"status": "policy_eligible", "limit": 12, "objectives": []},
        )
        self.assertEqual(opportunities.data["opportunities"][0]["audience_count"], 12)
        synonym_filter = registry.execute(
            "list_growth_opportunities",
            {"status": "policy_eligible", "limit": 12, "objectives": ["retention", "reactivation"]},
        )
        self.assertGreater(len(synonym_filter.data["opportunities"]), 0)
        self.assertTrue(any("objective label" in warning for warning in synonym_filter.warnings))
        analyzed = registry.execute("run_opportunity_analysis", {"limit": 12})
        self.assertEqual(analyzed.data["analysis_engine"], "local_python_deterministic_v1")
        self.assertEqual(
            [item["opportunity_id"] for item in analyzed.data["opportunities"]],
            [item["opportunity_id"] for item in opportunities.data["opportunities"]],
        )
        opportunity_id = opportunities.data["opportunities"][0]["opportunity_id"]
        profiles = registry.execute(
            "sample_customer_behavior_profiles",
            {
                "opportunity_id": opportunity_id, "sample_strategy": "stratified",
                "dimensions": ["visit_frequency", "cycle_position", "value_band"], "limit": 10,
            },
        )
        self.assertEqual(profiles.data["sampled_count"], 10)
        self.assertTrue(all(
            item["profile_ref"].startswith("profile_") for item in profiles.data["profiles"]
        ))
        profile_json = json.dumps(profiles.model_payload()).casefold()
        self.assertNotIn("customer 1", profile_json)
        self.assertNotIn("@example.test", profile_json)
        self.assertNotIn("customer_key", profile_json)
        self.assertNotIn("900000", profile_json)

    def test_privacy_boundary_fails_closed(self):
        with self.assertRaises(PrivacyBoundaryError):
            assert_model_safe({"customer_key": "customer_id:1"})
        with self.assertRaises(PrivacyBoundaryError):
            assert_model_safe({"summary": "Contact customer@example.test"})

    def test_orchestrator_persists_plan_and_materializes_campaign(self):
        repository = PlanningRepository(agent_runtime.DB_PATH)
        config = PlanningConfig(enabled=True, minimum_group_size=10)
        orchestrator = PlanningOrchestrator(
            repository, config=config, planner=EvidenceDrivenPlanner(), critic=EmptyCritic(),
        )
        result = orchestrator.run(PlanningRequest(
            trigger_type=TriggerType.MONDAY_REVIEW,
            snapshot_id=self.snapshot["run_id"], force_review=True,
        ))
        self.assertEqual(result.status, "awaiting_owner", result.summary)
        self.assertEqual(len(result.campaign_ids), 1)
        detail = repository.get_plan(result.plan_id)
        inspection = next(
            call["result"] for call in detail["tool_calls"]
            if call["tool_name"] == "inspect_opportunity"
        )
        self.assertEqual(inspection["consent"]["status"], "assumed_for_all_demo_customers")
        self.assertEqual(inspection["capacity"]["status"], "not_required_for_demo")
        self.assertEqual(inspection["economics"]["status"], "not_required_for_demo")
        campaign = next(
            item for item in agent_runtime.list_campaigns("all")
            if item["id"] == result.campaign_ids[0]
        )
        self.assertEqual(campaign["status"], "suggested")
        plans = repository.list_plans()
        self.assertEqual(plans[0]["decision"], "act")
        self.assertEqual(detail["plan"]["decision"], "act")
        self.assertEqual(len(detail["tool_calls"]), 3)
        self.assertNotIn("customer_key", json.dumps(detail["tool_calls"]).casefold())
        self.assertEqual(repository.latest_plan(self.snapshot["run_id"])["id"], result.plan_id)
        owner_tools = OwnerAnalysisTools()
        campaign_context = owner_tools.execute(
            "get_campaign_planning_context", {"campaign_id": result.campaign_ids[0]},
        )
        self.assertTrue(campaign_context["available"])
        self.assertEqual(campaign_context["plan"]["plan_id"], result.plan_id)
        self.assertEqual(
            campaign_context["initiative"]["opportunity_id"],
            detail["initiatives"][0]["opportunity_id"],
        )
        inspected_evidence = owner_tools.execute("get_inspected_opportunity_evidence", {
            "plan_id": result.plan_id,
            "opportunity_id": detail["initiatives"][0]["opportunity_id"],
        })
        self.assertTrue(inspected_evidence["available"])
        self.assertIn(
            "inspect_opportunity",
            [item["tool_name"] for item in inspected_evidence["evidence"]],
        )
        review = owner_tools.execute("get_plan_review_results", {"plan_id": result.plan_id})
        self.assertTrue(review["available"])
        self.assertTrue(review["validation"]["valid"])
        with repository.connect() as con:
            self.assertEqual(
                con.execute("SELECT COUNT(*) FROM planning_tool_calls WHERE plan_id=?", (result.plan_id,)).fetchone()[0],
                3,
            )
            self.assertEqual(
                con.execute("SELECT COUNT(*) FROM plan_initiatives WHERE plan_id=?", (result.plan_id,)).fetchone()[0],
                1,
            )

    def test_same_snapshot_recalls_existing_valid_plan(self):
        repository = PlanningRepository(agent_runtime.DB_PATH)
        orchestrator = PlanningOrchestrator(
            repository, config=PlanningConfig(enabled=True, minimum_group_size=10),
            planner=EvidenceDrivenPlanner(), critic=EmptyCritic(),
        )
        first = orchestrator.run(PlanningRequest(
            trigger_type=TriggerType.MONDAY_REVIEW, snapshot_id=self.snapshot["run_id"], force_review=True,
        ))
        second = orchestrator.run(PlanningRequest(
            trigger_type=TriggerType.MONDAY_REVIEW, snapshot_id=self.snapshot["run_id"],
        ))
        self.assertEqual(second.status, "recalled", second.summary)
        self.assertEqual(second.plan_id, first.plan_id)

    def test_seasonal_generator_materializes_a_campaign(self):
        calendar = {
            "events": [{
                "event_id": "festival-demo-2026", "name": "Festival Demo",
                "event_date": "2026-08-20", "minimum_lead_days": 14,
                "maximum_lead_days": 28, "relevant_services": ["Haircut"],
                "themes": ["priority_festive_slots"],
            }]
        }
        (Path(self.temp_dir.name) / "seasonal_calendar.json").write_text(json.dumps(calendar))
        with agent_runtime.connect() as con:
            con.execute(
                """UPDATE cohort_snapshots
                      SET cohort='One-time customer',action='Invite a second visit',offer_type='second_visit'
                    WHERE run_id=?""",
                (self.snapshot["run_id"],),
            )
            con.commit()

        repository = PlanningRepository(agent_runtime.DB_PATH)
        orchestrator = PlanningOrchestrator(
            repository, config=PlanningConfig(enabled=True, minimum_group_size=10),
            planner=SeasonalEvidencePlanner(), critic=EmptyCritic(),
        )
        result = orchestrator.run(PlanningRequest(
            trigger_type=TriggerType.MONDAY_REVIEW,
            snapshot_id=self.snapshot["run_id"], force_review=True,
        ))
        self.assertEqual(result.status, "awaiting_owner", result.summary)
        self.assertEqual(len(result.campaign_ids), 1)
        campaign = next(
            item for item in agent_runtime.list_campaigns("all")
            if item["id"] == result.campaign_ids[0]
        )
        self.assertEqual(campaign["cohort"], "Seasonal: Festival Demo")
        self.assertEqual(campaign["offer_id"], "seasonal-priority-value-add-v1")
        self.assertEqual(campaign["audience_count"], 12)
        detail = repository.get_plan(result.plan_id)
        opportunity_id = detail["initiatives"][0]["opportunity_id"]
        evidence = OwnerAnalysisTools().execute("get_inspected_opportunity_evidence", {
            "plan_id": result.plan_id, "opportunity_id": opportunity_id,
        })
        seasonal_events = [
            item["result"]["seasonal_event"]
            for item in evidence["evidence"]
            if item["tool_name"] == "inspect_opportunity"
        ]
        self.assertEqual(seasonal_events[0]["event_date"], "2026-08-20")
        self.assertEqual(seasonal_events[0]["themes"], ["priority_festive_slots"])


if __name__ == "__main__":
    unittest.main()
