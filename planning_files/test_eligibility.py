from __future__ import annotations

import unittest

from growth_agent.eligibility import evaluate_customer, summarize


CAMPAIGN = {
    "cohort": "Service-cycle due",
    "service_family": "Hair Spa",
    "offer_type": "rebooking",
}

PROFILE = {
    "key": "customer:demo-1",
    "cohort": "Service-cycle due",
    "favourite": "Hair Spa",
    "visits": 4,
    "cycle": 40,
    "days_since": 38,
}


class EligibilityTests(unittest.TestCase):
    def test_due_customer_is_eligible_when_no_campaign_safety_rule_blocks_them(self) -> None:
        decision = evaluate_customer(PROFILE, campaign=CAMPAIGN)
        self.assertTrue(decision.analytical_eligible)
        self.assertTrue(decision.campaign_eligible)
        self.assertTrue(decision.delivery_eligible)
        self.assertIn("behavioural_rule_match", decision.included_reasons)

    def test_future_booking_and_overlap_are_explainable_exclusions(self) -> None:
        decision = evaluate_customer(
            PROFILE, campaign=CAMPAIGN, has_future_booking=True, has_active_overlap=True
        )
        self.assertFalse(decision.campaign_eligible)
        self.assertEqual(
            decision.exclusion_reasons[-2:], ["future_booking", "active_campaign_overlap"]
        )

    def test_summary_returns_only_aggregate_eligibility_information(self) -> None:
        eligible = evaluate_customer(PROFILE, campaign=CAMPAIGN)
        excluded = evaluate_customer(PROFILE, campaign=CAMPAIGN, has_future_booking=True)
        result = summarize([eligible, excluded])
        self.assertEqual(result["analytical_audience"], 2)
        self.assertEqual(result["delivery_eligible"], 1)
        self.assertEqual(result["suppression_breakdown"], {"future_booking": 1})


if __name__ == "__main__":
    unittest.main()
