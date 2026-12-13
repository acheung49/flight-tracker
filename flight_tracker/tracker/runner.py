"""Check alerts against providers, store matches, notify about new ones.
Run once:  python -m tracker.runner
Loop:      python -m tracker.runner --loop"""
from __future__ import annotations
import argparse
import logging
import time
from . import config, db, filters, notify, predict
from .models import Alert, Deal
from .providers import seats_aero, serpapi

log = logging.getLogger("tracker")


def check(alert: Alert, force: bool = False) -> dict:
    """force=True is a person pressing "Search again": it ignores the SerpApi daily limit."""
    found: list[Deal] = []
    insights: list = []
    errors = []
    uses_serpapi = alert.kind == "cash" or bool(alert.hotel_max_nightly)
    serp_ok = force or db.serpapi_due(alert.id, config.SERPAPI_CHECK_HOURS)
    try:
        if alert.kind == "award":
            found += seats_aero.find_deals(alert)
        elif serp_ok:
            found += serpapi.find_cash_deals(alert, insights)
    except Exception as e:  # keep going so hotels / other alerts still run
        errors.append(f"flights: {e}")
    matches = filters.apply(alert, found)
    if alert.hotel_max_nightly and serp_ok:
        try:
            matches += filters.apply(alert, serpapi.find_hotel_deals(alert))
        except Exception as e:
            errors.append(f"hotels: {e}")
    new = db.upsert_deals(alert.id, matches)
    db.mark_checked(alert.id)
    if uses_serpapi and serp_ok:
        db.mark_serpapi(alert.id)
    channels = []
    owner = db.get_user(alert.user_id) if alert.user_id else None
    group = db.get_group(alert.group_id) if alert.group_id else None
    to = db.group_emails(group["id"]) if group else ([owner["email"]] if owner else [])
    guess = None
    # Only learn from fresh results: award searches every check, cash fares when SerpApi actually ran.
    if alert.kind == "award" or serp_ok:
        try:
            guess = predict.update(alert, predict.lowest(alert, found), insights)
            if guess:
                notify.send_prediction(alert, guess, to, group["name"] if group else "")
        except Exception as e:
            errors.append(f"predict: {e}")
    if new:
        try:
            channels = notify.send(alert, new, to_email=to, is_admin=bool(owner["is_admin"]) if owner else True,
                                   group_name=group["name"] if group else "")
            db.mark_notified([i for i, _ in new])
        except Exception as e:
            errors.append(f"notify: {e}")
    return {"alert": alert.id, "found": len(found), "matches": len(matches), "new": len(new),
            "notified": channels, "prediction": bool(guess), "errors": errors}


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
