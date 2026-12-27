# Tableau dashboard spec: supplier reliability scorecard

Aditya publishes this on Tableau Public from the extracts in `data/`. Synthetic bookings on real listings; say so
in the dashboard title.

## Data source

- `data/bookings.csv` (one row per booking), left join `data/live/experiences.csv` on `experience_id`
  (adds `instant_confirmation`, `cancellable`, the star split).
- Calculated fields:
  - `Failed` = `IF [outcome] = "late_cancel" OR [outcome] = "no_show" OR [outcome] = "invalid_ticket" THEN 1 ELSE 0 END`
  - `Failed per 1,000` = `1000 * SUM([Failed]) / COUNT([booking_id])`
  - `Leakage` = `IF [Failed] = 1 THEN [refund_inr] + [credit_inr] ELSE 0 END`
  - `Refunds and credits per 1,000` = `1000 * SUM([Leakage]) / COUNT([booking_id])`
  - `Category group` = `IF [category] = "Tickets" OR [category] = "Tours" OR [category] = "Specials" OR [category] = "Entertainment" THEN [category] ELSE "Other" END`
  - Parameter `Min bookings` (integer, 50–400, step 25, default 150)
  - `Action` = `IF COUNT([booking_id]) < [Min bookings] THEN "Too few" ELSEIF [Failed per 1,000] >= 40 THEN "Delist" ELSEIF [Failed per 1,000] >= 20 THEN "Cap inventory" ELSEIF [Failed per 1,000] >= 10 THEN "Warn" ELSE "Keep" END`

## Sheets

1. **KPI band:** text tiles: bookings, Failed per 1,000, Refunds and credits per 1,000, count of Delist and Cap rows.
2. **City × category heat:** rows `city` (cities with 1,000+ bookings), columns `Category group`, colour
   `Failed per 1,000` (white to red, fixed 0–50), label the value; grey when under 30 bookings.
3. **Partner scorecard:** rows `supplier_id`, `category`; columns bookings, late cancels, no-shows and invalid
   tickets per 1,000 (each a colour-coded text cell), refunds and credits per 1,000, colour `Action`
   (Delist red, Cap amber, Warn blue, Keep green, Too few grey). Sort by SUM(Failed) descending, top 15.
4. **Cancel lead time:** bar, rows lead band of `cancel_lead_hours` (under 1 h, 1–12 h, 12–24 h, 1–3 days,
   over 3 days), length count, red for the first three bands. Filter: outcome is a supplier cancel.
5. **Weekly trend:** line, columns `experience_date` by week, rows Failed per 1,000 with a 4-week moving average
   table calculation; filter to the partner picked in sheet 3.

## Dashboard layout

- Top: title, the one number "Failed experiences per 1,000 bookings: Delist partners against Keep partners",
  the KPI band.
- Middle left: the heat (sheet 2). Middle right: cancel lead time (sheet 4).
- Bottom: the partner scorecard (sheet 3) full width, the weekly trend under it.
- Filters: city, `Min bookings` parameter control.

## Click steps

1. Connect to `bookings.csv`, add `experiences.csv`, left join on `experience_id`.
2. Create the calculated fields and the `Min bookings` parameter above; show the parameter control.
3. Build sheets 1–5 as listed.
4. Dashboard: 1200 × 900, place as in the layout.
5. Use sheet 2 as a filter (Actions → Filter → on select) for sheets 3 and 5; sheet 3 filters sheet 5.
6. Publish to Tableau Public, title "Headout partner reliability scorecard (synthetic bookings)".

## Published link

Not published yet. Until then the prototype's team view is the static version.
