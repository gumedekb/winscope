#!/usr/bin/env python3
"""One-off: download past seasons (results + odds) for the leagues WinScope is adding.

Run once from the data/ folder:

    python fetch_history.py              # everything below
    python fetch_history.py --main-only  # skip the extra leagues
    python fetch_history.py --force      # re-download files that already exist

Two kinds of file, two destinations:

  MAIN leagues -> data/unsorted/{DIV}_{SEASON}.csv
      Same football-data.co.uk format the pipeline already reads (Div, Date,
      HomeTeam, ... plus match stats and bookmaker odds). Same naming as
      fetch_fduk.py, so once these divisions are added to leagues.REGISTRY the
      weekly job keeps the current season fresh on its own.
      SAFE TO HAVE THERE NOW: ingest/fduk.py drops Div codes it doesn't know, so
      these files are ignored until the registry lists them.

  EXTRA leagues -> data/unsorted_extra/{CODE}.csv
      football-data.co.uk's "extra leagues": one file per country, every season
      since 2012/13, results + closing odds, different column layout (Country,
      League, Season, Home, Away, HG, AG, Res, PSCH/MaxCH/AvgCH ...). Kept OUT of
      unsorted/ until an adapter exists, so the weekly retrain can't trip on them.

Odds: nothing extra to download. Every file above already carries bookmaker odds;
the summary at the end shows how many rows have them per file.
"""
import argparse
import csv
import io
import os
import sys
import time

import requests

from fetch_fduk import UA, UNSORTED, fetch
from leagues import SEASON_CODES

HERE = os.path.dirname(os.path.abspath(__file__))
EXTRA_DIR = os.path.join(HERE, "unsorted_extra")
EXTRA_URL = "https://www.football-data.co.uk/new/{code}.csv"
DELAY = 1.0   # seconds between requests: be polite, this is a free site

MAIN = {
    "B1":  "Belgium · Jupiler Pro League",
    "D2":  "Germany · 2. Bundesliga",
    "I2":  "Italy · Serie B",
    "SP2": "Spain · Segunda",
    "F2":  "France · Ligue 2",
    "E3":  "England · League Two",
}
EXTRA = {
    "SWZ": "Switzerland · Super League",
    "DNK": "Denmark · Superliga",
    "NOR": "Norway · Eliteserien",
    "IRL": "Ireland · Premier Division",
    "USA": "USA · MLS",
}
# Columns that mean "this row has bookmaker odds" (first match wins).
ODDS_COLS = ["AvgH", "B365H", "PSH", "MaxH", "AvgCH", "PSCH", "MaxCH", "BbAvH", "BWH", "IWH"]


def odds_summary(content: bytes) -> tuple[int, int, str]:
    """-> (rows, rows_with_odds, column used)"""
    text = content.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    cols = [c for c in ODDS_COLS if c in (reader.fieldnames or [])]
    rows = with_odds = 0
    for r in reader:
        if not any((v or "").strip() for v in r.values()):
            continue
        rows += 1
        if any((r.get(c) or "").strip() for c in cols):
            with_odds += 1
    return rows, with_odds, (cols[0] if cols else "none")


def fetch_extra(code: str) -> bytes | None:
    try:
        r = requests.get(EXTRA_URL.format(code=code), timeout=60, headers={"User-Agent": UA})
    except requests.RequestException as exc:
        print(f"  ! {code}: {exc}")
        return None
    if r.status_code != 200 or b"Home" not in r.content[:2048]:
        print(f"  ! {code}: HTTP {r.status_code} / not a match CSV")
        return None
    return r.content


def save(path: str, content: bytes, label: str, report: list) -> None:
    with open(path, "wb") as f:
        f.write(content)
    rows, with_odds, col = odds_summary(content)
    pct = (100 * with_odds / rows) if rows else 0
    report.append((label, os.path.basename(path), rows, pct, col))
    print(f"  + {label:<34} {os.path.basename(path):<14} {rows:>5} rows · odds {pct:5.1f}% ({col})")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--main-only", action="store_true", help="skip the extra leagues")
    ap.add_argument("--force", action="store_true", help="re-download existing files")
    args = ap.parse_args(argv)

    os.makedirs(UNSORTED, exist_ok=True)
    report, missing, skipped = [], [], 0

    print(f"MAIN leagues -> {UNSORTED}")
    for div, label in MAIN.items():
        for season in SEASON_CODES:
            path = os.path.join(UNSORTED, f"{div}_{season}.csv")
            if os.path.exists(path) and not args.force:
                skipped += 1
                continue
            content = fetch(season, div)
            time.sleep(DELAY)
            if content is None:
                missing.append(f"{div} {season}")
                continue
            save(path, content, f"{label} {season[:2]}/{season[2:]}", report)

    if not args.main_only:
        os.makedirs(EXTRA_DIR, exist_ok=True)
        print(f"\nEXTRA leagues -> {EXTRA_DIR}")
        for code, label in EXTRA.items():
            path = os.path.join(EXTRA_DIR, f"{code}.csv")
            if os.path.exists(path) and not args.force:
                skipped += 1
                continue
            content = fetch_extra(code)
            time.sleep(DELAY)
            if content is None:
                missing.append(code)
                continue
            save(path, content, label, report)

    total = sum(r[2] for r in report)
    print(f"\nDone: {len(report)} files · {total:,} matches · {skipped} already present"
          + (f" · unavailable: {', '.join(missing)}" if missing else ""))
    low = [r for r in report if r[3] < 90]
    if low:
        print("Files with <90% odds coverage:")
        for label, name, rows, pct, col in low:
            print(f"  - {name}: {pct:.1f}% of {rows} rows")
    print("\nNext: add these divisions to leagues.REGISTRY (+ web/lib/config.ts),"
          " then run `python pipeline.py` and check the coverage report.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
