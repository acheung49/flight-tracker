"""Plain-language airport lookup: people type a city or airport, we store IATA codes."""
from __future__ import annotations
import re

# code, city, country, metro group (airports people treat as interchangeable)
AIRPORTS = [
    ("SFO", "San Francisco", "USA", "bayarea"), ("OAK", "Oakland", "USA", "bayarea"), ("SJC", "San Jose", "USA", "bayarea"),
    ("LAX", "Los Angeles", "USA", "la"), ("BUR", "Burbank", "USA", "la"), ("SNA", "Orange County", "USA", "la"), ("LGB", "Long Beach", "USA", "la"),
    ("SAN", "San Diego", "USA", ""), ("SEA", "Seattle", "USA", ""), ("PDX", "Portland", "USA", ""), ("LAS", "Las Vegas", "USA", ""),
    ("PHX", "Phoenix", "USA", ""), ("DEN", "Denver", "USA", ""), ("SLC", "Salt Lake City", "USA", ""), ("DFW", "Dallas", "USA", "dallas"),
    ("DAL", "Dallas Love Field", "USA", "dallas"), ("IAH", "Houston", "USA", "houston"), ("HOU", "Houston Hobby", "USA", "houston"),
    ("AUS", "Austin", "USA", ""), ("ORD", "Chicago", "USA", "chicago"), ("MDW", "Chicago Midway", "USA", "chicago"),
    ("MSP", "Minneapolis", "USA", ""), ("DTW", "Detroit", "USA", ""), ("ATL", "Atlanta", "USA", ""), ("MIA", "Miami", "USA", "miami"),
    ("FLL", "Fort Lauderdale", "USA", "miami"), ("MCO", "Orlando", "USA", ""), ("TPA", "Tampa", "USA", ""), ("CLT", "Charlotte", "USA", ""),
    ("JFK", "New York JFK", "USA", "nyc"), ("EWR", "Newark", "USA", "nyc"), ("LGA", "New York LaGuardia", "USA", "nyc"),
    ("BOS", "Boston", "USA", ""), ("PHL", "Philadelphia", "USA", ""), ("IAD", "Washington Dulles", "USA", "dc"),
    ("DCA", "Washington National", "USA", "dc"), ("BWI", "Baltimore", "USA", "dc"), ("HNL", "Honolulu", "USA", ""),
    ("OGG", "Maui", "USA", ""), ("ANC", "Anchorage", "USA", ""),
    ("YVR", "Vancouver", "Canada", ""), ("YYZ", "Toronto", "Canada", ""), ("YUL", "Montreal", "Canada", ""), ("YYC", "Calgary", "Canada", ""),
    ("MEX", "Mexico City", "Mexico", ""), ("CUN", "Cancun", "Mexico", ""), ("SJD", "Los Cabos", "Mexico", ""),
    ("LHR", "London Heathrow", "UK", "london"), ("LGW", "London Gatwick", "UK", "london"), ("CDG", "Paris", "France", "paris"),
    ("ORY", "Paris Orly", "France", "paris"), ("AMS", "Amsterdam", "Netherlands", ""), ("FRA", "Frankfurt", "Germany", ""),
    ("MUC", "Munich", "Germany", ""), ("ZRH", "Zurich", "Switzerland", ""), ("MAD", "Madrid", "Spain", ""), ("BCN", "Barcelona", "Spain", ""),
    ("FCO", "Rome", "Italy", ""), ("MXP", "Milan", "Italy", ""), ("LIS", "Lisbon", "Portugal", ""), ("DUB", "Dublin", "Ireland", ""),
    ("IST", "Istanbul", "Turkey", ""), ("ATH", "Athens", "Greece", ""), ("CPH", "Copenhagen", "Denmark", ""), ("VIE", "Vienna", "Austria", ""),
    ("DXB", "Dubai", "UAE", ""), ("AUH", "Abu Dhabi", "UAE", ""), ("DOH", "Doha", "Qatar", ""),
    ("PVG", "Shanghai Pudong", "China", "shanghai"), ("SHA", "Shanghai Hongqiao", "China", "shanghai"),
    ("PEK", "Beijing", "China", "beijing"), ("PKX", "Beijing Daxing", "China", "beijing"), ("CAN", "Guangzhou", "China", ""),
    ("SZX", "Shenzhen", "China", ""), ("CTU", "Chengdu", "China", ""), ("HKG", "Hong Kong", "Hong Kong", ""), ("MFM", "Macau", "Macau", ""),
    ("TPE", "Taipei", "Taiwan", ""), ("NRT", "Tokyo Narita", "Japan", "tokyo"), ("HND", "Tokyo Haneda", "Japan", "tokyo"),
    ("KIX", "Osaka", "Japan", ""), ("ICN", "Seoul", "South Korea", ""), ("MNL", "Manila", "Philippines", ""), ("CEB", "Cebu", "Philippines", ""),
    ("SGN", "Ho Chi Minh City", "Vietnam", "vietnam"), ("HAN", "Hanoi", "Vietnam", "vietnam"), ("DAD", "Da Nang", "Vietnam", "vietnam"),
    ("BKK", "Bangkok", "Thailand", ""), ("HKT", "Phuket", "Thailand", ""), ("CNX", "Chiang Mai", "Thailand", ""),
    ("SIN", "Singapore", "Singapore", ""), ("KUL", "Kuala Lumpur", "Malaysia", ""), ("DPS", "Bali", "Indonesia", ""),
    ("CGK", "Jakarta", "Indonesia", ""), ("REP", "Siem Reap", "Cambodia", ""), ("PNH", "Phnom Penh", "Cambodia", ""),
    ("DEL", "Delhi", "India", ""), ("BOM", "Mumbai", "India", ""), ("BLR", "Bangalore", "India", ""), ("MLE", "Maldives", "Maldives", ""),
    ("SYD", "Sydney", "Australia", ""), ("MEL", "Melbourne", "Australia", ""), ("BNE", "Brisbane", "Australia", ""), ("AKL", "Auckland", "New Zealand", ""),
    ("GRU", "Sao Paulo", "Brazil", ""), ("EZE", "Buenos Aires", "Argentina", ""), ("LIM", "Lima", "Peru", ""), ("BOG", "Bogota", "Colombia", ""),
    ("JNB", "Johannesburg", "South Africa", ""), ("CPT", "Cape Town", "South Africa", ""), ("CAI", "Cairo", "Egypt", ""), ("NBO", "Nairobi", "Kenya", ""),
]
METRO_NAMES = {"bayarea": "San Francisco Bay Area", "la": "Los Angeles area", "nyc": "New York area", "dc": "Washington DC area",
               "chicago": "Chicago area", "london": "London area", "paris": "Paris area", "tokyo": "Tokyo area",
               "shanghai": "Shanghai area", "beijing": "Beijing area", "dallas": "Dallas area", "houston": "Houston area",
               "miami": "Miami area", "vietnam": "Anywhere in Vietnam"}
BY_CODE = {a[0]: a for a in AIRPORTS}
CITY_OF = {a[0]: a[1] for a in AIRPORTS}


def label(code: str) -> str:
    a = BY_CODE.get(code)
    return f"{a[1]} ({code})" if a else code


def metro_codes(metro: str) -> list[str]:
    return [a[0] for a in AIRPORTS if a[3] == metro]


def options() -> list[dict]:
    """Choices for the autocomplete list: metro areas first, then each airport."""
    out = [{"label": f"{name} ({', '.join(metro_codes(m))})", "codes": ",".join(metro_codes(m))} for m, name in METRO_NAMES.items()]
    out += [{"label": f"{a[1]}, {a[2]} ({a[0]})", "codes": a[0]} for a in AIRPORTS]
    return out


def parse(text: str) -> str:
    """Turn what someone typed into comma-separated codes.
    Accepts 'SFO', 'sfo, oak', 'San Francisco Bay Area (SFO, OAK, SJC)', 'Da Nang', 'Shanghai'."""
    text = (text or "").strip()
    if not text:
        return ""
    paren = re.search(r"\(([^)]*)\)\s*$", text)
    if paren:
        codes = re.findall(r"[A-Za-z]{3}", paren.group(1))
        if codes:
            return ",".join(c.upper() for c in codes)
    parts = [p.strip() for p in re.split(r"[,/]", text) if p.strip()]
    if parts and all(re.fullmatch(r"[A-Za-z]{3}", p) for p in parts):
        return ",".join(p.upper() for p in parts)
    low = text.lower()
    for m, name in METRO_NAMES.items():
        if low == name.lower():
            return ",".join(metro_codes(m))
    hits = [a for a in AIRPORTS if a[1].lower() == low]
    if not hits:
        hits = [a for a in AIRPORTS if a[1].lower().startswith(low) or low in a[1].lower()]
    if hits:
        metro = hits[0][3]
        return ",".join(metro_codes(metro)) if metro and len(hits) > 1 else ",".join(h[0] for h in hits[:3])
    return ""
