"""Email (SMTP, e.g. Gmail app password), phone push (ntfy.sh), SMS (Twilio). All optional."""
from __future__ import annotations
import smtplib
from email.message import EmailMessage
import httpx
from . import config
from .models import Alert, Deal


def seats_text(d: Deal, travelers: int = 1) -> str:
    if not d.seats_left:
        return ""
    s = f"{d.seats_left} seat{'s' if d.seats_left > 1 else ''} left"
    return s + (f" (not enough for {travelers})" if d.seats_left < travelers else "")


def describe(d: Deal, travelers: int = 1) -> str:
    if d.kind == "award":
        price = f"{d.price_points:,} pts + {d.currency} {d.price_cash or 0:,.0f}"
        more = f"{d.stops} stop(s), {d.premium_pct:.0f}% {d.cabin}" if d.premium_pct is not None else f"{d.stops} stop(s)"
        seats = f", {seats_text(d, travelers)}" if d.seats_left else ""
        return f"{d.date} {d.title}: {price} ({more}{seats}) via {', '.join(d.carriers)}"
    if d.kind == "hotel":
        return f"{d.title}: {d.currency} {d.price_cash:,.0f}/night, rating {d.extra.get('rating')}"
    return f"{d.date} {d.title}: {d.currency} {d.price_cash:,.0f}, {d.stops} stop(s)"


def _smtp_send(to: str, subject: str, body: str):
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, f"{config.SMTP_FROM_NAME} <{config.SMTP_USER}>", to
    msg.set_content(body)
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT) as s:
        s.starttls()
        s.login(config.SMTP_USER, config.SMTP_PASSWORD)
        s.send_message(msg)


def send_group_invite(to: str, inviter: str, group_name: str) -> bool:
    if not (config.SMTP_USER and config.SMTP_PASSWORD):
        print(f"[group invite for {to}] {inviter} added you to {group_name}")
        return False
    _smtp_send(to, f"{inviter} added you to \"{group_name}\" on Flight Tracker",
               f"{inviter} added you to the trip group \"{group_name}\" on Flight Tracker.\n\n"
               "You can see the group's deals and approve them in the app. If you'd like an email when a "
               "new deal shows up, turn on deal emails on the app's home page (they're off unless you do).\n\n"
               f"Open it here and sign in with this email address (no password needed):\n{config.BASE_URL}\n")
    return True


def send_alt_confirm(to: str, owner: str, link: str) -> bool:
    if not (config.SMTP_USER and config.SMTP_PASSWORD):
        print(f"[confirm other address {to} for {owner}] {link}")
        return False
    _smtp_send(to, "Confirm this address for Flight Tracker deal emails",
               f"{owner} asked Flight Tracker to send their deal emails to this address.\n\n"
               f"If that's you, confirm here:\n{link}\n\n"
               "The link works once and expires in 3 days. If you didn't ask for this, ignore this email "
               "and nothing will be sent here.")
    return True


def send_prediction(alert: Alert, guess: dict, to: list[str], group_name: str = "") -> bool:
    """One email when a new prediction is made. Always says plainly that it's a guess."""
    route = alert.name or f"{alert.origin} → {alert.destination}"
    subject = f"🔮 Prediction: {route} {guess['headline'][0].lower() + guess['headline'][1:]}"
    if group_name:
        subject += f" [{group_name}]"
    body = "\n".join([
        "This is a PREDICTION, not a deal. Prices may not drop.", "",
        guess["headline"] + f" ({guess['confidence']} confidence).", "", "Why we think so:",
        *[f"• {r}" for r in guess["reasons"]],
        *([""] + ["News:"] + [f"• {n['title']}" for n in guess["news"]] if guess["news"] else []), "",
        f"See it: {config.BASE_URL}/alerts/{alert.id}",
        "We'll keep checking and tell you on the alert's page whether it came true.", "",
        f"Turn off deal emails: {config.BASE_URL}/email-settings"])
    if not (alert.notify_email and config.SMTP_USER and config.SMTP_PASSWORD and to):
        print(f"[prediction for alert {alert.id}] {subject}")
        return False
    for r in to:
        _smtp_send(r, subject, body)
    return True


def send(alert: Alert, new: list[tuple[int, Deal]], to_email: str | list[str] = "", is_admin: bool = True,
         group_name: str = "") -> list[str]:
    """Email goes to the alert's owner. Phone push and SMS use the site owner's
    ntfy topic / phone number, so they only fire for admin-owned alerts for now."""
    if not new:
        return []
    sent = []
    recipients = [to_email] if isinstance(to_email, str) else list(to_email)
    recipients = [r for r in recipients if r]
    subject = f"✈ {len(new)} new deal(s): {alert.name or (alert.origin + ' → ' + alert.destination)}"
    if group_name:
        subject += f" [{group_name}]"
    from . import rating
    ctx = rating.context(alert)
    lines = []
    for i, d in new[:15]:
        r = rating.rate(d, alert, ctx)
        label = ""
        if r and r.get("score") is not None:
            label = f"[{r['label']}, {r['score']}/100] "
        lines.append(f"• {label}{describe(d, alert.travelers)}\n  Review & approve: {config.BASE_URL}/deals/{i}")
    body = "\n".join(lines) + f"\n\nTurn off deal emails: {config.BASE_URL}/email-settings"

    if alert.notify_email and config.SMTP_USER and recipients:
        for r in recipients:  # one email each, so members don't see each other's addresses
            _smtp_send(r, subject, body)
        sent.append("email")

    if is_admin and alert.notify_push and config.NTFY_TOPIC:
        best_id, best = new[0]
        httpx.post(f"https://ntfy.sh/{config.NTFY_TOPIC}", content=body[:3500].encode(),
                   headers={"Title": subject.encode("ascii", "ignore").decode().strip(),
                            "Click": f"{config.BASE_URL}/deals/{best_id}", "Tags": "airplane"}, timeout=20)
        sent.append("push")

    if is_admin and config.DISCORD_WEBHOOK_URL:
        send_discord(alert, new)
        sent.append("discord")

    if is_admin and alert.notify_sms and config.TWILIO_SID and config.NOTIFY_SMS_TO:
        best_id, best = new[0]
        text = f"{subject}\nBest: {describe(best)}\n{config.BASE_URL}/deals/{best_id}"
        httpx.post(f"https://api.twilio.com/2010-04-01/Accounts/{config.TWILIO_SID}/Messages.json",
                   data={"From": config.TWILIO_FROM, "To": config.NOTIFY_SMS_TO, "Body": text[:1500]},
                   auth=(config.TWILIO_SID, config.TWILIO_TOKEN), timeout=20)
        sent.append("sms")
    return sent


def send_discord(alert: Alert, new: list[tuple[int, Deal]]):
    """Post new deals to a Discord channel via its webhook (one embed per deal, max 10)."""
    embeds = deal_embeds(new, alert)
    content = f"✈️ {len(new)} new deal{'s' if len(new) != 1 else ''}: **{alert.name or (alert.origin + ' → ' + alert.destination)}**"
    if len(new) > 10:
        content += " (showing 10, see the app for all)"
    httpx.post(config.DISCORD_WEBHOOK_URL, json={"username": "Flight Tracker", "content": content,
               "embeds": embeds, "allowed_mentions": {"parse": []}}, timeout=20).raise_for_status()


def deal_embeds(new: list[tuple[int, Deal]], alert: Alert) -> list[dict]:
    from . import rating
    ctx = rating.context(alert)
    travelers = alert.travelers
    embeds = []
    for i, d in new[:10]:
        if d.kind == "award":
            price = f"**{d.price_points:,} pts** + ${d.price_cash or 0:,.0f}"
        elif d.kind == "hotel":
            price = f"**${d.price_cash:,.0f}**/night"
        else:
            price = f"**${d.price_cash:,.0f}**"
        bits = [price, d.date]
        r = rating.rate(d, alert, ctx)
        if r and r.get("score") is not None:
            bits.insert(0, f"{'🔥 ' if r['tone'] == 'great' else ''}{r['label']} ({r['score']}/100)")
        if d.kind != "hotel":
            bits.append("Nonstop" if d.stops == 0 else f"{d.stops} stop{'s' if d.stops > 1 else ''}")
            if d.premium_pct is not None and d.kind == "award":
                bits.append(f"{d.premium_pct:.0f}% {d.cabin}")
            if d.seats_left:
                bits.append(seats_text(d, travelers))
        embeds.append({
            "title": d.title[:250], "url": f"{config.BASE_URL}/deals/{i}",
            "description": " · ".join(bits) + (f"\nvia {', '.join(d.carriers)}" if d.carriers else ""),
            "color": 0x2F5BEA if d.kind == "award" else (0x13845B if d.kind == "cash" else 0xFF7A59),
        })
    return embeds
