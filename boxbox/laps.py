"""Download every race's lap data, 2018 to 2026, and save it as Parquet.

    python -m boxbox download-laps

Source: the public TracingInsights/<year> repositories on GitHub. The files are
third-party input, so names and columns are checked before anything is used.
Safe to run again: races already saved are skipped.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

SEASONS = range(2018, 2027)
OUT = Path("data/races")  # one file per race
ALL = Path("data/laps.parquet")  # every race in one file
SOURCES = Path("data/sources.json")  # which version of each repository was read

RACE_NAME = re.compile(r"[\w '\-]{1,60} Grand Prix")
DRIVER_CODE = re.compile(r"[A-Z0-9]{2,4}")
MAX_BYTES = 5_000_000  # a lap file is far smaller than this

TEXT = ["compound", "status", "drv", "dNum", "team", "lSD", "delR", "ms1", "ms2", "ms3"]
YESNO = ["pb", "fresh", "del", "ff1G", "iacc", "wR"]
# fmt: off
NUMBER = ["time", "lap", "stint", "s1", "s2", "s3", "life", "pos", "sesT", "pout", "pin",
          "s1T", "s2T", "s3T", "vi1", "vi2", "vfl", "vst", "lST", "wT", "wAT", "wH", "wP",
          "wTT", "wWD", "wWS"]
# fmt: on
COLUMNS = TEXT + YESNO + NUMBER


def make_session():
    """A web session that retries when the server is busy or the connection drops."""
    retry = Retry(total=5, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504])
    session = requests.Session()
    session.mount("https://", HTTPAdapter(pool_maxsize=8, max_retries=retry))
    return session


def git(*args):
    """Run git without ever prompting for a password, and return what it printed."""
    result = subprocess.run(
        ["git", *args],
        check=True,
        capture_output=True,
        encoding="utf-8",
        timeout=300,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )
    return result.stdout.strip()


def season_index(year):
    """Return (commit id, race names) for one season. Testing folders are left out."""
    with tempfile.TemporaryDirectory() as tmp:
        git(
            "clone",
            "-q",
            "--depth",
            "1",
            "--filter=blob:none",
            "--no-checkout",
            f"https://github.com/TracingInsights/{year}.git",
            tmp,
        )
        commit = git("-C", tmp, "rev-parse", "HEAD")
        names = git("-C", tmp, "-c", "core.quotepath=off", "ls-tree", "--name-only", "HEAD")
    return commit, [name for name in names.splitlines() if RACE_NAME.fullmatch(name)]


def get_json(session, year, commit, path):
    """Return the file's contents, or None if the file does not exist."""
    url = f"https://raw.githubusercontent.com/TracingInsights/{year}/{commit}/{quote(path)}"
    with session.get(url, timeout=30, stream=True, allow_redirects=False) as reply:
        if reply.status_code == 404:
            return None
        if reply.status_code != 200:
            raise requests.HTTPError(f"status {reply.status_code} for {url}")
        body = bytearray()
        for chunk in reply.iter_content(65536):
            body += chunk
            if len(body) > MAX_BYTES:
                raise ValueError(f"file too large: {url}")
    return json.loads(body)


def driver_codes(listing):
    """Read the driver codes, refusing anything that could change the download path."""
    codes = [entry["driver"] for entry in listing["drivers"]]
    bad = [code for code in codes if not DRIVER_CODE.fullmatch(str(code))]
    if bad:
        raise ValueError(f"unexpected driver codes: {bad}")
    return codes


def tidy(table):
    """Keep the known columns, blank out "None", and fix each column's type."""
    absent = sorted(set(COLUMNS) - set(table.columns))
    if absent:
        raise ValueError(f"columns missing: {absent}")
    table = table[COLUMNS]
    table = table.mask(table == "None")
    types = {**dict.fromkeys(TEXT, "string"), **dict.fromkeys(YESNO, "boolean")}
    numbers = {col: pd.to_numeric(table[col]).astype("float64") for col in NUMBER}
    return table.astype(types).assign(**numbers)


def load_race(session, year, commit, race):
    """Download one race. Returns (table, drivers that have no lap file)."""
    listing = get_json(session, year, commit, f"{race}/Race/drivers.json")
    if listing is None:
        return None, []
    drivers = driver_codes(listing)
    with ThreadPoolExecutor(8) as pool:
        files = list(
            pool.map(
                lambda code: get_json(session, year, commit, f"{race}/Race/{code}/laptimes.json"),
                drivers,
            )
        )
    tables = [pd.DataFrame(content) for content in files if content]
    missing = [code for code, content in zip(drivers, files, strict=True) if not content]
    if not tables:
        return None, missing
    table = tidy(pd.concat(tables, ignore_index=True))
    table.insert(0, "season", year)
    table.insert(1, "race", race)
    return table, missing


def save(table, path):
    """Write through a temporary file, so a stopped run never leaves half a file."""
    temporary = path.with_suffix(".tmp")
    table.to_parquet(temporary, index=False)
    temporary.replace(path)


def download():
    """Download every race not yet saved, then combine them into one file."""
    OUT.mkdir(parents=True, exist_ok=True)
    session = make_session()
    sources, problems = {}, []
    for year in SEASONS:
        commit, races = season_index(year)
        sources[year] = commit
        print(f"\n{year}: {len(races)} races")
        for race in races:
            path = OUT / f"{year} {race}.parquet"
            if path.exists():
                print(f"  {race}: already saved")
                continue
            try:
                table, missing = load_race(session, year, commit, race)
                if table is None:
                    problems.append(f"{year} {race}: no race data")
                    print(f"  {race}: NO DATA")
                    continue
                save(table, path)
                if missing:
                    path.with_suffix(".missing").write_text(", ".join(missing), encoding="utf-8")
                print(f"  {race}: {len(table)} laps")
            except (requests.RequestException, ValueError, KeyError, TypeError) as error:
                problems.append(f"{year} {race}: {type(error).__name__}: {error}")
                print(f"  {race}: FAILED")

    saved = sorted(OUT.glob("*.parquet"))
    if not saved:
        sys.exit("Nothing was saved.")
    laps = pd.concat([pd.read_parquet(path) for path in saved], ignore_index=True)
    save(laps, ALL)
    SOURCES.write_text(json.dumps(sources, indent=2), encoding="utf-8")

    print("\n===== SUMMARY =====")
    print(laps.groupby("season").agg(races=("race", "nunique"), laps=("lap", "size")))
    print(f"Total: {len(laps)} laps, {len(laps.columns)} columns, saved to {ALL}")
    for note in sorted(OUT.glob("*.missing")):
        print(f"No laps for some drivers in {note.stem}: {note.read_text(encoding='utf-8')}")
    print(f"Problems: {len(problems)}")
    for problem in problems:
        print("  " + problem)
