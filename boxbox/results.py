"""Download race results from F1DB, and load them.

Source: https://github.com/f1db/f1db (CC BY 4.0). One release is pinned by its
SHA-256, so a changed or tampered file is refused. To move to a newer release,
update RELEASE and SHA256 together.
"""

import hashlib
import zipfile
from pathlib import Path

import pandas as pd
import requests

RELEASE = "v2026.23.0"
SHA256 = "4507ecb6ccdaba59a65432bcf2645bee9473a5d7ee04e70295c420a57a353780"
URL = f"https://github.com/f1db/f1db/releases/download/{RELEASE}/f1db-csv.zip"
ARCHIVE = Path("data/f1db-csv.zip")
RACE_RESULTS = "f1db-races-race-results.csv"
MAX_BYTES = 50_000_000  # the release is under 5 MB
MAX_UNPACKED_BYTES = 200_000_000
NOT_A_START = ["DNS", "DNQ", "DNPQ", "EX"]


def fetch(url=URL):
    """Return the file at `url`, refusing anything unreasonably large."""
    with requests.get(url, timeout=60, stream=True) as reply:
        reply.raise_for_status()
        body = bytearray()
        for chunk in reply.iter_content(65536):
            body += chunk
            if len(body) > MAX_BYTES:
                raise ValueError(f"file too large: {url}")
    return bytes(body)


def verify(content):
    """Refuse content that is not the pinned release."""
    found = hashlib.sha256(content).hexdigest()
    if found != SHA256:
        raise ValueError(f"checksum mismatch: expected {SHA256}, got {found}")


def download(path=ARCHIVE):
    """Save the pinned release to `path`, unless a good copy is already there."""
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == SHA256:
        return path
    content = fetch()
    verify(content)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(content)
    temporary.replace(path)
    return path


def read_table(name, path=ARCHIVE):
    """One CSV from the release, refusing one that unpacks to something huge."""
    if not path.exists():
        raise SystemExit(f"{path} not found. Run: python -m boxbox download-results")
    with zipfile.ZipFile(path) as archive:
        if archive.getinfo(name).file_size > MAX_UNPACKED_BYTES:
            raise ValueError(f"{name} is unreasonably large")
        with archive.open(name) as file:
            return pd.read_csv(file, low_memory=False)


def load(first_year, path=ARCHIVE):
    """One row per driver who started each race, from `first_year` on."""
    results = read_table(RACE_RESULTS, path)
    started = (results["year"] >= first_year) & ~results["positionText"].isin(NOT_A_START)
    results = results[started].drop_duplicates(["year", "round", "driverId"])
    return results.sort_values(["year", "round", "positionDisplayOrder"])


# F1DB names these two differently from the lap data.
LAP_DATA_NAMES = {
    "Mexican Grand Prix": "Mexico City Grand Prix",
    "Barcelona-Catalunya Grand Prix": "Barcelona Grand Prix",
}


def weekends(first_year, path=ARCHIVE):
    """One row per driver on each starting grid: qualifying gap, grid slot and finish.

    `season`, `race` and `drv` match the lap data. `quali_gap` is the driver's best
    qualifying lap as a share above the fastest (0.01 is 1% slower). A grid slot of
    NaN means a pit lane start. `finish` is NaN for a car that was not classified.
    """
    keys = ["year", "round", "driverId"]
    races = read_table("f1db-races.csv", path)[["year", "round", "grandPrixId"]]
    names = read_table("f1db-grands-prix.csv", path)[["id", "fullName"]]
    races = races.merge(names, left_on="grandPrixId", right_on="id")
    codes = read_table("f1db-drivers.csv", path)[["id", "abbreviation"]]

    grid = read_table("f1db-races-starting-grid-positions.csv", path)
    grid = grid[grid["year"] >= first_year]
    quali = read_table("f1db-races-qualifying-results.csv", path)
    times = [c for c in ("q1Millis", "q2Millis", "q3Millis", "timeMillis") if c in quali]
    quali = quali.assign(best=quali[times].min(axis=1))[[*keys, "best"]]
    finish = read_table(RACE_RESULTS, path)[[*keys, "positionNumber", "positionText"]]

    table = grid[[*keys, "constructorId", "positionNumber"]]
    table = table.rename(columns={"positionNumber": "grid"})
    table = table.merge(quali.drop_duplicates(keys), on=keys, how="left")
    table = table.merge(finish.drop_duplicates(keys), on=keys, how="left")
    table = table.merge(races[["year", "round", "fullName"]], on=["year", "round"])
    table = table.merge(codes, left_on="driverId", right_on="id")
    table = table[~table["positionText"].isin(NOT_A_START)]
    fastest = table.groupby(["year", "round"])["best"].transform("min")
    return pd.DataFrame(
        {
            "season": table["year"],
            "round": table["round"],
            "race": table["fullName"].replace(LAP_DATA_NAMES),
            "drv": table["abbreviation"],
            "team": table["constructorId"],
            "grid": table["grid"],
            "quali_gap": table["best"] / fastest - 1,
            "finish": table["positionNumber"],
        }
    ).sort_values(["season", "round", "grid"], ignore_index=True)
