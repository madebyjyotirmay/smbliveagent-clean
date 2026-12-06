-- The autonomous agent runs this query after it persists customer_features.
-- SQLite NTILE(5) marks the highest-revenue 20% as VIP candidates.
WITH ranked_features AS (
  SELECT f.*,
         NTILE(5) OVER (ORDER BY lifetime_revenue DESC) AS spend_quintile
  FROM customer_features AS f
  WHERE f.run_id = :run_id
)
INSERT INTO cohort_snapshots (run_id, customer_key, cohort, action, offer_type)
SELECT
  :run_id,
  customer_key,
  CASE
    WHEN visits = 1 AND days_since_last_visit >= 14 THEN 'One-time customer'
    WHEN days_since_last_visit >= service_cycle_days * 1.35 THEN 'At risk'
    WHEN days_since_last_visit >= service_cycle_days * 0.85 THEN 'Service-cycle due'
    WHEN spend_quintile = 1 AND visits >= 3 THEN 'VIP regular'
    WHEN visits >= 4 THEN 'Loyal regular'
    ELSE 'Growing customer'
  END AS cohort,
  CASE
    WHEN visits = 1 AND days_since_last_visit >= 14 THEN 'Invite a second visit'
    WHEN days_since_last_visit >= service_cycle_days * 1.35 THEN 'Win back a lapsed regular'
    WHEN days_since_last_visit >= service_cycle_days * 0.85 THEN 'Prompt a timely rebooking'
    WHEN spend_quintile = 1 AND visits >= 3 THEN 'Protect their routine with a premium pack'
    WHEN visits >= 4 THEN 'Offer a prepaid same-service pack'
    ELSE 'Suggest a complementary service'
  END AS action,
  CASE
    WHEN visits = 1 AND days_since_last_visit >= 14 THEN 'second_visit'
    WHEN days_since_last_visit >= service_cycle_days * 1.35 THEN 'win_back'
    WHEN days_since_last_visit >= service_cycle_days * 0.85 THEN 'rebooking'
    WHEN spend_quintile = 1 AND visits >= 3 THEN 'membership'
    WHEN visits >= 4 THEN 'service_pack'
    ELSE 'cross_sell'
  END AS offer_type
FROM ranked_features;
