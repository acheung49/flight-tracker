"""Check alerts against providers, store matches, notify about new ones.
Run once:  python -m tracker.runner
Loop:      python -m tracker.runner --loop"""
from __future__ import annotations
import argparse
import logging
import time
from dataclasses import replace
from datetime import date, timedelta
from . import config, db, filters, notify, predict
from .models import Alert, Deal
from .providers import cash, seats_aero, serpapi, travelpayouts
from . import budget

log = logging.getLogger("tracker")


def watch_dates(alert: Alert, today: date | None = None) -> tuple[str, str]:
    """Rolling travel dates for a history watch: one date ~8 weeks out (cash), or 1 to 3 months out (award)."""
    today = today or date.today()
    if alert.kind == "cash":
        d = today + timedelta(days=56)
        d += timedelta(days=(2 - d.weekday()) % 7)  # a Wednesday, so weeks compare like for like
        return d.isoformat(), d.isoformat()
    return (today + timedelta(days=30)).isoformat(), (today + timedelta(days=90)).isoformat()


def watch(alert: Alert, force: bool = False) -> dict:
    """Route history watch: collect prices only. No deal emails, no predictions.
    With a Travelpayouts token, economy cash watches read its free cached prices daily and use a paid
    Google Flights search only every 4 weeks (each one still brings ~60 days of Google's price history)."""
    tp = travelpayouts.supports(alert)
    due = 24 if (alert.kind == "award" or tp) else 24 * config.WATCH_CASH_DAYS
    if not force and not db.serpapi_due(alert.id, due):
        return {"alert": alert.id, "watch": True, "skipped": True}
    a = replace(alert)
    a.start_date, a.end_date = watch_dates(alert)
    found, insights, errors = [], [], []
    paid = True
    if tp:
        last = db.get_setting(f"watch_google:{alert.id}")
        paid = force or not last or (date.today() - date.fromisoformat(last)).days >= max(config.WATCH_CASH_DAYS, 28)
    try:
        if a.kind == "award":
            found = seats_aero.find_deals(a)
        else:
            found = cash.find_cash_deals(a, insights, errors, paid=paid)
            if tp:
                predict.record_points(a, travelpayouts.cheapest_by_month(a))
    except Exception as e:
        errors.append(f"flights: {e}")
    if paid and a.kind == "cash" and not errors:
        db.set_setting(f"watch_google:{alert.id}", date.today().isoformat())
    matches = filters.apply(a, found)
    db.upsert_deals(alert.id, matches)
    db.mark_checked(alert.id)
    if not errors or found:
        db.mark_serpapi(alert.id)
        predict.record(a, predict.lowest(a, found), insights)
        predict.record_points(a, [(d.date, d.price_cash) for d in found if d.extra.get("cached")])
    return {"alert": alert.id, "watch": True, "found": len(found), "matches": len(matches), "paid": paid, "errors": errors}


def check(alert: Alert, force: bool = False) -> dict:
    """force=True is a person pressing "Search again": it ignores the SerpApi daily limit."""
    if alert.history_watch:
        return watch(alert, force)
    found: list[Deal] = []
    insights: list = []
    errors = []
    uses_serpapi = alert.kind == "cash" or bool(alert.hotel_max_nightly)
    serp_ok = force or db.serpapi_due(alert.id, config.SERPAPI_CHECK_HOURS)
    try:
        if alert.kind == "award":
            found += seats_aero.find_deals(alert)
        elif serp_ok:
            found += cash.find_cash_deals(alert, insights, errors)
    except Exception as e:  # keep going so hotels / other alerts still run
        errors.append(f"flights: {e}")
    matches = filters.apply(alert, found)
    if alert.hotel_max_nightly and serp_ok and cash.hotels_allowed():
        try:
            if config.SERPAPI_API_KEY:
                budget.spend("serpapi")
            matches += filters.apply(alert, serpapi.find_hotel_deals(alert))
        except Exception as e:
            errors.append(f"hotels: {e}")
    new = [(i, d) for i, d in db.upsert_deals(alert.id, matches) if not d.extra.get("cached")]  # cached prices never email
    cached = [(d.date, d.price_cash) for d in found if d.extra.get("cached")]
    if cached:
        predict.record_points(alert, cached)
    db.mark_checked(alert.id)
    if uses_serpapi and serp_ok:
        db.mark_serpapi(alert.id)
    channels = []
    owner = db.get_user(alert.user_id) if alert.user_id else None
    group = db.get_group(alert.group_id) if alert.group_id else None
    to = db.group_emails(group["id"]) if group else ([owner["email"]] if owner else [])
    to = db.deal_recipients(to)  # opt-in per person, sent to their confirmed other address if they set one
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
        except Exception as e:  # an email problem shouldn't stop the Discord post
            errors.append(f"notify: {e}")
        if group:
            from . import discord_bot
            try:
                if discord_bot.post_group_deals(dict(group), alert, new):
                    channels.append("discord-group")
            except Exception as e:
                errors.append(f"discord group: {e}")
        db.mark_notified([i for i, _ in new])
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
