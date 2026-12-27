"""How the minimum-bookings threshold trades missed bad partners against wrongly flagged good ones.

Only possible on synthetic data: data/suppliers.csv holds each partner's hidden tier, which the scorecard never
sees. A row is flagged when it has `min` or more bookings and 20+ failed per 1,000 (Cap inventory or Delist).
Run: .venv/bin/python model/threshold_check.py
"""
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parent.parent / "data"
FAIL = ["late_cancel", "no_show", "invalid_ticket"]


def table(mins=(50, 100, 150, 250)) -> pd.DataFrame:
    b = pd.read_csv(DATA / "bookings.csv")
    s = b.assign(failed=b.outcome.isin(FAIL)).groupby(["supplier_id", "category"]).agg(
        bookings=("failed", "size"), failed=("failed", "sum")).reset_index()
    s["rate"] = 1000 * s.failed / s.bookings
    s["tier"] = s.supplier_id.map(pd.read_csv(DATA / "suppliers.csv").set_index("supplier_id").tier)
    rows = []
    for m in mins:
        f = s[(s.bookings >= m) & (s.rate >= 20)]
        rows.append({"min_bookings": m, "rows_flagged": len(f), "bad_tier_caught": int((f.tier == "bad").sum()),
                     "bad_tier_rows": int((s.tier == "bad").sum()), "reliable_flagged": int((f.tier == "reliable").sum())})
    return pd.DataFrame(rows)


if __name__ == "__main__":
    print(table().to_string(index=False))
