
"""Focused FBS rich-feature safety tests."""
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch
from tools import fbs_rich_features as rich
from tools import fbs_rich_replay as replay

class RichFeatureTests(unittest.TestCase):
    def setUp(self):
        self.g=SimpleNamespace(id="1",home_id="10",away_id="20",season=2026,
                         time=datetime(2026,9,12,18,tzinfo=timezone.utc))
        self.head="season,game_id,team_id,start_date,off_3rd_down_pct\n"
        self.row="2026,1,10,2026-09-12T18:00:00Z,0.35\n"
        self.fh="season,season_type,week,team_id,last_updated,run_date_time_key,snapshot_is_contemporaneous,snapshot_out_of_sequence,fpi\n"
        self.h="2026,2,2,10,2026-09-10T09:00Z,20260910040000,true,false,14\n"
        self.a="2026,2,2,20,2026-09-10T09:00Z,20260910040000,true,false,4\n"
    def test_exact_team_and_time(self):
        data=rich.parse_rich(self.head+self.row,[self.g])
        self.assertEqual(data["1","10"][rich.RICH.index("off_3rd_down_pct")],.35)
        self.assertFalse(rich.parse_rich(self.head+self.row.replace(",10,",",30,"),[self.g]))
        self.assertFalse(rich.parse_rich(self.head+self.row.replace("18:00","17:00"),[self.g]))
        self.assertFalse(rich.parse_rich(self.head+self.row*2,[self.g]))
    def test_invalid_or_incomplete_editions(self):
        raw=self.fh+self.h+self.a
        ed=rich.parse_fpi(raw,2026)
        self.assertEqual(len(ed),1)
        self.assertEqual(rich.fpi_game(self.g,ed,self.g.time)[0],14)
        self.assertIsNone(rich.fpi_game(self.g,ed,self.g.time-timedelta(days=3)))
        self.assertFalse(rich.parse_fpi(raw+self.a,2026))
        self.assertFalse(rich.parse_fpi(raw.replace("20260910040000","20260910040066"),2026))
        self.assertIsNone(rich.fpi_game(self.g,rich.parse_fpi(self.fh+self.h,2026),self.g.time))
        ambiguous=raw+self.h.replace(",2,2,",",2,3,")+self.a.replace(",2,2,",",2,3,")
        self.assertFalse(rich.parse_fpi(ambiguous,2026))
    def test_missingness(self):
        result=list(rich.append_features([(self.g,[3],None)],{}, {},self.g.time,True))
        self.assertEqual(result[0][1],[3]+[0.]*4*(len(rich.RICH)+len(rich.FPI_KEYS)))
        self.assertEqual(rich.mask([0.,None]),[0.,1.,0.,0.])
    def test_score(self):
        g=SimpleNamespace(scores=(28,14))
        s=replay.score([(g,[],None)],[(10,41)])
        self.assertEqual(s["winner_hits"],1)
        self.assertEqual(s["margin_mae"],4)
        self.assertEqual(s["total_mae"],1)
        self.assertEqual(s["margin_within7"],1)
    def test_entrypoint(self):
        with patch.object(replay,"sources",return_value={}) as get, patch.object(replay,"run",return_value={"ok":True}) as run, patch("builtins.print") as pr:
            replay.main(["--input-dir","/tmp/fake","--holdout","2025"])
            get.assert_called_once(); run.assert_called_once()
            self.assertIn('"ok": true',pr.call_args.args[0])

if __name__=="__main__":
    unittest.main()
