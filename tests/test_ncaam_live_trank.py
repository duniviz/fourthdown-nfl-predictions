import gzip
import io
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from zipfile import ZipFile
from datetime import datetime,timezone
from college_basketball import project as p

UTC=timezone.utc
NOW=datetime(2026,12,7,2,tzinfo=UTC)
GAME=p.Game("g",2027,datetime(2026,12,8,0,tzinfo=UTC),"Iowa","Indiana",False,None)

class LiveTRank(unittest.TestCase):
    @staticmethod
    def csv(*rows):
        return ("date,team,adjoe,adjde,adjt,barthag\n" + "\n".join(rows) + "\n").encode()

    def test_prefers_official_bundle_and_filters_stale_rows(self):
        out = io.BytesIO()
        with ZipFile(out, "w") as z:
            z.writestr("2027_team_results_daily.csv", self.csv(
                "20261205,Iowa,110,91,68,.9", "20261206,Indiana,102,97,70,.72"))
        with patch.object(p, "trank_download", return_value=out.getvalue()) as download:
            ratings, dates = p.trank_inputs(2027, NOW)
        self.assertEqual(["20261205"], dates)
        self.assertEqual({("20261205", "iowa"): (110,91,68,.9)}, ratings)
        download.assert_called_once()

    def test_official_http_failure_uses_only_the_requested_mirror_date(self):
        def download(url, limit, timeout):
            if "barttorvik.com" in url:
                raise HTTPError(url, 403, "Forbidden", {}, None)
            if "2026-12-05" in url:
                return gzip.compress(self.csv(
                    "20261205,Iowa,110,91,68,.9", "20261205,Indiana,102,97,70,.72",
                    "20261206,Iowa State,112,93,68,.8"))
            return gzip.compress(b"invalid csv")
        with patch.object(p, "trank_download", side_effect=download) as calls:
            ratings, dates = p.trank_inputs(2027, NOW)
        self.assertEqual(3, calls.call_count)
        self.assertEqual(["20261205"], dates)
        self.assertEqual({("20261205", "iowa"), ("20261205", "indiana")}, set(ratings))
        self.assertEqual(p.REGULAR_TRANK,
                         p.regular_forecast(GAME,(4,140),((8,144),.25),ratings,dates,NOW)[1]["source"])

    def test_corrupt_or_ambiguous_mirror_fails_closed(self):
        ambiguous = gzip.compress(self.csv("20261205,Iowa,110,91,68,.9",
                                            "20261205,Iowa,111,91,68,.9"))
        with patch.object(p, "trank_download", side_effect=[b"wrong zip", ambiguous, b"broken gzip"]):
            self.assertEqual(({}, []), p.trank_inputs(2027, NOW))

    def test_blends_only_when_both_teams_have_a_prior_snapshot(self):
        ratings={("20261205","iowa"):(110,91,68,.9),
                 ("20261205","indiana"):(102,97,70,.72)}
        v,meta=p.regular_forecast(GAME,(4,140),((8,144),.25),ratings,["20261205"],NOW)
        self.assertEqual(p.REGULAR_TRANK,meta["source"])
        self.assertEqual("20261205",meta["ratings_date"])
        self.assertNotEqual((4,140),v)
        del ratings[("20261205","iowa")]
        self.assertEqual(((4,140),{"source":p.REGULAR_BASELINE}),
                         p.regular_forecast(GAME,(4,140),((8,144),.25),ratings,["20261205"],NOW))

    def test_does_not_use_same_day_future_or_stale_dates(self):
        bad=["20261203","20261206","20261207"]
        r={(d,t):(110,91,68,.9) for d in bad for t in ("iowa","indiana")}
        self.assertEqual(p.REGULAR_BASELINE,p.regular_forecast(GAME,(4,140),((8,144),.25),r,bad,NOW)[1]["source"])

    def test_started_game_never_receives_this_blend(self):
        self.assertEqual(p.REGULAR_BASELINE,p.regular_forecast(GAME,(4,140),((8,144),.25),{},[],GAME.date)[1]["source"])

if __name__=="__main__":unittest.main()
