-- Every query starts with "-- name: <query_name>". helpers.py runs them by name.
-- Postgres (Neon). helpers.py sets the search_path to this project's schema, so use bare table names.
-- A failed experience = late supplier cancel (under 24 h), partner no-show or invalid ticket at the gate.

-- name: kpi_summary
SELECT COALESCE(city, 'All') AS city,
       COUNT(*) AS bookings,
       SUM(gmv_inr) AS gmv_inr,
       ROUND(1000.0 * COUNT(*) FILTER (WHERE outcome IN ('late_cancel', 'no_show', 'invalid_ticket')) / COUNT(*), 1) AS failed_per_1000,
       ROUND(1000.0 * COUNT(*) FILTER (WHERE outcome = 'late_cancel') / COUNT(*), 1) AS late_cancel_per_1000,
       ROUND(1000.0 * COUNT(*) FILTER (WHERE outcome = 'no_show') / COUNT(*), 1) AS no_show_per_1000,
       ROUND(1000.0 * COUNT(*) FILTER (WHERE outcome = 'invalid_ticket') / COUNT(*), 1) AS invalid_per_1000,
       ROUND(1000.0 * SUM(refund_inr + credit_inr) FILTER (WHERE outcome IN ('late_cancel', 'no_show', 'invalid_ticket')) / COUNT(*)) AS refund_credit_per_1000,
       COUNT(*) FILTER (WHERE outcome IN ('late_cancel', 'no_show', 'invalid_ticket') AND refund_inr = 0 AND credit_inr = 0) AS failed_not_refunded
FROM bookings
GROUP BY GROUPING SETS ((city), ())
ORDER BY (city IS NOT NULL), bookings DESC;

-- name: city_category_heat
-- Cities with 1,000+ bookings; the four big categories, the rest as Other.
SELECT city,
       CASE WHEN category IN ('Tickets', 'Tours', 'Specials', 'Entertainment') THEN category ELSE 'Other' END AS category_group,
       COUNT(*) AS bookings,
       COUNT(*) FILTER (WHERE outcome IN ('late_cancel', 'no_show', 'invalid_ticket')) AS failed,
       ROUND(1000.0 * COUNT(*) FILTER (WHERE outcome IN ('late_cancel', 'no_show', 'invalid_ticket')) / COUNT(*), 1) AS failed_per_1000,
       COALESCE(ROUND(1000.0 * SUM(refund_inr + credit_inr) FILTER (WHERE outcome IN ('late_cancel', 'no_show', 'invalid_ticket')) / COUNT(*)), 0) AS refund_credit_per_1000
FROM bookings
WHERE city IN (SELECT city FROM bookings GROUP BY city HAVING COUNT(*) >= 1000)
GROUP BY 1, 2
ORDER BY 1, 2;

-- name: supplier_scorecard
-- One row per supplier and category over the 13 weeks. Flags only at 150+ bookings (small partners are noisy).
WITH s AS (
  SELECT b.supplier_id, b.city, b.category,
         COUNT(*) AS bookings,
         SUM(b.gmv_inr) AS gmv_inr,
         COUNT(*) FILTER (WHERE b.outcome = 'late_cancel') AS late_cancels,
         COUNT(*) FILTER (WHERE b.outcome = 'no_show') AS no_shows,
         COUNT(*) FILTER (WHERE b.outcome = 'invalid_ticket') AS invalid_tickets,
         SUM(b.meeting_point_complaint) AS meeting_complaints,
         SUM(b.support_contacts) AS support_contacts,
         SUM(b.refund_inr) FILTER (WHERE b.outcome IN ('late_cancel', 'no_show', 'invalid_ticket')) AS refund_inr,
         SUM(b.credit_inr) FILTER (WHERE b.outcome IN ('late_cancel', 'no_show', 'invalid_ticket')) AS credit_inr,
         BOOL_AND(COALESCE(e.instant_confirmation, false)) AS all_instant
  FROM bookings b LEFT JOIN experiences e USING (experience_id)
  GROUP BY b.supplier_id, b.city, b.category
), r AS (
  SELECT *, late_cancels + no_shows + invalid_tickets AS failed,
         ROUND(1000.0 * (late_cancels + no_shows + invalid_tickets) / bookings, 1) AS failed_per_1000
  FROM s
)
SELECT *,
       RANK() OVER (PARTITION BY city ORDER BY failed_per_1000 DESC) AS rank_in_city,
       CASE WHEN bookings < 150 THEN 'Too few bookings'
            WHEN failed_per_1000 >= 40 THEN 'Delist'
            WHEN failed_per_1000 >= 20 THEN 'Cap inventory'
            WHEN failed_per_1000 >= 10 AND 2 * late_cancels >= failed AND NOT all_instant THEN 'Require instant confirmation'
            WHEN failed_per_1000 >= 10 THEN 'Warn'
            ELSE 'Keep' END AS action
FROM r
ORDER BY failed DESC, supplier_id, category;

-- name: cancel_lead_bands
-- Every supplier cancel by how long before the start the guest heard. Under 24 h counts as a failure.
SELECT band, cancels, ROUND(100.0 * cancels / SUM(cancels) OVER (), 1) AS share_pct
FROM (
  SELECT CASE WHEN cancel_lead_hours < 1 THEN 1 WHEN cancel_lead_hours < 12 THEN 2 WHEN cancel_lead_hours < 24 THEN 3
              WHEN cancel_lead_hours < 72 THEN 4 ELSE 5 END AS band_no,
         CASE WHEN cancel_lead_hours < 1 THEN 'Under 1 hour' WHEN cancel_lead_hours < 12 THEN '1 to 12 hours'
              WHEN cancel_lead_hours < 24 THEN '12 to 24 hours' WHEN cancel_lead_hours < 72 THEN '1 to 3 days'
              ELSE 'Over 3 days' END AS band,
         COUNT(*) AS cancels
  FROM bookings
  WHERE outcome IN ('late_cancel', 'supplier_cancel_early')
  GROUP BY 1, 2
) t
ORDER BY band_no;

-- name: failure_concentration
-- Suppliers ranked by failed experiences; the running share shows how few partners cause most failures.
WITH s AS (
  SELECT supplier_id, COUNT(*) AS bookings,
         COUNT(*) FILTER (WHERE outcome IN ('late_cancel', 'no_show', 'invalid_ticket')) AS failed
  FROM bookings GROUP BY supplier_id
), ranked AS (
  SELECT *, ROW_NUMBER() OVER (ORDER BY failed DESC, supplier_id) AS rn, COUNT(*) OVER () AS suppliers,
         SUM(failed) OVER () AS all_failed, SUM(bookings) OVER () AS all_bookings,
         SUM(failed) OVER (ORDER BY failed DESC, supplier_id) AS running_failed,
         SUM(bookings) OVER (ORDER BY failed DESC, supplier_id) AS running_bookings
  FROM s
)
SELECT rn, supplier_id, bookings, failed, suppliers,
       ROUND(100.0 * rn / suppliers, 1) AS supplier_share_pct,
       ROUND(100.0 * running_failed / NULLIF(all_failed, 0), 1) AS failed_share_pct,
       ROUND(100.0 * running_bookings / all_bookings, 1) AS booking_share_pct
FROM ranked
ORDER BY rn;

-- name: supplier_weekly_trend
-- Weekly failed per 1,000 for each supplier, with a rolling 4-week rate and the change from last week.
WITH w AS (
  SELECT supplier_id, date_trunc('week', experience_date::date)::date AS week, COUNT(*) AS bookings,
         COUNT(*) FILTER (WHERE outcome IN ('late_cancel', 'no_show', 'invalid_ticket')) AS failed
  FROM bookings GROUP BY 1, 2
)
SELECT supplier_id, week, bookings, failed,
       ROUND(1000.0 * SUM(failed) OVER r4 / SUM(bookings) OVER r4, 1) AS rolling_4wk_per_1000,
       ROUND(1000.0 * failed / bookings - LAG(1000.0 * failed / bookings) OVER (PARTITION BY supplier_id ORDER BY week), 1) AS change_vs_last_week
FROM w
WINDOW r4 AS (PARTITION BY supplier_id ORDER BY week ROWS BETWEEN 3 PRECEDING AND CURRENT ROW)
ORDER BY supplier_id, week;

-- name: action_summary
-- Bookings, failures and money behind each flag, and what acting on Delist and Cap would cost and save over the
-- 13 weeks. Assumptions: Delist moves all of a partner's bookings, Cap half; 60% of moved bookings go to another
-- partner (same listing or city) and fail at the Keep rate, the other 40% is GMV lost.
WITH s AS (
  SELECT supplier_id, category, COUNT(*) AS bookings, SUM(gmv_inr) AS gmv_inr,
         COUNT(*) FILTER (WHERE outcome IN ('late_cancel', 'no_show', 'invalid_ticket')) AS failed,
         COALESCE(SUM(refund_inr + credit_inr) FILTER (WHERE outcome IN ('late_cancel', 'no_show', 'invalid_ticket')), 0) AS leakage_inr
  FROM bookings GROUP BY supplier_id, category
), act AS (
  SELECT *, CASE WHEN bookings < 150 THEN 'Too few bookings'
                 WHEN 1000.0 * failed / bookings >= 40 THEN 'Delist'
                 WHEN 1000.0 * failed / bookings >= 20 THEN 'Cap inventory'
                 WHEN 1000.0 * failed / bookings >= 10 THEN 'Warn or instant confirmation'
                 ELSE 'Keep' END AS action
  FROM s
), moved AS (
  SELECT *, CASE action WHEN 'Delist' THEN 1.0 WHEN 'Cap inventory' THEN 0.5 ELSE 0 END AS m,
         (SELECT 1.0 * SUM(failed) / SUM(bookings) FROM act WHERE action = 'Keep') AS keep_rate
  FROM act
)
SELECT action, COUNT(*) AS rows_flagged, SUM(bookings) AS bookings, SUM(failed) AS failed,
       ROUND(1000.0 * SUM(failed) / SUM(bookings), 1) AS failed_per_1000,
       ROUND(1000.0 * SUM(leakage_inr) / SUM(bookings)) AS refund_credit_per_1000,
       ROUND(100.0 * SUM(failed) / NULLIF(SUM(SUM(failed)) OVER (), 0), 1) AS share_of_failed_pct,
       ROUND(100.0 * SUM(bookings) / SUM(SUM(bookings)) OVER (), 1) AS share_of_bookings_pct,
       ROUND(SUM(m * bookings)) AS bookings_moved,
       ROUND(0.4 * SUM(m * gmv_inr)) AS gmv_lost_inr,
       ROUND(SUM(m * (failed - 0.6 * bookings * keep_rate))) AS failures_avoided,
       ROUND(SUM(m * leakage_inr)) AS leakage_removed_inr
FROM moved
GROUP BY action
ORDER BY MIN(CASE action WHEN 'Delist' THEN 1 WHEN 'Cap inventory' THEN 2 WHEN 'Warn or instant confirmation' THEN 3
                         WHEN 'Keep' THEN 4 ELSE 5 END);

-- name: sample_journeys
-- For each big city: the most recent late cancel by a flagged partner, and the best Keep partner on the same listing.
WITH s AS (
  SELECT supplier_id, category, COUNT(*) AS bookings,
         ROUND(1000.0 * COUNT(*) FILTER (WHERE outcome IN ('late_cancel', 'no_show', 'invalid_ticket')) / COUNT(*), 1) AS failed_per_1000
  FROM bookings GROUP BY supplier_id, category
), flagged AS (
  SELECT b.*, s.failed_per_1000 AS supplier_failed_per_1000, s.bookings AS supplier_bookings,
         ROW_NUMBER() OVER (PARTITION BY b.city ORDER BY b.experience_date DESC, b.booking_id) AS rn
  FROM bookings b JOIN s USING (supplier_id, category)
  WHERE b.outcome = 'late_cancel' AND s.bookings >= 150 AND s.failed_per_1000 >= 20
    AND EXISTS (SELECT 1 FROM listing_suppliers l JOIN s s2 ON s2.supplier_id = l.supplier_id AND s2.category = b.category
                WHERE l.experience_id = b.experience_id AND s2.bookings >= 150 AND s2.failed_per_1000 < 10)
), alt AS (
  SELECT l.experience_id, s.category, s.supplier_id AS alt_supplier_id, s.failed_per_1000 AS alt_failed_per_1000, s.bookings AS alt_bookings,
         ROW_NUMBER() OVER (PARTITION BY l.experience_id, s.category ORDER BY s.failed_per_1000, s.supplier_id) AS rn
  FROM listing_suppliers l JOIN s USING (supplier_id)
  WHERE s.bookings >= 150 AND s.failed_per_1000 < 10
)
SELECT f.city, f.booking_id, f.experience_id, e.name AS experience_name, f.category, f.supplier_id,
       f.supplier_failed_per_1000, f.supplier_bookings, f.booked_on, f.experience_date, f.guests, f.gmv_inr,
       f.cancel_lead_hours, f.refund_inr, f.credit_inr, f.support_contacts,
       a.alt_supplier_id, a.alt_failed_per_1000, a.alt_bookings
FROM flagged f
JOIN alt a ON a.experience_id = f.experience_id AND a.category = f.category AND a.rn = 1
LEFT JOIN experiences e ON e.experience_id = f.experience_id
WHERE f.rn = 1
ORDER BY f.city;

-- name: live_listing_terms
-- Real data: the supplier-set terms on Headout's top listings in each lead city, and their real 1-2 star share.
SELECT COALESCE(city, 'All') AS city, COUNT(*) AS listings,
       ROUND(100.0 * COUNT(*) FILTER (WHERE NOT cancellable) / COUNT(*), 1) AS non_cancellable_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE instant_confirmation) / COUNT(*), 1) AS instant_pct,
       SUM(ratings_count) AS ratings,
       ROUND(100.0 * SUM(stars_1 + stars_2) / NULLIF(SUM(ratings_count), 0), 1) AS low_star_pct
FROM experiences
GROUP BY GROUPING SETS ((city), ())
HAVING COUNT(*) >= 10
ORDER BY (city IS NOT NULL), listings DESC, city;

-- name: forecast_curve
SELECT pct, model_caught_pct, baseline_caught_pct FROM forecast_curve ORDER BY pct;

-- name: forecast_eval
SELECT model, auc, train_bookings, test_bookings, test_failures FROM forecast_eval ORDER BY model;
