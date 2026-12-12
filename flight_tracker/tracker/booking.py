"""Hand-off links for booking. Nothing here buys anything: it only builds URLs
that open the program's or site's own search page for a specific itinerary."""
from urllib.parse import urlencode, quote

# seats.aero source name -> award search page. Where a program supports query
# parameters we prefill them; otherwise the link lands on the program's award search.
PROGRAM_SEARCH = {
    "aeroplan": "https://www.aircanada.com/aeroplan/redeem/availability/outbound?"
                "org0={o}&dest0={d}&departureDate0={date}&ADT={pax}&YTH=0&CHD=0&INF=0&INS=0&lang=en-CA&tripType=O&marketCode=INT",
    "united": "https://www.united.com/en/us/fsr/choose-flights?f={o}&t={d}&d={date}&tt=1&at=1&sc=7&px={pax}&taxng=1&newHP=True&clm=7&st=bestmatches&tqp=A",
    "american": "https://www.aa.com/booking/search?locale=en_US&pax={pax}&adult={pax}&type=OneWay&searchType=Award&cabin=&carriers=ALL&slices=%5B%7B%22orig%22:%22{o}%22,%22origNearby%22:false,%22dest%22:%22{d}%22,%22destNearby%22:false,%22date%22:%22{date}%22%7D%5D",
    "delta": "https://www.delta.com/flight-search/book-a-flight",
    "alaska": "https://www.alaskaair.com/search/results?A={pax}&O={o}&D={d}&OD={date}&RT=false&ShoppingMethod=onlineaward",
    "virginatlantic": "https://www.virginatlantic.com/flight-search/book-a-flight",
    "flyingblue": "https://wwws.airfrance.us/search/open-dates?pax={pax}:0:0:0:0:0:0:0&cabinClass=BUSINESS&activeConnection=0&connections={o}:A>{d}:A&bookingFlow=REWARD",
    "emirates": "https://www.emirates.com/us/english/book/",
    "qantas": "https://www.qantas.com/us/en/frequent-flyer/use-points/classic-flight-rewards.html",
    "etihad": "https://www.etihad.com/en-us/book",
    "lifemiles": "https://www.lifemiles.com/fly/find",
    "smiles": "https://www.smiles.com.br/home",
    "velocity": "https://www.virginaustralia.com/au/en/book/",
    "connectmiles": "https://www.copaair.com/en-us/connectmiles/",
    "eurobonus": "https://www.flysas.com/en/",
    "aeromexico": "https://www.aeromexico.com/en-us/club-premier",
    "jetblue": "https://www.jetblue.com/booking/flights?from={o}&to={d}&depart={date}&isMultiCity=false&noOfRoute=1&adults={pax}&children=0&infants=0&sharedMarket=false&roundTripFaresFlag=false&usePoints=true",
    "turkish": "https://www.turkishairlines.com/en-us/miles-and-smiles/",
    "singapore": "https://www.singaporeair.com/en_UK/us/plan-travel/book-flights/redeem-flights/",
    "cathay": "https://www.cathaypacific.com/cx/en_US/book-a-trip/redeem-flights/redeem-flight-awards.html",
    "ana": "https://www.ana.co.jp/en/us/amc/reference/tukau/award/",
    "jal": "https://www.jal.co.jp/jp/en/jmb/",
}


def award_link(program: str, origin: str, dest: str, date: str, pax: int = 1) -> str:
    tmpl = PROGRAM_SEARCH.get(program.lower())
    if not tmpl:
        return f"https://seats.aero/search?origins={quote(origin)}&destinations={quote(dest)}&date={date}"
    return tmpl.format(o=origin, d=dest, date=date, pax=pax)


def google_flights_link(origin: str, dest: str, date: str, cabin: str = "economy") -> str:
    q = f"Flights from {origin} to {dest} on {date} {cabin} class one way"
    return "https://www.google.com/travel/flights?" + urlencode({"q": q})
