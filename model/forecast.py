"""Failure-risk forecast: which upcoming bookings will the partner fail (late cancel, no-show, invalid ticket)?

Decision moment: 48 hours before the experience, when ops can still check-call the partner or move the guest.
Only what is known then is used. Baseline: the supplier's own failure rate over the 30 days before that moment.
Model: logistic regression on that rate plus lead time, weekend, December peak, instant confirmation, category
group and the listing's real 1-2 star share. Train on experiences before 1 Dec 2026, test on December.
Writes data/forecast_curve.csv and data/forecast_eval.csv.
"""
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
FAIL = ["late_cancel", "no_show", "invalid_ticket"]
SPLIT = pd.Timestamp("2026-12-01")
PRIOR_N, PRIOR_RATE = 100, .012  # shrink small suppliers toward the overall rate


def features() -> pd.DataFrame:
    b = pd.read_csv(DATA / "bookings.csv", parse_dates=["booked_on", "experience_date"])
    live = pd.read_csv(DATA / "live" / "experiences.csv")
    live["low_share"] = (live.stars_1 + live.stars_2) / live.ratings_count.clip(lower=1)
    b = b.merge(live[["experience_id", "instant_confirmation", "low_share"]], on="experience_id", how="left")
    b["failed"] = b.outcome.isin(FAIL).astype(int)

    # Supplier history known 48 h before each experience: bookings and failures in the 30 days before that.
    daily = b.groupby(["supplier_id", "experience_date"]).agg(n=("failed", "size"), f=("failed", "sum")).reset_index()
    hist = []
    for sid, g in daily.groupby("supplier_id"):
        s = g.set_index("experience_date")[["n", "f"]].asfreq("D", fill_value=0)
        roll = s.rolling(30, min_periods=1).sum().shift(2, fill_value=0)  # shift 2 days: only what has happened
        hist.append(roll.assign(supplier_id=sid).reset_index())
    hist = pd.concat(hist).rename(columns={"n": "hist_n", "f": "hist_f"})
    b = b.merge(hist, on=["supplier_id", "experience_date"], how="left")
    b["hist_rate"] = (b.hist_f + PRIOR_N * PRIOR_RATE) / (b.hist_n + PRIOR_N)
    b["short_lead"] = (b.lead_days < 2).astype(int)
    b["weekend"] = (b.experience_date.dt.weekday >= 5).astype(int)
    b["peak"] = (b.experience_date >= "2026-12-18").astype(int)
    b["instant"] = b.instant_confirmation.fillna(False).astype(int)
    tour = {"Tours", "Cruises", "Transportation", "Adventure", "Aerial Sightseeing", "Travel Services", "Wellness"}
    b["tour"] = b.category.isin(tour).astype(int)
    return b


X_COLS = ["hist_rate", "short_lead", "weekend", "peak", "instant", "tour", "low_share"]


def caught(score: np.ndarray, y: np.ndarray, share: float) -> float:
    """Share of all failures inside the top `share` of bookings by score."""
    k = int(round(len(y) * share))
    top = np.argsort(-score, kind="stable")[:k]
    return y[top].sum() / max(1, y.sum())


assert caught(np.array([.9, .1, .5]), np.array([1, 0, 1]), 1 / 3) == .5


def run() -> str:
    b = features()
    train, test = b[b.experience_date < SPLIT], b[b.experience_date >= SPLIT]
    m = LogisticRegression(max_iter=1000).fit(np.c_[np.log(train.hist_rate), train[X_COLS[1:]]], train.failed)
    p = m.predict_proba(np.c_[np.log(test.hist_rate), test[X_COLS[1:]]])[:, 1]
    y, base = test.failed.to_numpy(), test.hist_rate.to_numpy()

    pd.DataFrame([{"pct": pct, "model_caught_pct": round(100 * caught(p, y, pct / 100), 1),
                   "baseline_caught_pct": round(100 * caught(base, y, pct / 100), 1)} for pct in range(1, 51)]
                 ).to_csv(DATA / "forecast_curve.csv", index=False)
    pd.DataFrame([
        {"model": "baseline", "auc": round(roc_auc_score(y, base), 3), "train_bookings": len(train),
         "test_bookings": len(test), "test_failures": int(y.sum())},
        {"model": "logistic", "auc": round(roc_auc_score(y, p), 3), "train_bookings": len(train),
         "test_bookings": len(test), "test_failures": int(y.sum())},
    ]).to_csv(DATA / "forecast_eval.csv", index=False)
    return f"forecast: AUC baseline {roc_auc_score(y, base):.3f}, logistic {roc_auc_score(y, p):.3f}; " \
           f"top 10% catches {100 * caught(base, y, .1):.1f}% vs {100 * caught(p, y, .1):.1f}%"


if __name__ == "__main__":
    print(run())
