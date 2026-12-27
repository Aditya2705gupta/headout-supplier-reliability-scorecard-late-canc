# Plan: supplier reliability scorecard for Headout

## Who uses it
The supply and inventory ops team in Bengaluru (with CX and finance looking at the same screen). Once a week
they decide which partners to keep, warn, cap or delist in each city.

## The one question
Which suppliers, in which city and category, turn paid bookings into failed experiences (late cancels, partner
no-shows, invalid tickets), and what does each of them cost in refunds and credits?

## Data model
- `experiences` (live, `data/live/experiences.csv`): 240 real top listings across Headout's 15 lead cities, with
  the supplier-set cancellation terms, instant confirmation and the real 1–5 star split. Fetched 27 Dec 2026.
- Synthetic, labelled (`generate_dataset.py`, seed 42), built on top of those real listings:
  - `suppliers`: one row per synthetic partner (`S-ROM-03`), a city and a hidden reliability tier.
  - `listing_suppliers`: which partners fulfil each real listing (1–3; popular listings have more).
  - `bookings`: one row per booking, 29 Sep to 27 Dec 2026 (13 weeks): experience, supplier, city, category,
    dates, guests, GMV in rupees (live price × guests), outcome (completed, guest cancel, supplier cancel early,
    late supplier cancel under 24 h, partner no-show, invalid ticket), cancel lead hours, meeting-point
    complaint, support contacts, refund and credit rupees.
  - `forecast_curve`, `forecast_eval`: output of the failure-risk model (`model/forecast.py`).
- Volume per listing follows its real ratings count; failure rates follow the supplier's tier, the listing's
  real 1–2 star share, instant confirmation, lead time, weekends and the December peak. All rates are my
  assumptions.

## Analysis
- SQL (`sql/queries.sql`): KPIs with GROUPING SETS; city × category heat; supplier scorecard with flags and RANK;
  cancel lead-time bands; failure concentration with a running share; weekly trend with a rolling 4-week window
  and LAG; the delist/cap business case; sample guest journeys; live listing terms by city; forecast results.
- Flags per supplier and category over the 13-week window, only at 150+ bookings: Keep under 10 failed per 1,000;
  Warn 10–20 (Require instant confirmation instead when late cancels are at least half the failures); Cap
  inventory 20–40; Delist 40+.
- Model: logistic regression predicting whether a booking fails, from what is known at booking time (supplier's
  trailing 28-day failure rate, lead days, weekend, December peak, instant confirmation, category, the listing's
  real low-star share). Baseline: the supplier's trailing rate alone. Train on bookings for dates before 1 Dec,
  test on December. Business metric: share of failures caught if ops check-calls the riskiest X% of bookings.

## Prototype screen
Top: the stage band with the headline number and a Today/Fix flowchart. One switch:
- Customer view: a Headout-style "My bookings" web page in a browser frame. One real failed booking from the
  sample (pick the city), stepped through: Today the partner cancels hours before start and the guest waits for a
  refund; With the fix the scorecard has already moved the booking to a Keep partner for the same listing.
- Team view: city × category heat (click a cell), the supplier scorecard with flags and a minimum-bookings
  slider that recomputes every flag, the lead-time bands, the delist/cap business case, the forecast slider,
  the real listing terms, and "Check the numbers".

## Three test scenarios (differ from the main data)
1. A supplier with only 40 bookings and 3 failures (75 per 1,000) must show "Too few", not Delist.
2. A supplier whose failures are mostly late cancels at 15 per 1,000 on a non-instant listing must get
   "Require instant confirmation", not Warn.
3. A month with zero failures for every supplier: the scorecard flags nobody, rates are 0, and the
   concentration query does not divide by zero.
These run as pytest cases against the same SQL on Neon, on a separate scratch schema.

## Headline number
Failed experiences per 1,000 bookings overall against the flagged suppliers' rate, and refund plus credit
rupees per 1,000 bookings; plus the share of all failures that comes from the flagged suppliers.
