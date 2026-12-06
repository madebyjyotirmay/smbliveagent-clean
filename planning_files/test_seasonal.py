from __future__ import annotations

import unittest
from datetime import date
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from growth_agent.seasonal import campaign_candidate, new_year_demo


class SeasonalCampaignTests(unittest.TestCase):
    def test_active_new_year_window_creates_a_service_relevant_candidate(self) -> None:
        event = new_year_demo(date(2027, 1, 1))
        analysis = {
            "_all_candidates": [
                {
                    "key": "customer:vip", "cohort": "VIP regular", "favourite": "Hair Spa",
                    "aov": 1800,
                },
                {
                    "key": "customer:unrelated", "cohort": "VIP regular", "favourite": "Facial",
                    "aov": 2000,
                },
                {
                    "key": "customer:new", "cohort": "One-time customer", "favourite": "Manicure",
                    "aov": 900,
                },
            ]
        }
        candidate = campaign_candidate(analysis, event, date(2026, 12, 6), rank=3)

        self.assertIsNotNone(candidate)
        assert candidate is not None
        self.assertEqual(candidate["offer_type"], "seasonal")
        self.assertEqual(candidate["audience_count"], 2)
        self.assertEqual(candidate["seasonal_event"]["days_until_event"], 26)
        self.assertEqual(candidate["eligible_cohorts"], [
            "Service-cycle due", "VIP regular", "Loyal regular", "One-time customer",
        ])

    def test_event_outside_window_does_not_create_a_candidate(self) -> None:
        event = new_year_demo(date(2027, 1, 1))
        self.assertIsNone(campaign_candidate({"_all_candidates": []}, event, date(2026, 8, 1), rank=3))

    def test_new_year_fixtures_calendar_campaign_and_dashboard_agree(self):
        import agent_runtime as runtime
        from tools.prepare_hackathon_demo import SOURCE, HISTORICAL_SNAPSHOTS, LIVE_SNAPSHOT, SEASONAL_CALENDAR
        from live_agent import context, tools
        from growth_agent.tools.privacy import assert_model_safe
        import asyncio
        from unittest.mock import AsyncMock

        with tempfile.TemporaryDirectory() as tmp, patch.multiple(
            runtime, DATA_DIR=Path(tmp), DB_PATH=Path(tmp)/'new-year.sqlite3',
        ), patch.dict('os.environ', {}, clear=True):
            (Path(tmp)/'seasonal_calendar.json').write_text(json.dumps(SEASONAL_CALENDAR))
            for snapshot in HISTORICAL_SNAPSHOTS:
                runtime.run_agent(
                    (SOURCE/snapshot/'customers.csv').read_text(),
                    (SOURCE/snapshot/'appointments.csv').read_text(),
                    materialize_campaigns=False,
                )
            result = runtime.run_agent(
                (SOURCE/LIVE_SNAPSHOT/'customers.csv').read_text(),
                (SOURCE/LIVE_SNAPSHOT/'appointments.csv').read_text(),
            )
            event = result['seasonal_events'][0]
            self.assertEqual(result['summary']['as_of_date'], '2026-12-06')
            self.assertEqual(event['event_name'], 'New Year')
            self.assertEqual(event['event_date'], '2027-01-01')
            self.assertEqual(event['days_until_event'], 26)
            self.assertEqual(event['planning_status'], 'active')
            campaign = next(c for c in result['campaigns'] if c['cohort']=='Seasonal: New Year')
            self.assertIn('New Year', campaign['offer'])
            self.assertIn('New Year', campaign['message'])
            self.assertEqual((campaign['audience_count'],campaign['eligible_count']), (48,28))
            selected = [item for item in result['opportunities'] if item['selected']]
            self.assertEqual([item['service_family'] for item in selected], ['Hair Spa','Facial','New Year'])
            with runtime.connect() as con:
                opportunity_id = con.execute('SELECT opportunity_id FROM campaigns WHERE id=?', (campaign['id'],)).fetchone()[0]
            self.assertEqual(opportunity_id, selected[2]['id'])
            weekly = result['weekly_snapshot']
            self.assertEqual((weekly['appointment_count'],weekly['new_customers'],weekly['reactivated_customers']), (24,12,6))
            self.assertEqual(weekly['metrics']['suggested_campaigns'][2]['service_family'], 'New Year')
            self.assertEqual(result['summary']['revenue'], 814600)
            self.assertNotIn('Navratri', json.dumps(result))
            sid = context.create()['id']
            facts = asyncio.run(tools.execute(sid,'get_weekly_snapshot',{},AsyncMock(),AsyncMock()))
            self.assertEqual(facts['seasonal_events'], result['seasonal_events'])
            assert_model_safe(facts)


if __name__ == "__main__":
    unittest.main()
