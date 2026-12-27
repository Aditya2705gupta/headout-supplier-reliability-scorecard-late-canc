import os
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).parent.parent))
from generate_dataset import generate  # noqa: E402
from helpers import SCHEMA, engine, load, queries, run  # noqa: E402

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL") and not (Path(__file__).parent.parent / ".env").exists(),
                              reason="needs DATABASE_URL (Neon)")
SCRATCH = f"{SCHEMA}_scenarios"


def test_data_reproduces():
    assert generate().read_text() == generate().read_text()


def test_queries_are_named():
    assert queries(), "sql/queries.sql has no '-- name:' queries"


@needs_db
def test_every_query_runs_on_neon():
    generate()
    load()
    for name in queries():
        assert len(run(name)), f"{name} returned no rows"


@needs_db
def test_headline_numbers_hold():
    k = run("kpi_summary").set_index("city").loc["All"]
    a = run("action_summary").set_index("action")
    assert 5 < k.failed_per_1000 < 30
    assert a.loc["Delist", "failed_per_1000"] > 10 * a.loc["Keep", "failed_per_1000"]
    # every booking sits in exactly one action
    assert a.bookings.sum() == k.bookings


# --- The three scenarios from PLAN.md, on a scratch schema with hand-made bookings ---

def booking_rows(supplier, n, outcomes, experience_id=1, category="Tours"):
    """n bookings for one supplier; `outcomes` maps outcome -> count, the rest complete."""
    rows, i = [], 0
    for outcome, c in [*outcomes.items(), ("completed", n - sum(outcomes.values()))]:
        for _ in range(c):
            i += 1
            rows.append({"booking_id": f"{supplier}-{i}", "experience_id": experience_id, "supplier_id": supplier,
                         "city": "Testville", "category": category, "booked_on": date(2026, 12, 1),
                         "experience_date": date(2026, 12, 10), "lead_days": 9, "guests": 2, "gmv_inr": 5000,
                         "outcome": outcome, "cancel_lead_hours": 5.0 if outcome == "late_cancel" else None,
                         "meeting_point_complaint": 0, "support_contacts": 3 if outcome != "completed" else 0,
                         "refund_inr": 5000 if outcome != "completed" else 0, "credit_inr": 0})
    return rows


def scratch_run(name, bookings):
    eng = engine()
    with eng.begin() as con:
        con.execute(text(f'DROP SCHEMA IF EXISTS "{SCRATCH}" CASCADE'))
        con.execute(text(f'CREATE SCHEMA "{SCRATCH}"'))
        pd.DataFrame(bookings).to_sql("bookings", con, schema=SCRATCH, index=False)
        pd.DataFrame([{"experience_id": 1, "name": "Test tour", "city": "Testville", "instant_confirmation": False}]
                     ).to_sql("experiences", con, schema=SCRATCH, index=False)
        con.execute(text(f'SET LOCAL search_path TO "{SCRATCH}"'))
        out = pd.read_sql(text(queries()[name]), con)
        con.execute(text(f'DROP SCHEMA "{SCRATCH}" CASCADE'))
    return out


@needs_db
def test_small_supplier_is_too_few_not_delist():
    # 3 failures in 40 bookings is 75 per 1,000, but 40 bookings is too few to judge.
    rows = booking_rows("S-TST-01", 40, {"no_show": 3}) + booking_rows("S-TST-02", 400, {})
    s = scratch_run("supplier_scorecard", rows).set_index("supplier_id")
    assert s.loc["S-TST-01", "failed_per_1000"] == 75.0
    assert s.loc["S-TST-01", "action"] == "Too few bookings"
    assert s.loc["S-TST-02", "action"] == "Keep"


@needs_db
def test_late_cancels_on_non_instant_listing_need_instant_confirmation():
    # 6 failures in 400 bookings is 15 per 1,000; 4 of them are late cancels, and the listing is not instant.
    rows = booking_rows("S-TST-03", 400, {"late_cancel": 4, "invalid_ticket": 2})
    s = scratch_run("supplier_scorecard", rows).iloc[0]
    assert s.failed_per_1000 == 15.0
    assert s.action == "Require instant confirmation"


@needs_db
def test_month_with_no_failures_flags_nobody():
    rows = booking_rows("S-TST-04", 300, {}) + booking_rows("S-TST-05", 200, {"guest_cancel": 10})
    s = scratch_run("supplier_scorecard", rows)
    assert set(s.action) == {"Keep"} and (s.failed_per_1000 == 0).all()
    c = scratch_run("failure_concentration", rows)
    assert c.failed_share_pct.isna().all()  # no divide-by-zero, just no share
    a = scratch_run("action_summary", rows)
    assert list(a.action) == ["Keep"] and a.failures_avoided.fillna(0).eq(0).all()
