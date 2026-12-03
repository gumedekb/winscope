"""Scraper: betexplorer.com `/fixtures/` pages — UPCOMING fixtures, no key.

This is the free fallback for the three leagues no free *fixture* feed reaches:
League One, the Scottish Premiership and the Betway Premiership (SA PSL). They
have no football-data.org code, API-Football's free plan cannot serve the current
season, and TheSportsDB's free key returns only ONE upcoming match per league.
BetExplorer publishes the whole remaining season on one plain page each.

Why this is allowed where the results archives are not: BetExplorer's robots.txt
disallows only query-string URLs (`/*?year=`, `/*?stage=`, `/*?page=`, ...) plus
`/ad/`, `/redirect/`, `/bookmaker/`. The plain `/fixtures/` path is not
disallowed, and PoliteFetcher refuses anything that is — so this cannot quietly
wander into the blocked archives.

TIMEZONE. The page renders kickoff times in BetExplorer's base zone (Europe/
Prague, CET/CEST) before any browser JavaScript localises them; the server-
rendered HTML we scrape is therefore always Prague-local regardless of where the
request originates. We convert Prague -> UTC with zoneinfo, which tracks DST, so
`09.12. 18:30` in winter becomes 17:30Z (cross-checked against TheSportsDB).

Rows with no date yet (`&nbsp;` in the datetime cell — most of a season's later
rounds) are skipped: a match with no kickoff cannot be placed on the board.
"""
import re
from datetime import date as _date, datetime, timedelta
from html import unescape
from zoneinfo import ZoneInfo

import pandas as pd

from ingest import schema
from ingest.seasons import season_label
from leagues import BY_NAME
from scrapers.base import Disallowed, PoliteFetcher

SOURCE = "betexplorer"
PRAGUE = ZoneInfo("Europe/Prague")
UTC = ZoneInfo("UTC")

# The leagues this fills. Keyed by our canonical league name (leagues.py) so the
# country is taken from the one registry; the value is the BetExplorer slug. Add
# a line to cover another league — every pool league BetExplorer carries works.
FIXTURE_URLS = {
    "League One":           "https://www.betexplorer.com/football/england/league-one/fixtures/",
    "Scottish Premiership": "https://www.betexplorer.com/football/scotland/premiership/fixtures/",
    "Betway Premiership":   "https://www.betexplorer.com/football/south-africa/betway-premiership/fixtures/",
}

_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.DOTALL)
# href comes before class on the fixtures page; capture both the link and inner.
_MATCH_LINK = re.compile(
    r'<a[^>]*href="([^"]*)"[^>]*class="in-match"[^>]*>(.*?)</a>', re.DOTALL)
_DATETIME = re.compile(r'table-main__datetime"[^>]*>(.*?)</td>', re.DOTALL)
_TIME = re.compile(r"(\d{1,2}):(\d{2})")
_DMY = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})?")


def _teams(link_html: str) -> tuple[str, str] | None:
    """`<span>Home</span> - <span>Away</span>` -> ("Home", "Away")."""
    text = unescape(re.sub(r"<[^>]+>", "", link_html))
    text = re.sub(r"\s+", " ", text).strip()
    parts = text.split(" - ")
    if len(parts) != 2:
        return None
    home, away = parts[0].strip(), parts[1].strip()
    return (home, away) if home and away else None


def _kickoff_utc(raw: str, now_prague: datetime) -> datetime | None:
    """A datetime cell -> a tz-aware UTC datetime, or None if undated.

    Handles `Today HH:MM`, `Tomorrow HH:MM`, `DD.MM. HH:MM` (year inferred) and
    `DD.MM.YYYY HH:MM`. A cell that is blank/`&nbsp;` carries no date yet.
    """
    text = unescape(re.sub(r"\s+", " ", raw or "")).strip()
    if not text or text == "\xa0":
        return None
    low = text.lower()
    tm = _TIME.search(text)
    hour, minute = (int(tm.group(1)), int(tm.group(2))) if tm else (0, 0)

    if low.startswith("today"):
        day = now_prague.date()
    elif low.startswith("tomorrow"):
        day = (now_prague + timedelta(days=1)).date()
    else:
        dmy = _DMY.match(text)
        if not dmy:
            return None
        d, mo = int(dmy.group(1)), int(dmy.group(2))
        year = int(dmy.group(3)) if dmy.group(3) else None
        if year is None:
            # No year = this season. Pick the year that keeps the date upcoming
            # rather than ~a year in the past (Dec dates rolling into January).
            year = now_prague.year
            try:
                naive = datetime(year, mo, d)
            except ValueError:
                return None
            if naive < now_prague.replace(tzinfo=None) - timedelta(days=30):
                year += 1
        try:
            day = _date(year, mo, d)
        except ValueError:
            return None

    local = datetime(day.year, day.month, day.day, hour, minute, tzinfo=PRAGUE)
    return local.astimezone(UTC)


def parse_fixtures(html: str, league: str, country: str,
                   now_prague: datetime | None = None) -> pd.DataFrame:
    """One `/fixtures/` page -> rows in the fixtures schema (status 'NS')."""
    now_prague = now_prague or datetime.now(PRAGUE)
    records = []
    for row in _ROW.findall(html):
        if "in-match" not in row:
            continue
        link = _MATCH_LINK.search(row)
        cell = _DATETIME.search(row)
        if not link or not cell:
            continue
        teams = _teams(link.group(2))
        kickoff = _kickoff_utc(cell.group(1), now_prague)
        if not teams or kickoff is None:
            continue
        match_id = link.group(1).rstrip("/").split("/")[-1]
        records.append({
            "kickoff_utc": kickoff,
            "status": "NS",
            "minute": None,
            "league": league,
            "country": country,
            "season": season_label(pd.Timestamp(kickoff)),
            "home_team": teams[0],
            "away_team": teams[1],
            "home_score": None,
            "away_score": None,
            "venue": None,
            "source": SOURCE,
            "source_match_id": match_id,
        })

    if not records:
        return pd.DataFrame(columns=schema.FIXTURE_COLUMNS)
    df = pd.DataFrame(records).drop_duplicates(
        subset=["kickoff_utc", "home_team", "away_team"])
    df["fetched_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    for col in schema.FIXTURE_COLUMNS:
        if col not in df.columns:
            df[col] = pd.NA
    return df[schema.FIXTURE_COLUMNS].reset_index(drop=True)


def collect(fetcher: PoliteFetcher | None = None, leagues=None,
            lookahead_days: int | None = None, force: bool = False,
            verbose: bool = True):
    """Upcoming fixtures for the configured leagues. -> (DataFrame, notes[]).

    `lookahead_days` keeps only fixtures within that many days of now, so this
    stays in step with the API feeds (topup passes the same window); None keeps
    the whole remaining season.
    """
    fetcher = fetcher or PoliteFetcher(verbose=verbose)
    names = leagues if leagues is not None else list(FIXTURE_URLS)
    cutoff = (pd.Timestamp.now(tz="UTC") + pd.Timedelta(days=lookahead_days)
              if lookahead_days is not None else None)
    frames, notes = [], []
    for name in names:
        url = FIXTURE_URLS.get(name)
        if not url:
            notes.append(f"{name}: no BetExplorer fixtures URL configured")
            continue
        country = BY_NAME[name].country if name in BY_NAME else None
        try:
            html = fetcher.get(url, force=force)
        except Disallowed as exc:
            notes.append(f"{name}: refused by robots.txt: {exc}")
            continue
        except Exception as exc:                 # network / HTTP — contained
            notes.append(f"{name}: fetch failed: {exc}")
            continue
        rows = parse_fixtures(html, name, country)
        if cutoff is not None and not rows.empty:
            rows = rows[pd.to_datetime(rows["kickoff_utc"], utc=True) <= cutoff]
        if not rows.empty:
            frames.append(rows)
        notes.append(f"{name}: {len(rows)} upcoming")
    combined = (pd.concat(frames, ignore_index=True) if frames
                else pd.DataFrame(columns=schema.FIXTURE_COLUMNS))
    return combined, notes
