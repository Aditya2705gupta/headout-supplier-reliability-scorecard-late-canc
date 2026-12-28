# Find the Headout partners who turn paid bookings into failed experiences

An independent project on **Headout**, built with public information by Aditya Gupta, B.Tech, NSUT.
It is not affiliated with or endorsed by Headout.

**Live prototype:** https://headout-supplier-reliability-scorec.vercel.app  ·  **Report:** [report/report.pdf](report/report.pdf)

> Synthetic bookings on top of real, scraped Headout listings. The 234 listings, their cancellation terms,
> instant confirmation and star ratings are real (headout.com, 27 Dec 2026). The partners, bookings and outcomes
> are synthetic, generated to match public facts. Findings are illustrative, not the company's real numbers.

## Problem

On a managed marketplace the guest pays Headout, but a local partner runs the experience. When that partner
fails, the guest loses the day and Headout takes the blame. Public reviews from the last three months:

- An Auschwitz tour booked six weeks ahead was cancelled "with only 14 hours notice… they blamed it all on
  vendors" ([Trustpilot, 6 Dec 2026](https://www.trustpilot.com/review/headout.com?page=4)).
- "Tickets never came and experience cancelled 10 minutes prior to pick up at 6.30am"
  ([Trustpilot IE, 19 Dec 2026](https://ie.trustpilot.com/review/headout.com?page=2)).
- "partners didn't appear and I had to pay directly in the venue. Headout are still declining the refunds"
  (same page, 15 Dec 2026).
- Disney Hong Kong tickets "did not work… had to buy tickets again… £170", refund refused, coupon offered
  ([Trustpilot CZ, 4 Dec 2026](https://CZ.trustpilot.com/review/headout.com)).
- A Rome partner changed two tickets and the guests were "unable to use them"
  ([AppBrain, 27 Oct 2026](https://www.AppBrain.com/app/headout-travel-experiences/com.tourlandish.chronos)).

Headout's own policy says the supplier decides cancellations and Headout refunds only after the supplier pays
it ([cancellation policy](https://www.headout.com/cancellation-policy/)). I found no public reporting of partner
reliability. With 100+ cities and live inventory, a city average hides the few partners who cause most of the
damage.

## The customer

A guest who did everything right: booked weeks ahead, paid, read the policy, turned up on time.

1. Picks a tour or ticket on headout.com and pays. The listing says the partner's cancellation policy.
2. Gets a confirmation and a ticket in the app.
3. The day before, or the morning of, the partner cancels, does not show up, or the QR code fails at the gate.
4. Chats with an AI agent, waits for a callback ("Was told I would get a call back and never did",
   [Google Play, 6 Nov 2026](https://play.google.com/store/apps/details?id=com.tourlandish.chronos&hl=en_GB)).
5. Either pays again at the venue or loses the slot, then waits for a refund that depends on the partner paying
   Headout first, or gets credits instead of cash.

It hurts most at step 3: the guest has no time left to find another option, and on a short trip the
experience was often the reason for the day.

## Findings

All from the SQL in `sql/queries.sql` over the synthetic sample (48,000 bookings, 29 Sep to 27 Dec 2026).

1. **13.5 failed experiences per 1,000 bookings overall** (5.0 late cancels, 3.1 no-shows, 5.4 invalid
   tickets), and **₹1.0 lakh in refunds and credits per 1,000 bookings** (₹1,02,316). 67 failed bookings got
   neither a refund nor credits.
2. **Failures are concentrated.** The top 10% of partners (14 of 137) cause **58.4%** of failed experiences
   while carrying 19.1% of bookings.
3. **Partners flagged Delist fail 72.4 bookings per 1,000; Keep partners fail 3.4.** Refunds and credits:
   ₹5.6 lakh against ₹24,564 per 1,000 bookings. Delist and Cap rows (22 of 225 partner-category rows) are
   14.3% of bookings and 52.1% of failures.
4. **City averages hide it.** Rome averages 28.7 failed per 1,000, but within Rome the worst partner row
   (S-ROM-08, tickets) is at 81.0 while S-ROM-07 on the same Colosseum listing is at 6.2.
5. **43% of partner cancels reach the guest under 24 hours before the start** (242 of 564), and 45 under one
   hour, the "10 minutes before pickup" case.
6. **Acting on the flags:** delisting the 9 Delist rows and halving the 13 Cap rows avoids about 276 of 647
   failed experiences (42.7%) and ₹21.8 lakh of refunds and credits, for about ₹1.71 crore of GMV given up
   (4.5%), if 60% of moved bookings find another partner. That is about ₹62,000 of GMV per failed experience
   avoided, which is why the first step should be Cap, not Delist.
7. **The forecast barely beats the simple rule.** Check-calling the riskiest 10% of December bookings 48 hours
   ahead catches 47.5% of failures with a logistic regression and 46.2% with the partner's own last-30-day
   rate (AUC 0.772 against 0.764). The partner's history does almost all of the work.
8. **Real listing data:** on Headout's 234 top listings, 71.8% are non-cancellable and only 9.0% have instant
   confirmation (both set by the partner). Rome's 12 top listings carry 236,156 ratings, 5.9% of them 1 or 2
   stars, the highest of the lead cities.

## Recommendations

1. **Publish the scorecard weekly to supply ops** (owner: supply and inventory ops, Bengaluru). Rolling 13-week
   window, flags only after 150 bookings. Success metric: failed experiences per 1,000 bookings; guardrail:
   GMV per city. Test: shadow mode for four weeks: flag but don't act, and check that next month's failures
   come from the flagged rows.
2. **Cap before delisting** (owner: supply ops with finance). Halve the inventory of Cap rows and give them
   four weeks. Delist only if the rate stays above 40 per 1,000. Test: randomise which Cap rows get capped
   first and compare their failure rate and GMV with the rows not yet capped.
3. **Require instant confirmation where late cancels dominate** (owner: supply ops). 7 rows fail mostly by late
   cancel; the real data shows only 9.0% of top listings confirm instantly. Test: A/B by listing for one month,
   decision rule: keep it if late cancels fall by a third with no drop in bookings.
4. **Check-call the riskiest 10% of bookings 48 hours ahead** (owner: CX). Use the partner's last-30-day rate,
   the simple rule; it catches 46.2% of failures. Move the guest to a Keep partner on the same listing when the
   partner can't confirm. Test: half of the flagged bookings get the call; compare failed experiences.
5. **Refund at the gate, recover from the partner later** (owner: finance). Today the refund waits for the
   partner. For invalid tickets and no-shows, refund the guest first; the scorecard tells finance whom to
   recover from.

## Product thinking

- **Why this first.** Late cancels, no-shows and invalid tickets are the worst outcome a marketplace can
  produce: the guest paid, showed up and got nothing. The reviews show it, and partner concentration means a
  small list fixes a large share.
- **Success metric:** failed experiences per 1,000 bookings. **Guardrail:** GMV per city, so the fix doesn't
  quietly cut supply in a city that has few partners.
- **Smallest version worth shipping:** one screen, one weekly refresh: city × category heat, a partner list
  with four flags, and the minimum-bookings threshold. No new data collection: every column already exists in
  booking, refund and support records.
- **Trade-off: noise against speed.** Small partners have noisy rates, so the flags wait for 150 bookings.
  `model/threshold_check.py` shows the cost: at 150, 14 of the 31 truly bad partner rows are flagged and 1
  reliable row is wrongly flagged; at 50, 23 are caught but 2 reliable rows get flagged. I chose 150 because a
  wrong delist hurts a partner who did nothing wrong, while a missed bad partner can still be caught by the
  48-hour check-call.
- **What to test next:** whether the 48-hour move to a Keep partner actually saves the day (does the guest
  accept the swap?), and whether meeting-point complaints predict a partner's later no-shows.

## Business questions

- Which partners, in which city and category, turn paid bookings into failed experiences?
- How concentrated are the failures: how many partners would Headout need to act on?
- What does each partner cost in refunds, credits and support contacts per 1,000 bookings?
- What does delisting or capping them give up in GMV, and what does it save?
- Can we predict a failure 48 hours ahead well enough to move the guest?

## SQL queries

| Query | Purpose | Rows |
|---|---|---|
| `kpi_summary` | Failed experiences and refunds per 1,000 bookings, overall and per city (GROUPING SETS) | 23 |
| `city_category_heat` | City × category heat of failed per 1,000 and refunds per 1,000 | 54 |
| `supplier_scorecard` | One row per partner and category: counts, money, RANK in city, the action flag | 225 |
| `cancel_lead_bands` | Partner cancels by how long before the start the guest heard (window share) | 5 |
| `failure_concentration` | Partners ranked by failures with running shares (window SUM) | 137 |
| `supplier_weekly_trend` | Weekly failed per 1,000 per partner, rolling 4-week rate and LAG | 1,758 |
| `action_summary` | Bookings, failures and money per flag, and the delist/cap business case | 5 |
| `sample_journeys` | Per city, a late cancel by a flagged partner and the best Keep partner on the same listing | 7 |
| `live_listing_terms` | Real data: non-cancellable, instant confirmation and 1–2 star share per city | 16 |
| `forecast_curve` | Share of failures caught when check-calling the riskiest 1–50% of bookings | 50 |
| `forecast_eval` | AUC of the model and the baseline on the December test month | 2 |

## Walkthrough

1. **Customer view** (default): a Headout-style "My bookings" page with a real booking from the sample. Tap the
   purple button four times: the booking is made with partner S-ROM-08, the scorecard moves it to S-ROM-07 two
   days ahead, and the experience happens.
2. Tap **Today**: the same booking without the scorecard. The partner cancels 20.4 hours before the start and
   the guest is offered credits.
3. Pick another **City**: each has its own flagged booking.
4. Flip the switch to the **Headout team view**. Click a red cell in the heat map (Rome, tickets): the partner
   list narrows and every KPI recomputes.
5. Drag **Judge a partner after … bookings**: at 50 more partners get flagged, at 400 almost none, and the
   business case recomputes.
6. Drag **Check-call the riskiest …% of bookings**: the model and the simple rule catch nearly the same share.
7. **Check the numbers** links every panel to its SQL lines and CSV files.

Tableau: `tableau/dashboard_spec.md` describes the same scorecard for Tableau Public; until it is published,
the prototype's team view is the static version.

## Tested with

Three scenarios from `PLAN.md`, each a pytest case that loads hand-made bookings into a scratch schema on Neon
and runs the real SQL (`tests/test_project.py`):

1. A partner with 40 bookings and 3 no-shows (75 per 1,000) gets **Too few bookings**, not Delist. Passes.
2. A partner at 15 failed per 1,000, 4 of 6 failures late cancels, on a non-instant listing, gets **Require
   instant confirmation**, not Warn. Passes.
3. A month with no failures: every partner is Keep, rates are 0, the concentration and business-case queries
   return no shares instead of dividing by zero. Passes. (Writing this case showed a divide-by-zero in
   `action_summary`, fixed with `NULLIF`.)

Also: the data reproduces from the seed, every query returns rows on Neon, and every booking lands in exactly
one flag. `./check.sh` runs all of it.

## How I used AI

Claude wrote the first draft of the generator, the SQL, the model and the prototype from my plan. I checked by
hand:

- The 22 Delist and Cap rows from the SQL against a separate pandas group-by of the CSV
  (`model/threshold_check.py`, 22 rows at 150 bookings).
- The Rome sample journey against the raw rows of `data/bookings.csv`: booking 3925, S-ROM-08 at 81.0 per 1,000
  over 568 bookings, S-ROM-07 at 6.2 over 324, both linked to the same listing in `listing_suppliers.csv`.
- That the flags line up with the hidden tiers: no reliable partner is flagged Delist at the default threshold.

One correction: the scraped listings had 6 duplicate rows (a listing can sit on two city pages). The generator
gave those listings double weight and the join doubled their rows, so Abu Dhabi showed the same sample journey
twice. I deduplicated the CSV, made the scraper skip a listing it has already seen, and re-ran everything.

## Decisions

- **Live listings plus a synthetic layer.** Headout publishes listings and ratings, not bookings or partner
  names, so the bookings are synthetic but sit on the 234 real listings: real cities, categories, prices,
  cancellation terms and instant confirmation. Volume per listing follows its real ratings count.
- **Partners are codes (S-ROM-08).** No real partner names, and none are public.
- **A failure is a late cancel (under 24 hours), a no-show or an invalid ticket.** Cancels over 24 hours ahead
  are counted in the lead-time chart but are not failures: the guest can still plan around them.
- **Flags at 150 bookings over 13 weeks**, thresholds 10 / 20 / 40 per 1,000. See the trade-off above.
- **Business case assumptions:** Delist moves all bookings, Cap half; 60% of moved bookings find another
  partner. Shown in the SQL comment and on the page.
- **Font:** Figtree, the design master's default. Headout's own font could not be checked without web access.
- **No logo file** was in `app/`, so the booking page shows the name "headout" as a wordmark instead.
- **Booking page, not a phone.** The fix is a back-office decision plus a booking that changes, so the customer
  view is the web "My bookings" page in a browser frame.

## Limitations

- Synthetic data: the bookings, partners, outcomes and every rate are my assumptions; real numbers will differ.
- Supplier tiers are built into the generator, so the scorecard finding them is partly by construction. The
  point is the method and the screen, not the exact numbers.
- The live data is the top 16 listings per city, not the long tail where small, noisy partners live.
- The forecast's test month is one December with a Christmas peak; a quieter month may rank differently.
- The business case ignores the reputation cost of a failed day, which is likely the larger cost.

## Reproduce

Needs a Postgres connection string in `.env` as `DATABASE_URL` (a free Neon database works).

```bash
pip install -r requirements.txt
python generate_dataset.py      # writes data/*.csv (fixed seed) and runs model/forecast.py
python helpers.py               # loads the CSVs into Postgres and runs every query in sql/queries.sql
python -m pytest -q
```

`python scraper/scrape.py` refreshes `data/live/experiences.csv` from headout.com (polite: robots.txt, 1 second
between requests).
