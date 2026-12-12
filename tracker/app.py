"""Web UI.  Run:  uvicorn tracker.app:app --reload   then open http://localhost:8000"""
from __future__ import annotations
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from . import config, db, runner
from .models import Alert, CABINS
from .notify import describe

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
templates.env.globals.update(describe=describe, config=config)


def _poller():
    while True:
        time.sleep(5)
        try:
            runner.check_all()
        except Exception as e:  # never let the background loop die
            print("poll error:", e)
        time.sleep(config.CHECK_INTERVAL_MINUTES * 60)


@asynccontextmanager
async def lifespan(_):
    if config.CHECK_INTERVAL_MINUTES > 0:
        threading.Thread(target=_poller, daemon=True).start()
    yield

app = FastAPI(title="Flight Tracker", lifespan=lifespan)


def _opt_int(v: str):
    return int(v) if str(v).strip() != "" else None


def _opt_float(v: str):
    return float(v) if str(v).strip() != "" else None


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse(request, "index.html", {
        "alerts": db.list_alerts(),
        "sample_mode": not config.SEATS_AERO_API_KEY or not config.SERPAPI_API_KEY,
    })


@app.get("/alerts/new", response_class=HTMLResponse)
def new_alert(request: Request):
    return templates.TemplateResponse(request, "form.html", {"a": None, "cabins": CABINS})


@app.get("/alerts/{alert_id}/edit", response_class=HTMLResponse)
def edit_alert(request: Request, alert_id: int):
    a = db.get_alert(alert_id) or _404()
    return templates.TemplateResponse(request, "form.html", {"a": a, "cabins": CABINS})


@app.post("/alerts")
def save_alert(
    id: str = Form(""), kind: str = Form("award"), origin: str = Form(...), destination: str = Form(...),
    start_date: str = Form(...), end_date: str = Form(...), cabin: str = Form("business"),
    travelers: int = Form(1), max_stops: str = Form("1"), min_premium_pct: int = Form(75),
    max_fees: str = Form(""), max_points: str = Form(""), airlines: str = Form(""), programs: str = Form(""),
    hotel_max_nightly: str = Form(""), hotel_min_rating: str = Form("4.0"),
    hotel_check_in: str = Form(""), hotel_check_out: str = Form(""), hotel_city: str = Form(""), name: str = Form(""),
    notify_email: bool = Form(False), notify_sms: bool = Form(False), notify_push: bool = Form(False),
):
    a = Alert(origin=origin.upper().strip(), destination=destination.upper().strip(), start_date=start_date,
              end_date=end_date, kind=kind, cabin=cabin, travelers=travelers, max_stops=_opt_int(max_stops),
              min_premium_pct=min_premium_pct, max_fees=_opt_float(max_fees), max_points=_opt_int(max_points),
              airlines=airlines.upper(), programs=programs.lower(), hotel_max_nightly=_opt_float(hotel_max_nightly),
              hotel_min_rating=_opt_float(hotel_min_rating), hotel_check_in=hotel_check_in,
              hotel_check_out=hotel_check_out, hotel_city=hotel_city.strip(), name=name.strip(), notify_email=notify_email, notify_sms=notify_sms,
              notify_push=notify_push, id=_opt_int(id))
    aid = db.save_alert(a)
    a.id = aid
    runner.check(a)
    return RedirectResponse(f"/alerts/{aid}", status_code=303)


@app.post("/alerts/{alert_id}/delete")
def delete_alert(alert_id: int):
    db.delete_alert(alert_id)
    return RedirectResponse("/", status_code=303)


@app.post("/alerts/{alert_id}/check")
def search_again(alert_id: int):
    a = db.get_alert(alert_id) or _404()
    runner.check(a)
    return RedirectResponse(f"/alerts/{alert_id}", status_code=303)


@app.get("/alerts/{alert_id}", response_class=HTMLResponse)
def alert_results(request: Request, alert_id: int):
    a = db.get_alert(alert_id) or _404()
    rows = db.deals_for(alert_id)
    flights = sorted([r for r in rows if r[1].kind != "hotel"],
                     key=lambda r: (r[1].price_points or 0, r[1].price_cash or 0))
    hotels = sorted([r for r in rows if r[1].kind == "hotel"], key=lambda r: r[1].price_cash or 0)
    return templates.TemplateResponse(request, "results.html", {"a": a, "flights": flights, "hotels": hotels})


@app.get("/deals/{deal_id}", response_class=HTMLResponse)
def deal_page(request: Request, deal_id: int):
    found = db.get_deal(deal_id) or _404()
    alert_id, d = found
    return templates.TemplateResponse(request, "deal.html", {"d": d, "deal_id": deal_id, "alert_id": alert_id})


@app.post("/deals/{deal_id}/approve", response_class=HTMLResponse)
def approve(request: Request, deal_id: int, confirm: bool = Form(False)):
    """Approval only records your decision and opens the booking page.
    It never submits a purchase or spends points."""
    found = db.get_deal(deal_id) or _404()
    alert_id, d = found
    if not confirm:
        return RedirectResponse(f"/deals/{deal_id}?need_confirm=1", status_code=303)
    db.record_approval(deal_id, "approved", describe(d))
    return templates.TemplateResponse(request, "handoff.html", {"d": d, "deal_id": deal_id, "alert_id": alert_id})


@app.post("/deals/{deal_id}/skip")
def skip(deal_id: int):
    found = db.get_deal(deal_id) or _404()
    db.record_approval(deal_id, "skipped")
    return RedirectResponse(f"/alerts/{found[0]}", status_code=303)


@app.get("/approvals", response_class=HTMLResponse)
def approvals(request: Request):
    return templates.TemplateResponse(request, "approvals.html", {"rows": db.approvals()})


def _404():
    raise HTTPException(404)
