"""IATA city codes, so one search covers every airport in a city."""
from __future__ import annotations

# Airports that share an IATA city code, so one search covers them all
CITY = {"HND": "TYO", "NRT": "TYO", "KIX": "OSA", "ITM": "OSA", "PVG": "SHA", "SHA": "SHA", "LHR": "LON", "LGW": "LON",
        "CDG": "PAR", "ORY": "PAR", "JFK": "NYC", "EWR": "NYC", "LGA": "NYC", "ICN": "SEL", "GMP": "SEL",
        "ORD": "CHI", "MDW": "CHI", "IAD": "WAS", "DCA": "WAS", "BWI": "WAS", "TPE": "TPE", "TSA": "TPE"}


def place(codes: str) -> str:
    """One code for the search: a shared city code if every airport is in it, else the first airport."""
    parts = [c.strip().upper() for c in codes.split(",") if c.strip()]
    cities = {CITY.get(c) for c in parts}
    return cities.pop() if len(cities) == 1 and None not in cities else parts[0]
