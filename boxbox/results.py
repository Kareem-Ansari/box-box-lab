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


def load(first_year, path=ARCHIVE):
    """One row per driver who started each race, from `first_year` on."""
    if not path.exists():
        raise SystemExit(f"{path} not found. Run: python -m boxbox download-results")
    with zipfile.ZipFile(path) as archive:
        if archive.getinfo(RACE_RESULTS).file_size > MAX_UNPACKED_BYTES:
            raise ValueError(f"{RACE_RESULTS} is unreasonably large")
        with archive.open(RACE_RESULTS) as file:
            results = pd.read_csv(file, low_memory=False)
    started = (results["year"] >= first_year) & ~results["positionText"].isin(NOT_A_START)
    results = results[started].drop_duplicates(["year", "round", "driverId"])
    return results.sort_values(["year", "round", "positionDisplayOrder"])
