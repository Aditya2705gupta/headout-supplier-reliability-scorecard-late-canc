"""Synthetic bookings on top of Headout's real top listings. Fixed seed, so it reproduces exactly.

Real (data/live/experiences.csv, scraped 27 Dec 2026): 240 listings in Headout's 15 lead cities, their price,
supplier-set cancellation terms, instant confirmation and 1-5 star split.
Synthetic (labelled): the partners behind each listing, every booking and its outcome. Supplier names are not
public, so partners get codes like S-ROM-03. The rates below are my assumptions, shaped to the public review
evidence in RESEARCH.md (late cancels 14 h / 10 min before start, partner no-shows, invalid gate tickets).
"""
import csv
import math
import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

SEED = 42
ROOT = Path(__file__).parent
DATA = ROOT / "data"
START, END = date(2026, 9, 29), date(2026, 12, 27)  # 13 weeks of experience dates
N_BOOKINGS = 48_000
PEAK = date(2026, 12, 18)  # Christmas week: overbooked partners cancel more

# Share of a supplier failure by type, per category group (gate tickets fail at the gate; tours fail by cancel).
MIX = {
    "ticket": {"invalid_ticket": .50, "late_cancel": .30, "no_show": .20},
    "tour": {"invalid_ticket": .10, "late_cancel": .55, "no_show": .35},
    "show": {"invalid_ticket": .40, "late_cancel": .45, "no_show": .15},
}
TOURISH = {"Tours", "Cruises", "Transportation", "Adventure", "Aerial Sightseeing", "Travel Services", "Wellness"}
# Hidden supplier tiers: base chance that a booking fails (late cancel, no-show or invalid ticket).
TIERS = [("reliable", .62, .0035), ("shaky", .27, .013), ("bad", .11, .045)]
CITY_CODE = lambda c: "".join(ch for ch in c.upper() if ch.isalpha())[:3]


def group(category: str) -> str:
    return "tour" if category in TOURISH else "show" if category in {"Entertainment", "Specials"} else "ticket"


def generate() -> Path:
    rng = random.Random(SEED)
    DATA.mkdir(exist_ok=True)
    live = pd.read_csv(DATA / "live" / "experiences.csv").sort_values("experience_id")
    live["category"] = live["category"].fillna("Tickets")

    # Partners: about 0.6 per listing in each city, each with a hidden tier.
    suppliers, pool = [], {}
    for city, g in live.groupby("city", sort=True):
        k = max(1, math.ceil(len(g) * .6))
        pool[city] = []
        for i in range(1, k + 1):
            r, acc = rng.random(), 0
            for tier, share, base in TIERS:
                acc += share
                if r <= acc:
                    break
            sid = f"S-{CITY_CODE(city)}-{i:02d}"
            suppliers.append({"supplier_id": sid, "city": city, "tier": tier, "base": base * rng.uniform(.7, 1.3),
                              "tilt": rng.uniform(.7, 1.4)})
            pool[city].append(sid)
    sup = {s["supplier_id"]: s for s in suppliers}

    # Which partners fulfil each listing: popular listings are split across up to 3.
    links = []
    for _, e in live.iterrows():
        n = 1 + (e.ratings_count > 4000) + (e.ratings_count > 15000)
        chosen = rng.sample(pool[e.city], min(n, len(pool[e.city])))
        shares = [rng.uniform(.5, 1.5) for _ in chosen]
        for sid, s in zip(chosen, shares):
            links.append({"experience_id": int(e.experience_id), "supplier_id": sid, "share": round(s / sum(shares), 3)})
    by_exp = {}
    for l in links:
        by_exp.setdefault(l["experience_id"], []).append(l)

    # Demand per listing follows its real ratings count.
    exps = live.to_dict("records")
    weights = [e["ratings_count"] ** .7 for e in exps]
    days = [START + timedelta(d) for d in range((END - START).days + 1)]
    day_w = [(1.3 if d.weekday() >= 5 else 1) * (1.4 if d >= PEAK else 1) for d in days]

    out = DATA / "bookings.csv"
    cols = ["booking_id", "experience_id", "supplier_id", "city", "category", "booked_on", "experience_date",
            "lead_days", "guests", "gmv_inr", "outcome", "cancel_lead_hours", "meeting_point_complaint",
            "support_contacts", "refund_inr", "credit_inr"]
    with out.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for bid in range(1, N_BOOKINGS + 1):
            e = rng.choices(exps, weights)[0]
            d = rng.choices(days, day_w)[0]
            ls = by_exp[int(e["experience_id"])]
            s = sup[rng.choices([l["supplier_id"] for l in ls], [l["share"] for l in ls])[0]]
            lead = min(60, int(rng.expovariate(1 / 9)))
            guests = rng.choices([1, 2, 3, 4], [.25, .45, .15, .15])[0]
            gmv = int(e["price_inr"]) * guests
            low = (e["stars_1"] + e["stars_2"]) / max(1, e["ratings_count"])

            p = s["base"] * min(2.5, max(.5, (low / .043) ** .5))
            if d.weekday() >= 5:
                p *= 1.2
            if d >= PEAK and s["tier"] != "reliable":
                p *= 1.8
            if e["instant_confirmation"]:
                p *= .6
            if lead < 2:
                p *= 1.3
            p = min(p * s["tilt"], .3)

            outcome, cancel_h, meet, contacts, refund, credit = "completed", "", 0, 0, 0, 0
            r = rng.random()
            if r < p:
                mix = MIX[group(e["category"])]
                outcome = rng.choices(list(mix), list(mix.values()))[0]
                if outcome == "late_cancel":
                    cancel_h = round(rng.choices([rng.uniform(.1, 1), rng.uniform(1, 12), rng.uniform(12, 24)], [.15, .45, .40])[0], 1)
                contacts = rng.choice([2, 3, 3, 4])
                # Headout refunds after the supplier pays; some guests get credits, some are declined (RESEARCH.md #2).
                pay = rng.choices(["refund", "credit", "declined"], [.75, .15, .10])[0]
                refund, credit = (gmv, 0) if pay == "refund" else (0, gmv) if pay == "credit" else (0, 0)
            elif r < p * 1.5:
                outcome, cancel_h = "supplier_cancel_early", round(rng.uniform(24, 24 * 7), 1)
                contacts, refund = 1, gmv
            elif e["cancellable"] and r < p * 1.5 + .04:
                outcome, refund = "guest_cancel", gmv
            else:
                meet_p = .01 * (3 if s["tier"] == "bad" and group(e["category"]) == "tour" else 1)
                meet = int(rng.random() < meet_p)
                contacts = meet * rng.choice([1, 2]) or int(rng.random() < .03)
            w.writerow([bid, int(e["experience_id"]), s["supplier_id"], e["city"], e["category"],
                        d - timedelta(lead), d, lead, guests, gmv, outcome, cancel_h, meet, contacts, refund, credit])

    pd.DataFrame([{k: s[k] for k in ("supplier_id", "city", "tier")} for s in suppliers]).to_csv(DATA / "suppliers.csv", index=False)
    pd.DataFrame(links).to_csv(DATA / "listing_suppliers.csv", index=False)
    return out


if __name__ == "__main__":
    print(f"wrote {generate()}")
    import sys
    sys.path.insert(0, str(ROOT))
    from model.forecast import run
    print(run())
