"""Parser: football-data.co.uk "extra leagues" files (data/unsorted_extra/{CODE}.csv).

These are NOT the per-season E0/D1-style files. One file per country, every
season since 2012/13, and a slimmer layout:

    Country,League,Season,Date,Time,Home,Away,HG,AG,Res,PSCH,PSCD,PSCA,
    MaxCH,...,AvgCH,AvgCD,AvgCA,BFECH,...,B365CH,B365CD,B365CA

Things this handles, all seen in the real files:
  * UTF-8 BOM on the first header; trailing empty columns.
  * League names with trailing spaces ("Superliga ").
  * Play-off rows from ANOTHER division in the same file (the Swiss file carries
    Challenge League promotion/relegation games) -> kept only if the League
    column matches the top flight we registered.
  * Calendar-year seasons (Norway, Ireland, MLS: "2026") next to Aug-May ones
    ("2026/2027"). The trainer sorts season labels as strings to split
    warm-up / train / valid / test, so every label must be "YYYY/YY". A
    calendar season Y is labelled "Y/Y+1": the 2026 MLS season sits with
    2026/27, which keeps time order intact for the split.
  * Only seasons from leagues.TARGET_SEASONS[0] on are kept, so the trainer's
    warm-up seasons (the first two labels) stay what they were before these
    leagues existed.

No match stats here — those columns stay blank and the model's "missing" branch
handles them. Closing odds: Bet365 when present, else the market average.
"""
import os

import pandas as pd

from ingest import schema
from leagues import BY_EXTRA, TARGET_SEASONS

SOURCE = "football-data.co.uk"
REQUIRED = {"Country", "League", "Season", "Date", "Home", "Away", "HG", "AG", "Res"}

# League-column text of the top flight in each file (compared stripped, lowercase).
TOP_FLIGHT = {
    "SWZ": "super league",
    "DNK": "superliga",
    "NOR": "eliteserien",
    "IRL": "premier division",
    "USA": "mls",
}
FIRST_START_YEAR = int(TARGET_SEASONS[0][:4])


def code_of(path: str) -> str:
    return os.path.splitext(os.path.basename(path))[0].upper()


def _read(path: str) -> pd.DataFrame:
    for encoding in ("utf-8-sig", "latin-1"):
        try:
            df = pd.read_csv(path, encoding=encoding, on_bad_lines="skip", low_memory=False)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise UnicodeDecodeError("extra", b"", 0, 1, f"cannot decode {path}")
    df.columns = [str(c).replace("﻿", "").strip() for c in df.columns]
    return df.loc[:, [c for c in df.columns if c and not c.startswith("Unnamed")]]


def looks_like_extra(path: str) -> bool:
    if code_of(path) not in BY_EXTRA:
        return False
    try:
        return REQUIRED.issubset(set(_read(path).head(0).columns))
    except Exception:
        return False


def season_label(raw) -> str | None:
    """'2012/2013' -> '2012/13';  '2026' (calendar season) -> '2026/27'."""
    text = str(raw).strip()
    try:
        start = int(text[:4])
    except ValueError:
        return None
    return f"{start}/{(start + 1) % 100:02d}"


def _odds(raw: pd.DataFrame, side: str) -> pd.Series:
    out = pd.Series(pd.NA, index=raw.index, dtype="Float64")
    for col in (f"B365C{side}", f"AvgC{side}", f"PSC{side}", f"MaxC{side}"):
        if col in raw.columns:
            out = out.fillna(pd.to_numeric(raw[col], errors="coerce").astype("Float64"))
    return out


def parse(path: str) -> pd.DataFrame:
    """One extra-league file -> canonical rows (top flight, TARGET_SEASONS only)."""
    code = code_of(path)
    league = BY_EXTRA.get(code)
    raw = _read(path)
    if league is None or not REQUIRED.issubset(set(raw.columns)):
        return schema.empty()

    top = TOP_FLIGHT.get(code)
    if top:
        raw = raw[raw["League"].astype(str).str.strip().str.lower() == top]

    out = pd.DataFrame(index=raw.index)
    out["date"] = pd.to_datetime(raw["Date"], dayfirst=True, errors="coerce", format="mixed")
    out["season"] = raw["Season"].map(season_label)
    out["league"] = league.name
    out["country"] = league.country
    out["home_team"] = raw["Home"].astype(str).str.strip()
    out["away_team"] = raw["Away"].astype(str).str.strip()
    out["home_score"] = pd.to_numeric(raw["HG"], errors="coerce")
    out["away_score"] = pd.to_numeric(raw["AG"], errors="coerce")
    out["outcome"] = raw["Res"].astype(str).str.strip().map(schema.OUTCOME)
    out["outcome"] = out["outcome"].astype(object)   # pandas>=2.3 refuses NA into float64
    missing = out["outcome"].isna()
    if missing.any():
        out.loc[missing, "outcome"] = [
            schema.result_to_outcome(h, a)
            for h, a in zip(out.loc[missing, "home_score"], out.loc[missing, "away_score"])
        ]
    out["odds_home"] = _odds(raw, "H")
    out["odds_draw"] = _odds(raw, "D")
    out["odds_away"] = _odds(raw, "A")
    out["source"] = SOURCE
    out["source_file"] = f"extra/{os.path.basename(path)}"

    out = out.dropna(subset=["date", "season", "home_team", "away_team", "outcome"])
    out = out[(out["home_team"] != "") & (out["home_team"].str.lower() != "nan")]
    out = out[out["season"].str[:4].astype(int) >= FIRST_START_YEAR]
    return schema.conform(out.reset_index(drop=True))
