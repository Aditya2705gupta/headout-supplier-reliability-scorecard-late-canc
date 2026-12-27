"""Scrape Headout's public city and experience pages into data/live/*.csv.

Source: www.headout.com (robots.txt allows city pages /things-to-do-city-*/ and experience pages *-e-<id>/).
For each of the top cities linked in the site nav, take the ranked experience cards on the city page, then
read each experience page's embedded JSON: the supplier-set cancellation and reschedule terms, instant
confirmation, and the 1-5 star rating split. Review text is not kept: it names individual guides.
Run: .venv/bin/python scraper/scrape.py
"""
import csv
import json
import re
from datetime import datetime, timezone
from pathlib import Path

try:
    from scraper import polite
except ImportError:  # run as a script
    import polite

OUT = Path(__file__).resolve().parent.parent / "data" / "live"
BASE = "https://www.headout.com"
CITIES = 15


def save(name: str, rows: list[dict]) -> Path:
    """Write rows to data/live/<name>.csv with a fetched_at column."""
    if not rows:
        raise SystemExit(f"{name}: no rows scraped; the page may have changed")
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    path = OUT / f"{name}.csv"
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=[*rows[0].keys(), "fetched_at"])
        w.writeheader()
        w.writerows({**r, "fetched_at": stamp} for r in rows)
    return path


def store(html: str) -> dict:
    """The page's Next.js state (props.pageProps.zStore)."""
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        raise ValueError("no __NEXT_DATA__ on page")
    return json.loads(m.group(1))["props"]["pageProps"]["zStore"]


def hours(minutes) -> float | None:
    """cancellableUpTo / reschedulableUpTo are minutes before start (10080 = 7 days) or null."""
    return None if minutes is None else round(minutes / 60, 1)


assert hours(10080) == 168 and hours(None) is None


def main() -> None:
    home = polite.get(f"{BASE}/cities/").text
    city_paths = list(dict.fromkeys(re.findall(r'href="(?:https://www.headout.com)?(/things-to-do-city-[a-z-]+/)"', home)))[:CITIES]
    experiences, seen = [], set()
    for path in city_paths:
        cards = store(polite.get(BASE + path).text)["products"].values()
        for rank, card in enumerate(cards, 1):
            if card["id"] in seen:  # a day trip can sit on two city pages; keep it once
                continue
            seen.add(card["id"])
            try:
                p = store(polite.get(BASE + card["urlSlug"]).text)["products"][str(card["id"])]
            except (KeyError, ValueError, PermissionError) as e:
                print("skip", card.get("urlSlug"), e)
                continue
            cp, rp, rd = p.get("cancellationPolicyV2") or {}, p.get("reschedulePolicy") or {}, p.get("reviewsDetails") or {}
            split = rd.get("ratingsSplit") or {}
            experiences.append({
                "experience_id": p["id"],
                "name": p["name"],
                "city": p["city"]["displayName"],
                "country": p["city"]["country"]["displayName"],
                "city_rank": rank,
                "category": (p.get("primaryCategory") or {}).get("displayName"),
                "subcategory": (p.get("primarySubCategory") or {}).get("displayName"),
                "tour_type": p.get("tourType"),
                "cancellable": cp.get("cancellable"),
                "cancel_up_to_hours": hours(cp.get("cancellableUpTo")),
                "reschedulable": rp.get("reschedulable"),
                "reschedule_up_to_hours": hours(rp.get("reschedulableUpTo")),
                "instant_confirmation": p.get("hasInstantConfirmation"),
                "mobile_ticket": p.get("hasMobileTicket"),
                "hotel_pickup": p.get("hasHotelPickup"),
                "live_inventory_check": p.get("liveInventoryCheck"),
                "avg_rating": rd.get("averageRating"),
                "ratings_count": rd.get("ratingsCount"),
                "reviews_count": rd.get("reviewsCount"),
                **{f"stars_{s}": split.get(str(s), 0) for s in range(1, 6)},
                "price_inr": (p.get("listingPrice") or {}).get("finalPrice"),
                "url": BASE + card["urlSlug"],
            })
        print(path, "done,", len(experiences), "experiences so far")
    print(save("experiences", experiences))


if __name__ == "__main__":
    main()
