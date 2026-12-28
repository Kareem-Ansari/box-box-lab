"""Download every weekend's lap data, 2018 to 2026, and save it as Parquet.

    python -m boxbox download-laps       # races
    python -m boxbox download-practice   # practice sessions

Source: the public TracingInsights/<year> repositories on GitHub. The files are
third-party input, so names and columns are checked before anything is used.
Safe to run again: weekends already saved are skipped.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

# Seasons after this one are still being raced: their repositories may not exist yet,
# sessions may not have been held, and saved weekends are downloaded again.
LAST_COMPLETE_SEASON = 2026
SEASONS = range(2018, date.today().year + 1)
DATA = Path("data")
PRACTICE = ["Practice 1", "Practice 2", "Practice 3"]  # sprint weekends have only some

RACE_NAME = re.compile(r"[\w '\-]{1,60} Grand Prix")
DRIVER_CODE = re.compile(r"[A-Z0-9]{2,4}")
MAX_BYTES = 5_000_000  # a lap file is far smaller than this
RETRIES = 8  # waits about 3 minutes in all before giving up on one file
LONGEST_WAIT = 60  # seconds
CLONE_ATTEMPTS = 3

TEXT = ["compound", "status", "drv", "dNum", "team", "lSD", "delR", "ms1", "ms2", "ms3"]
YESNO = ["pb", "fresh", "del", "ff1G", "iacc", "wR"]
# fmt: off
NUMBER = ["time", "lap", "stint", "s1", "s2", "s3", "life", "pos", "sesT", "pout", "pin",
          "s1T", "s2T", "s3T", "vi1", "vi2", "vfl", "vst", "lST", "wT", "wAT", "wH", "wP",
          "wTT", "wWD", "wWS"]
# fmt: on
COLUMNS = TEXT + YESNO + NUMBER
OPTIONAL = ["ms1", "ms2", "ms3"]  # mini-sector flags; some 2024 practice files have none


def make_session():
    """A web session that retries when the server is busy or the connection drops."""
    retry = Retry(
        total=RETRIES,
        backoff_factor=1,
        backoff_max=LONGEST_WAIT,
        backoff_jitter=1,  # so that parallel downloads do not all return at once
        status_forcelist=[429, 500, 502, 503, 504],
    )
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


def clone(url, folder):
    """Clone a repository's file list, trying again if GitHub has a passing problem."""
    for attempt in range(1, CLONE_ATTEMPTS + 1):
        try:
            git("clone", "-q", "--depth", "1", "--filter=blob:none", "--no-checkout", url, folder)
            return
        except subprocess.CalledProcessError, subprocess.TimeoutExpired:
            if attempt == CLONE_ATTEMPTS:
                raise
            # A failed clone removes what it made, so the folder can be used again.
            time.sleep(10 * attempt)


@contextmanager
def clone_index(year):
    """A throwaway clone of a season's file list, without the files themselves."""
    with tempfile.TemporaryDirectory() as tmp:
        clone(f"https://github.com/TracingInsights/{year}.git", tmp)
        yield tmp


def season_index(year):
    """Return (commit id, race names) for one season. Testing folders are left out."""
    with clone_index(year) as folder:
        commit = git("-C", folder, "rev-parse", "HEAD")
        names = git("-C", folder, "-c", "core.quotepath=off", "ls-tree", "--name-only", "HEAD")
    return commit, [name for name in names.splitlines() if RACE_NAME.fullmatch(name)]


def season_exists(session, year):
    """Whether TracingInsights has started a repository for this season."""
    url = f"https://github.com/TracingInsights/{year}"
    with session.head(url, timeout=30, allow_redirects=False) as reply:
        if reply.status_code not in (200, 404):
            raise requests.HTTPError(f"status {reply.status_code} for {url}")
        return reply.status_code == 200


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
    absent = sorted(set(COLUMNS) - set(OPTIONAL) - set(table.columns))
    if absent:
        raise ValueError(f"columns missing: {absent}")
    table = table.reindex(columns=COLUMNS)
    table = table.mask(table == "None")
    types = {**dict.fromkeys(TEXT, "string"), **dict.fromkeys(YESNO, "boolean")}
    numbers = {col: pd.to_numeric(table[col]).astype("float64") for col in NUMBER}
    return table.astype(types).assign(**numbers)


def load_session(session, year, commit, race, name):
    """Download one session. Returns (table, drivers that have no lap file).

    The table is None if the session was not held or has no laps.
    """
    listing = get_json(session, year, commit, f"{race}/{name}/drivers.json")
    if listing is None:
        return None, []
    drivers = driver_codes(listing)
    with ThreadPoolExecutor(8) as pool:
        files = list(
            pool.map(
                lambda code: get_json(session, year, commit, f"{race}/{name}/{code}/laptimes.json"),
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
    table.insert(2, "session", name)
    return table, missing


def save(table, path):
    """Write through a temporary file, so a stopped run never leaves half a file."""
    temporary = path.with_suffix(".tmp")
    table.to_parquet(temporary, index=False)
    temporary.replace(path)


def download_sessions(names, folder, combined, sources_file):
    """Download the named sessions of every weekend not yet saved, then combine them."""
    folder.mkdir(parents=True, exist_ok=True)
    session = make_session()
    sources, problems = {}, []
    for year in SEASONS:
        live = year > LAST_COMPLETE_SEASON
        if live and not season_exists(session, year):
            print(f"\n{year}: no lap data yet")
            continue
        commit, races = season_index(year)
        sources[year] = commit
        print(f"\n{year}: {len(races)} weekends")
        for race in races:
            path = folder / f"{year} {race}.parquet"
            if path.exists() and not live:
                print(f"  {race}: already saved")
                continue
            try:
                loaded = [load_session(session, year, commit, race, name) for name in names]
                tables = [table for table, _ in loaded if table is not None]
                if not tables and live and not any(codes for _, codes in loaded):
                    print(f"  {race}: not held yet")
                    continue
                if not tables:
                    problems.append(f"{year} {race}: no data")
                    print(f"  {race}: NO DATA")
                    continue
                table = pd.concat(tables, ignore_index=True)
                save(table, path)
                missing = sorted({code for _, codes in loaded for code in codes})
                if missing:
                    path.with_suffix(".missing").write_text(", ".join(missing), encoding="utf-8")
                print(f"  {race}: {len(table)} laps")
            except (requests.RequestException, ValueError, KeyError, TypeError) as error:
                problems.append(f"{year} {race}: {type(error).__name__}: {error}")
                print(f"  {race}: FAILED")

    saved = sorted(folder.glob("*.parquet"))
    if not saved:
        sys.exit("Nothing was saved.")
    laps = pd.concat([pd.read_parquet(path) for path in saved], ignore_index=True)
    save(laps, combined)
    sources_file.write_text(json.dumps(sources, indent=2), encoding="utf-8")

    print("\n===== SUMMARY =====")
    print(laps.groupby("season").agg(weekends=("race", "nunique"), laps=("lap", "size")))
    print(f"Total: {len(laps)} laps, {len(laps.columns)} columns, saved to {combined}")
    for note in sorted(folder.glob("*.missing")):
        print(f"No laps for some drivers in {note.stem}: {note.read_text(encoding='utf-8')}")
    print(f"Problems: {len(problems)}")
    for problem in problems:
        print("  " + problem)


def download():
    """Download the race laps."""
    download_sessions(["Race"], DATA / "races", DATA / "laps.parquet", DATA / "sources.json")


def download_practice():
    """Download the practice laps."""
    download_sessions(
        PRACTICE, DATA / "practice", DATA / "practice.parquet", DATA / "practice_sources.json"
    )
