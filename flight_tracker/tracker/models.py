from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Optional

CABINS = ["economy", "premium", "business", "first"]
CABIN_RANK = {c: i for i, c in enumerate(CABINS)}


@dataclass
class Alert:
    origin: str                      # comma list of IATA codes, e.g. "PVG,SHA"
    destination: str                 # comma list, e.g. "SFO,SJC"
    start_date: str                  # YYYY-MM-DD
    end_date: str
    kind: str = "award"              # "award" (points) or "cash"
    cabin: str = "business"          # minimum cabin
    travelers: int = 1
    max_stops: Optional[int] = 1
    min_premium_pct: int = 75        # % of distance flown in `cabin` or higher
    max_fees: Optional[float] = 200  # taxes/fees in CURRENCY (award) or total fare (cash)
    max_points: Optional[int] = 160000
    airlines: str = ""               # comma list of carrier codes; empty = all
    programs: str = ""               # comma list of seats.aero sources; empty = all
    hotel_max_nightly: Optional[float] = None  # set to also track hotels at destination
    hotel_min_rating: Optional[float] = 4.0
    hotel_check_in: str = ""          # defaults to start_date
    hotel_check_out: str = ""         # defaults to end_date + 1 day
    hotel_city: str = ""              # defaults to the destination airport's city
    name: str = ""
    notify_email: bool = True
    notify_sms: bool = False
    notify_push: bool = True
    active: bool = True
    history_watch: bool = False       # just collect prices for a route (rolling dates, no deal emails)
    id: Optional[int] = None
    user_id: Optional[int] = None
    group_id: Optional[int] = None

    def as_dict(self):
        return asdict(self)

    def airline_list(self):
        return [a.strip().upper() for a in self.airlines.split(",") if a.strip()]

    def program_list(self):
        return [p.strip().lower() for p in self.programs.split(",") if p.strip()]


@dataclass
class Segment:
    flight_number: str
    origin: str
    destination: str
    departs_at: str
    arrives_at: str
    distance: int = 0
    cabin: str = "business"
    aircraft: str = ""
    duration_min: int = 0            # flight time when the source reports it


@dataclass
class Deal:
    kind: str                        # award | cash | hotel
    key: str                         # stable id for de-duplication
    title: str
    date: str
    price_points: Optional[int] = None
    price_cash: Optional[float] = None
    currency: str = "USD"
    program: str = ""
    cabin: str = ""
    stops: int = 0
    carriers: list[str] = field(default_factory=list)
    premium_pct: Optional[float] = None
    seats_left: Optional[int] = None
    segments: list[Segment] = field(default_factory=list)
    booking_url: str = ""
    extra: dict = field(default_factory=dict)
