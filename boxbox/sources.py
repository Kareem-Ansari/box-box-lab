"""Has anything new been published since the website was last built?

    python -m boxbox sources                  # print a fingerprint of the data sources
    python -m boxbox sources --published URL  # also compare with the live site's status.json

The publishing workflow asks this every hour, so that it rebuilds only when it has to.
"""

import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import requests

from boxbox import laps, results

STATUS = Path("site/data/status.json")
VARIABLE = "SOURCES_FINGERPRINT"


def lap_folders(year):
    """One line per race folder of a season, which changes when any file inside does."""
    with laps.clone_index(year) as folder:
        listing = laps.git("-C", folder, "-c", "core.quotepath=off", "ls-tree", "HEAD")
    return [
        line for line in listing.splitlines() if laps.RACE_NAME.fullmatch(line.partition("\t")[2])
    ]


def newest_release(session):
    """Where the "latest release" address of F1DB currently points."""
    with session.head(results.LATEST_URL, timeout=30, allow_redirects=False) as reply:
        if reply.status_code != 302:
            raise requests.HTTPError(f"status {reply.status_code} for {results.LATEST_URL}")
        return reply.headers["Location"]


def fingerprint():
    """A short code that changes when there are new laps or new results."""
    session = laps.make_session()
    parts = [newest_release(session)]
    for year in laps.SEASONS:
        if year < laps.LAST_COMPLETE_SEASON:
            continue
        if year > laps.LAST_COMPLETE_SEASON and not laps.season_exists(session, year):
            continue
        parts += [str(year), *lap_folders(year)]
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


def published_fingerprint(url):
    """The fingerprint the live site was built from, or None if it cannot be read."""
    try:
        reply = requests.get(url, timeout=30, allow_redirects=False)
        reply.raise_for_status()
        return reply.json().get("sources") if reply.status_code == 200 else None
    except requests.RequestException, ValueError, AttributeError:
        return None


def check(published=None):
    """Print the fingerprint, and tell GitHub Actions whether the site is out of date."""
    now = fingerprint()
    changed = published is None or published_fingerprint(published) != now
    print(f"Sources: {now}\nChanged: {str(changed).lower()}")
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as file:
            file.write(f"fingerprint={now}\nchanged={str(changed).lower()}\n")


def write_status(out=STATUS):
    """Record what this build was made from, for the next check to compare with."""
    content = {
        "sources": os.environ.get(VARIABLE, ""),
        "built": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(content), encoding="utf-8")
