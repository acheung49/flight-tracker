"""Which bank and credit card points can be moved into each airline program, and at
what ratio, so a points deal can say "you could pay for this with Amex points".

Ratios change a few times a year. CHECKED says when this table was last compared
with public transfer charts; update it together with the table."""
import math

CHECKED = "December 2026"
SOURCE = "https://thepointsinvestor.com/tools/transfer-partner-map/"

BANKS = {
    "chase": ("Chase Ultimate Rewards", "Sapphire Preferred / Reserve and Ink Preferred cards"),
    "amex": ("Amex Membership Rewards", "Platinum, Gold and other Membership Rewards cards"),
    "citi": ("Citi ThankYou", "Strata Premier / Elite; other Citi cards transfer at a lower rate"),
    "capitalone": ("Capital One Miles", "Venture X, Venture and Spark Miles cards"),
    "bilt": ("Bilt Rewards", "Bilt cards"),
    "wellsfargo": ("Wells Fargo Rewards", "Autograph and Autograph Journey cards"),
    "usbank": ("U.S. Bank Altitude", "Altitude Reserve (closed to new applicants)"),
}

# Ratio is (bank points, airline miles): (1, 1) means 1,000 -> 1,000; (5, 4) means 1,000 -> 800.
_1 = (1, 1)
PROGRAMS = {
    # seats.aero source: (program name, {bank: ratio}, transfer-time note)
    "aeroplan": ("Air Canada Aeroplan", {"chase": _1, "amex": _1, "capitalone": _1, "bilt": _1}, ""),
    "united": ("United MileagePlus", {"chase": _1, "bilt": _1}, ""),
    "american": ("American AAdvantage", {"citi": _1}, ""),
    "delta": ("Delta SkyMiles", {"amex": _1}, ""),
    "alaska": ("Alaska Atmos Rewards", {"bilt": _1}, ""),
    "flyingblue": ("Air France/KLM Flying Blue", {b: _1 for b in BANKS}, ""),
    "virginatlantic": ("Virgin Atlantic Flying Club", {"chase": _1, "amex": _1, "citi": _1, "capitalone": _1, "bilt": _1, "wellsfargo": _1}, ""),
    "lifemiles": ("Avianca LifeMiles", {"amex": _1, "citi": _1, "capitalone": _1, "bilt": _1, "wellsfargo": _1, "usbank": _1},
                  "Can take up to about 2 days to arrive."),
    "british": ("British Airways Avios", {"chase": _1, "amex": _1, "capitalone": _1, "bilt": _1, "wellsfargo": _1}, ""),
    "iberia": ("Iberia Plus", {"chase": _1, "amex": _1, "bilt": _1, "wellsfargo": _1}, ""),
    "aerlingus": ("Aer Lingus AerClub", {"chase": _1, "amex": _1, "bilt": _1, "wellsfargo": _1}, ""),
    "cathay": ("Cathay Pacific Asia Miles", {"chase": _1, "amex": (5, 4), "citi": _1, "capitalone": _1, "bilt": _1, "wellsfargo": _1}, ""),
    "connectmiles": ("Copa ConnectMiles", {"citi": _1, "capitalone": (4, 3)}, ""),
    "emirates": ("Emirates Skywards", {"amex": (5, 4), "citi": (5, 4), "capitalone": (4, 3), "bilt": _1}, ""),
    "etihad": ("Etihad Guest", {"citi": _1, "capitalone": _1, "bilt": _1}, ""),
    "eva": ("EVA Infinity MileageLands", {"citi": _1, "capitalone": (4, 3)}, ""),
    "ethiopian": ("Ethiopian ShebaMiles", {"usbank": _1}, ""),
    "finnair": ("Finnair Plus", {"capitalone": _1}, ""),
    "jal": ("Japan Airlines Mileage Bank", {"citi": _1, "capitalone": (4, 3), "bilt": _1}, ""),
    "ana": ("ANA Mileage Club", {"amex": _1}, "Usually takes 2 to 5 days to arrive."),
    "jetblue": ("JetBlue TrueBlue", {"chase": _1, "amex": (5, 4), "citi": _1, "capitalone": (5, 3), "bilt": _1, "wellsfargo": _1}, ""),
    "qantas": ("Qantas Frequent Flyer", {"chase": _1, "amex": _1, "citi": _1, "capitalone": _1, "usbank": _1}, ""),
    "qatar": ("Qatar Privilege Club", {"amex": _1, "citi": _1, "capitalone": _1, "bilt": _1}, ""),
    "singapore": ("Singapore KrisFlyer", {"chase": _1, "amex": _1, "citi": _1, "capitalone": _1},
                  "Can take up to about 2 days to arrive."),
    "southwest": ("Southwest Rapid Rewards", {"chase": _1, "bilt": _1}, ""),
    "tap": ("TAP Miles&Go", {"capitalone": _1, "bilt": _1}, ""),
    "thai": ("Thai Royal Orchid Plus", {"citi": _1}, ""),
    "turkish": ("Turkish Miles&Smiles", {"citi": _1, "capitalone": _1, "bilt": _1}, ""),
    "aeromexico": ("Aeromexico Rewards", {"amex": (1, 1.6), "capitalone": _1}, ""),
    # No US bank transfers right now.
    "eurobonus": ("SAS EuroBonus", {}, ""),
    "smiles": ("GOL Smiles", {}, ""),
    "velocity": ("Virgin Australia Velocity", {}, ""),
    "saudia": ("Saudia Alfursan", {}, ""),
}


def program_name(source: str) -> str:
    p = PROGRAMS.get((source or "").lower())
    return p[0] if p else (source or "").title()


def _ratio_text(r) -> str:
    bank, miles = r
    if bank == miles:
        return "1:1"
    return f"1,000 → {1000 * miles / bank:,.0f}"


def guide(source: str, miles: int | None = None, travelers: int = 1) -> dict | None:
    """Transfer options for one award program, tailored to one flight: how many bank
    points it takes to cover `miles` per traveler. None when the program is unknown."""
    p = PROGRAMS.get((source or "").lower())
    if not p:
        return None
    name, partners, timing = p
    need = (miles or 0) * max(1, travelers or 1)
    options = []
    for bank, r in partners.items():
        bank_pts = math.ceil(need * r[0] / r[1] / 1000) * 1000 if need else None
        options.append({"bank": BANKS[bank][0], "cards": BANKS[bank][1], "ratio": _ratio_text(r),
                        "even": r[0] == r[1], "per": r[1] / r[0], "bank_points": bank_pts})
    options.sort(key=lambda o: (o["bank_points"] or 0, -o["per"], o["bank"]))
    return {"program": name, "options": options, "timing": timing, "miles_needed": need or None,
            "checked": CHECKED, "source": SOURCE}


def summary(source: str) -> str:
    """One line for the bot, e.g. 'Amex 1:1, Citi 1:1, Chase 1:1'."""
    g = guide(source)
    if not g:
        return ""
    if not g["options"]:
        return "no bank or credit card transfers"
    return ", ".join(f"{o['bank']} {o['ratio']}" for o in g["options"])
