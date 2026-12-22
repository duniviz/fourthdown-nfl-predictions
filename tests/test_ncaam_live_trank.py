import gzip
import io
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from zipfile import ZipFile
from datetime import datetime,timezone
from dataclasses import replace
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

    def test_mismatch_thresholds_remove_home_edge_and_work_in_both_directions(self):
        for neutral,edge in ((True,0),(False,p.TRANK_HOME_EDGE)):
            for sign in (-1,1):
                self.assertAlmostEqual(.35,p.trank_margin_weight(sign*15+edge,neutral))
                self.assertAlmostEqual(.675,p.trank_margin_weight(sign*17.5+edge,neutral))
                self.assertAlmostEqual(1.,p.trank_margin_weight(sign*20+edge,neutral))
                self.assertAlmostEqual(1.,p.trank_margin_weight(sign*40+edge,neutral))

    def test_large_gap_adjusts_only_margin_and_leaves_totals_intact(self):
        from tools.ncaam_external_ratings import rating_projection
        for reverse in (False,True):
            h,a=(125,88,72,.99),(92,112,68,.1)
            if reverse:h,a=a,h
            ratings={("20261205","iowa"):h,("20261205","indiana"):a}
            args=(GAME,(7,140),((9,144),.25),ratings,["20261205"],NOW)
            old,old_meta=p.regular_forecast(*args,mismatch_margin=False)
            new,meta=p.regular_forecast(*args,mismatch_margin=True)
            self.assertAlmostEqual(rating_projection(h,a,GAME.neutral)[0],new[0])
            self.assertEqual(old[1],new[1])
            self.assertEqual(p.pick(p.scores(old),{"total":145})["total"],
                             p.pick(p.scores(new),{"total":145})["total"])
            self.assertEqual(p.REGULAR_TRANK,old_meta["source"])
            self.assertEqual(p.REGULAR_TRANK_MISMATCH,meta["source"])
            self.assertEqual(1.,meta["trank_margin_weight"])
            self.assertEqual(.35,meta["trank_weight"])

    def test_small_gap_and_missing_rating_are_unchanged(self):
        ratings={("20261205","iowa"):(110,91,68,.9),
                 ("20261205","indiana"):(102,97,70,.72)}
        for r in (ratings,{("20261205","iowa"):ratings[("20261205","iowa")]}):
            args=(replace(GAME,neutral=True),(4,140),((8,144),.25),r,["20261205"],NOW)
            self.assertEqual(p.regular_forecast(*args,mismatch_margin=False),
                             p.regular_forecast(*args,mismatch_margin=True))

    def test_does_not_use_same_day_future_or_stale_dates(self):
        bad=["20261203","20261206","20261207"]
        r={(d,t):(110,91,68,.9) for d in bad for t in ("iowa","indiana")}
        self.assertEqual(p.REGULAR_BASELINE,p.regular_forecast(GAME,(4,140),((8,144),.25),r,bad,NOW)[1]["source"])

    def test_florida_state_uses_dated_torvik_without_forcing_large_market_spread(self):
        from tools.ncaam_external_ratings import read_rating_rows
        games=p.Game("fsu",2027,datetime(2026,12,22,23,tzinfo=UTC),
                     "Florida State","Bethune-Cookman",False,None)
        now=datetime(2026,12,22,17,tzinfo=UTC)
        rows=[dict(zip(("date","team","adjoe","adjde","adjt","barthag"),x))
              for x in [("20261221","Florida St.",116.9048,102.9821,72.7632,.8),
                        ("20261221","Bethune Cookman",106.2353,107.6708,69.0917,.4)]]
        ratings=read_rating_rows(rows)
        val,meta=p.regular_forecast(games,(11.4,148.7),((15,151),.25),ratings,["20261221"],now,mismatch_margin=True)
        self.assertEqual(p.REGULAR_TRANK,meta["source"])
        self.assertEqual(.35,meta["trank_weight"])
        self.assertGreater(val[0],11.4)
        self.assertLess(val[0],21.5)
        self.assertEqual(p.REGULAR_BASELINE,p.regular_forecast(games,(11.4,148.7),((15,151),.25),
            ratings,["20261221"],games.date,mismatch_margin=True)[1]["source"])

    def test_started_game_never_receives_this_blend(self):
        self.assertEqual(p.REGULAR_BASELINE,p.regular_forecast(GAME,(4,140),((8,144),.25),{},[],GAME.date)[1]["source"])

if __name__=="__main__":unittest.main()
