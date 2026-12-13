"""Preload the June 2027 wedding trip alerts.  Run:  python -m tracker.seed
Safe to re-run: alerts with the same name are skipped."""
from . import db
from .models import Alert

BAY = "SFO,SJC,OAK"
VIETNAM = "DAD,SGN,HAN"

TRIP = [
    Alert(name="Wedding trip 1/3: Bay Area → Shanghai (business, points)",
          origin=BAY, destination="PVG,SHA", start_date="2027-06-03", end_date="2027-06-05",
          kind="award", cabin="business", max_stops=1, min_premium_pct=75, max_fees=200, max_points=160000,
          hotel_max_nightly=250, hotel_min_rating=4.3, hotel_city="Shanghai",
          hotel_check_in="2027-06-04", hotel_check_out="2027-06-10"),
    Alert(name="Wedding trip 2/3: Shanghai → Da Nang (economy, cash)",
          origin="PVG,SHA", destination="DAD", start_date="2027-06-09", end_date="2027-06-11",
          kind="cash", cabin="economy", max_stops=1, min_premium_pct=0, max_fees=350, max_points=None,
          hotel_max_nightly=200, hotel_min_rating=4.3, hotel_city="Da Nang",
          hotel_check_in="2027-06-10", hotel_check_out="2027-06-17"),
    Alert(name="Wedding trip 3/3: Vietnam → Bay Area (business, points)",
          origin=VIETNAM, destination=BAY, start_date="2027-06-16", end_date="2027-06-18",
          kind="award", cabin="business", max_stops=1, min_premium_pct=75, max_fees=200, max_points=160000),
    Alert(name="Wedding trip backup: Vietnam → Bay Area (economy, cash)",
          origin=VIETNAM, destination=BAY, start_date="2027-06-16", end_date="2027-06-18",
          kind="cash", cabin="economy", max_stops=1, min_premium_pct=0, max_fees=900, max_points=None),
]


# Route history watches (approved by Alan 2026-12-13): collect prices now so predictions have
# history next year. Rolling dates; cash ones cost 1 SerpApi search a week each.
WATCHES = [
    Alert(name="History: Bay Area → Tokyo (economy, cash)", origin=BAY, destination="HND,NRT",
          start_date="2027-01-01", end_date="2027-01-01", kind="cash", cabin="economy", max_stops=1,
          min_premium_pct=0, max_fees=5000, max_points=None, notify_email=False, notify_push=False, history_watch=True),
    Alert(name="History: Bay Area → Osaka (economy, cash)", origin=BAY, destination="KIX",
          start_date="2027-01-01", end_date="2027-01-01", kind="cash", cabin="economy", max_stops=1,
          min_premium_pct=0, max_fees=5000, max_points=None, notify_email=False, notify_push=False, history_watch=True),
    Alert(name="History: Bay Area → Tokyo (business, points)", origin=BAY, destination="HND,NRT",
          start_date="2027-01-01", end_date="2027-01-01", kind="award", cabin="business", max_stops=1,
          min_premium_pct=75, max_fees=1000, max_points=300000, notify_email=False, notify_push=False, history_watch=True),
    Alert(name="History: Bay Area → Osaka (business, points)", origin=BAY, destination="KIX",
          start_date="2027-01-01", end_date="2027-01-01", kind="award", cabin="business", max_stops=1,
          min_premium_pct=75, max_fees=1000, max_points=300000, notify_email=False, notify_push=False, history_watch=True),
]


def _add(email: str, alerts: list[Alert]):
    from dataclasses import replace
    from . import config
    db.add_invite(email, None)
    uid = db.upsert_user(email, is_admin=email.lower() in config.ADMIN_EMAILS)
    existing = {a.name for a, _ in db.list_alerts(uid)}
    for a in alerts:
        if a.name in existing:
            print("skip  ", a.name)
            continue
        a = replace(a, user_id=uid)
        a.id = db.save_alert(a)
        print("added ", a.name)


def add_watches(email: str):
    _add(email, WATCHES)


def auto_watches():
    """At startup: add the route watches once, to the owner's account, if the owner has signed in before."""
    from . import config
    if not config.ADMIN_EMAILS or db.get_setting("watches_v1"):
        return
    user = db.user_by_email(config.ADMIN_EMAILS[0])
    if not user:
        return  # try again next start
    add_watches(user["email"])
    db.set_setting("watches_v1", db.now())


def main(email: str | None = None):
    """Adds the trip to `email`'s account (default: the first ADMIN_EMAILS address)."""
    from . import config
    email = email or (config.ADMIN_EMAILS[0] if config.ADMIN_EMAILS else "")
    if not email:
        raise SystemExit("Set ADMIN_EMAILS in .env (or pass an email) so the alerts have an owner.")
    _add(email, TRIP)


if __name__ == "__main__":
    import sys
    main(sys.argv[1] if len(sys.argv) > 1 else None)
