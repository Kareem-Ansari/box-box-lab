"""Give 2018 tyres the names used since 2019.

Until 2018 a compound's name meant one rubber all year (HYPERSOFT, ULTRASOFT, ...).
Since 2019 SOFT, MEDIUM and HARD mean the softest, middle and hardest of the three
brought to that weekend. The table lists each 2018 weekend's three, softest first.
"""

HYPER, ULTRA, SUPER = "HYPERSOFT", "ULTRASOFT", "SUPERSOFT"
SOFT, MEDIUM, HARD = "SOFT", "MEDIUM", "HARD"

NOMINATED_2018 = {
    "Abu Dhabi Grand Prix": (HYPER, ULTRA, SUPER),
    "Australian Grand Prix": (ULTRA, SUPER, SOFT),
    "Austrian Grand Prix": (ULTRA, SUPER, SOFT),
    "Azerbaijan Grand Prix": (ULTRA, SUPER, SOFT),
    "Bahrain Grand Prix": (SUPER, SOFT, MEDIUM),
    "Belgian Grand Prix": (SUPER, SOFT, MEDIUM),
    "Brazilian Grand Prix": (SUPER, SOFT, MEDIUM),
    "British Grand Prix": (SOFT, MEDIUM, HARD),
    "Canadian Grand Prix": (HYPER, ULTRA, SUPER),
    "Chinese Grand Prix": (ULTRA, SOFT, MEDIUM),
    "French Grand Prix": (ULTRA, SUPER, SOFT),
    "German Grand Prix": (ULTRA, SOFT, MEDIUM),
    "Hungarian Grand Prix": (ULTRA, SOFT, MEDIUM),
    "Italian Grand Prix": (SUPER, SOFT, MEDIUM),
    "Japanese Grand Prix": (SUPER, SOFT, MEDIUM),
    "Mexican Grand Prix": (HYPER, ULTRA, SUPER),
    "Monaco Grand Prix": (HYPER, ULTRA, SUPER),
    "Russian Grand Prix": (HYPER, ULTRA, SOFT),
    "Singapore Grand Prix": (HYPER, ULTRA, SOFT),
    "Spanish Grand Prix": (SUPER, SOFT, MEDIUM),
    "United States Grand Prix": (ULTRA, SUPER, SOFT),
}


def modern_names(laps):
    """Return the laps with 2018 compounds renamed to SOFT, MEDIUM and HARD."""
    compound = laps["compound"].astype(object)
    for race, nominated in NOMINATED_2018.items():
        rows = (laps["season"] == 2018) & (laps["race"] == race)
        names = dict(zip(nominated, (SOFT, MEDIUM, HARD), strict=True))
        compound[rows] = compound[rows].replace(names)
    return laps.assign(compound=compound)
