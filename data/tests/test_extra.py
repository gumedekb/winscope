"""Offline tests for ingest/extra.py (football-data.co.uk "extra leagues" files)."""
import os
import tempfile
import unittest

from ingest import extra, schema

HEADER = ("﻿Country,League,Season,Date,Time,Home,Away,HG,AG,Res,"
          "PSCH,PSCD,PSCA,MaxCH,MaxCD,MaxCA,AvgCH,AvgCD,AvgCA,B365CH,B365CD,B365CA,,,\n")


def _write(tmp: str, code: str, rows: list[str]) -> str:
    path = os.path.join(tmp, f"{code}.csv")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(HEADER + "".join(r + "\n" for r in rows))
    return path


class SeasonLabelTests(unittest.TestCase):
    def test_split_season(self):
        self.assertEqual(extra.season_label("2025/2026"), "2025/26")

    def test_calendar_season_maps_forward(self):
        self.assertEqual(extra.season_label("2026"), "2026/27")
        self.assertEqual(extra.season_label(2019), "2019/20")

    def test_garbage(self):
        self.assertIsNone(extra.season_label("n/a"))


class ParseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def test_swiss_file_keeps_top_flight_only_and_recent_seasons(self):
        path = _write(self.tmp, "SWZ", [
            "Switzerland,Super League,2025/2026,20/07/2025,16:30,Basel,Sion,2,0,H,"
            "1.5,4.2,6.0,1.6,4.4,6.5,1.52,4.1,5.8,1.55,4.0,5.75,,,",
            # play-off row from the second tier in the same file -> dropped
            "Switzerland,Challenge League,2025/2026,01/06/2026,18:00,Aarau,Thun,1,1,D,"
            "2.5,3.2,2.8,2.6,3.3,2.9,2.45,3.15,2.75,,,,,,",
            # before TARGET_SEASONS -> dropped
            "Switzerland,Super League,2013/2014,20/07/2013,16:30,Basel,Sion,1,0,H,"
            "1.5,4.2,6.0,1.6,4.4,6.5,1.52,4.1,5.8,,,,,,",
        ])
        self.assertTrue(extra.looks_like_extra(path))
        df = extra.parse(path)
        self.assertEqual(list(df.columns), schema.COLUMNS)
        self.assertEqual(len(df), 1)
        row = df.iloc[0]
        self.assertEqual(row["league"], "Swiss Super League")
        self.assertEqual(row["season"], "2025/26")
        self.assertEqual(row["outcome"], 1)
        self.assertAlmostEqual(float(row["odds_home"]), 1.55)   # Bet365 closing wins

    def test_calendar_season_and_avg_odds_fallback(self):
        path = _write(self.tmp, "NOR", [
            "Norway,Eliteserien,2026,30/10/2026,19:00,Bodo/Glimt,Viking,3,2,H,"
            "1.9,3.9,3.6,2.0,4.0,3.8,1.88,3.8,3.55,,,,,,",
        ])
        df = extra.parse(path)
        self.assertEqual(df.iloc[0]["season"], "2026/27")
        self.assertEqual(df.iloc[0]["league"], "Eliteserien")
        self.assertAlmostEqual(float(df.iloc[0]["odds_home"]), 1.88)  # no Bet365 -> Avg

    def test_trailing_space_league_name(self):
        path = _write(self.tmp, "DNK", [
            "Denmark,Superliga ,2025/2026,19/07/2025,17:00,FC Copenhagen,Midtjylland,0,0,D,"
            "2.2,3.4,3.2,2.3,3.5,3.3,2.15,3.35,3.1,,,,,,",
        ])
        df = extra.parse(path)
        self.assertEqual(len(df), 1)
        self.assertEqual(df.iloc[0]["outcome"], 2)

    def test_unregistered_code_is_not_extra(self):
        path = _write(self.tmp, "ZZZ", [])
        self.assertFalse(extra.looks_like_extra(path))


if __name__ == "__main__":
    unittest.main()
