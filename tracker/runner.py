"""Check alerts against providers, store matches, notify about new ones.
Run once:  python -m tracker.runner
Loop:      python -m tracker.runner --loop"""
from __future__ import annotations
import argparse
import logging
import time
from . import config, db, filters, notify
from .models import Alert, Deal
from .providers import seats_aero, serpapi

log = logging.getLogger("tracker")


def check(alert: Alert) -> dict:
    found: list[Deal] = []
    errors = []
    try:
        found += seats_aero.find_deals(alert) if alert.kind == "award" else serpapi.find_cash_deals(alert)
    except Exception as e:  # keep going so hotels / other alerts still run
        errors.append(f"flights: {e}")
    matches = filters.apply(alert, found)
    if alert.hotel_max_nightly:
        try:
            matches += filters.apply(alert, serpapi.find_hotel_deals(alert))
        except Exception as e:
            errors.append(f"hotels: {e}")
    new = db.upsert_deals(alert.id, matches)
    db.mark_checked(alert.id)
    channels = []
    if new:
        try:
            owner = db.get_user(alert.user_id) if alert.user_id else None
            channels = notify.send(alert, new, to_email=owner["email"] if owner else "",
                                   is_admin=bool(owner["is_admin"]) if owner else True)
            db.mark_notified([i for i, _ in new])
        except Exception as e:
            errors.append(f"notify: {e}")
    return {"alert": alert.id, "found": len(found), "matches": len(matches), "new": len(new),
            "notified": channels, "errors": errors}


def check_all() -> list[dict]:
    results = []
    for alert, _ in db.list_alerts():
        if alert.active:
            r = check(alert)
            log.info("alert %s: %s", alert.id, r)
            results.append(r)
    return results


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--loop", action="store_true", help=f"repeat every {config.CHECK_INTERVAL_MINUTES} min")
    args = p.parse_args()
    while True:
        check_all()
        if not args.loop:
            break
        time.sleep(config.CHECK_INTERVAL_MINUTES * 60)


if __name__ == "__main__":
    main()
