"""Remove laps that would mislead a tyre wear model.

python -m boxbox clean            # data/laps.parquet -> data/clean_laps.parquet
python -m boxbox clean --gap 1.0  # a different traffic rule (0 turns it off)
"""

import pandas as pd

DRY = ["HYPERSOFT", "ULTRASOFT", "SUPERSOFT", "SOFT", "MEDIUM", "HARD"]
RACE = ["season", "race"]


def add_context(laps):
    """Add gap_ahead (seconds behind the previous car over the line) and wet_race."""
    laps = laps.sort_values(RACE + ["sesT"], ignore_index=True)
    laps["gap_ahead"] = laps.groupby(RACE)["sesT"].diff()
    wet = laps["compound"].isin(["INTERMEDIATE", "WET"]).fillna(False).astype(bool)
    laps["wet_race"] = wet.groupby([laps["season"], laps["race"]]).transform("any")
    return laps


def clean(laps, gap=1.5, report=False):
    """Return the clean laps. Takes the output of add_context."""
    rules = {
        "no lap time": laps["time"].isna(),
        "first lap": laps["lap"] == 1,
        "pit in/out lap": laps["pin"].notna() | laps["pout"].notna(),
        "not green": laps["status"] != "1",
        "in traffic": laps["gap_ahead"] < gap,
    }
    removed = pd.Series(False, index=laps.index)
    for name, rule in rules.items():
        rule = rule.fillna(True).astype(bool)  # unknown status counts as not green
        if report:
            print(f"{name:<16}{rule.sum():>8} match{(rule & ~removed).sum():>8} removed")
        removed |= rule
    return laps[~removed]


def clean_file(gap=1.5):
    """Clean the downloaded laps, save them, and report what each rule removed."""
    laps = add_context(pd.read_parquet("data/laps.parquet"))
    kept = clean(laps, gap, report=True)
    kept.to_parquet("data/clean_laps.parquet", index=False)
    print(
        f"Started with {len(laps)} laps, kept {len(kept)} "
        f"({(~kept['wet_race']).sum()} from dry races)."
    )
