import copy
import unittest
from unittest.mock import patch
from datetime import datetime,timedelta,timezone

from college import project as f


NOW=datetime(2026,12,7,15,tzinfo=timezone.utc)
TIP=NOW+timedelta(days=12)
BASE=f.Game("12",2026,"12","regular",NOW-timedelta(days=12),"11","22","Iowa","Tennessee",False,(21,17),"Big Ten","SEC")


def event():
    time=TIP.isoformat()
    return {"id":"901","season":{"year":2026,"type":3},"date":time,"week":{"number":1},
            "competitions":[{"id":"901","date":time,"neutralSite":False,"timeValid":True,
                "status":{"type":{"state":"pre","name":"STATUS_SCHEDULED","completed":False}},
                "notes":[{"headline":"College Football Playoff First Round Game"}],
                "competitors":[{"id":"22","team":{"id":"22"},"homeAway":"home","score":"0"},
                               {"id":"11","team":{"id":"11"},"homeAway":"away","score":"0"}],
                "odds":[{"provider":{"id":"100","name":"DraftKings"},
                         "homeTeamOdds":{"team":{"id":"22"}},"awayTeamOdds":{"team":{"id":"11"}},
                         "pointSpread":{"home":{"close":{"line":"-4"}},"away":{"close":{"line":"+4"}}},
                         "total":{"over":{"close":{"line":"o37.5"}},"under":{"close":{"line":"u37.5"}}},
                         "moneyline":{"home":{"close":{"odds":"-225"}},"away":{"close":{"odds":"+185"}}}}]}]}


class Postseason(unittest.TestCase):
    def test_supplements_real_matchup_outside_regular_horizon(self):
        games,lines=f.supplement_postseason([BASE],{"events":[event()]},2026,NOW)
        g=games[1]
        self.assertEqual((g.stage,g.home,g.away,g.home_conference,g.away_conference),
                        ("postseason","Tennessee","Iowa","SEC","Big Ten"))
        self.assertIn("Playoff",g.postseason_label)
        self.assertTrue(f.on_slate(g,NOW))
        self.assertFalse(f.on_slate(f.replace(g,stage="regular"),NOW))
        self.assertEqual(lines[g.id]["home_spread"],-4)
        self.assertEqual(lines[g.id]["total"],37.5)
        self.assertEqual(lines[g.id]["away_moneyline"],185)
        self.assertTrue(lines[g.id]["display_only"])

    def test_excludes_placeholders_tbd_wrong_season_non_fbs_and_conflicts(self):
        for field,value in (("timeValid",False),("neutralSite",None)):
            e=event()
            e["competitions"][0][field]=value
            self.assertEqual(f.supplement_postseason([BASE],{"events":[e]},2026,NOW),([BASE],{}))
        e=event()
        e["season"]["year"]=2027
        other=event()
        other["competitions"][0]["competitors"][0]["team"]["id"]="-2"
        self.assertEqual(f.supplement_postseason([BASE],{"events":[e,other]},2026,NOW),([BASE],{}))
        a=event(); b=copy.deepcopy(a); b["competitions"][0]["neutralSite"]=True
        self.assertEqual(f.supplement_postseason([BASE],{"events":[a,b]},2026,NOW),([BASE],{}))

    def test_no_open_only_wrong_team_price_or_other_book(self):
        for change in ("team","book","open"):
            e=event(); a=e["competitions"][0]["odds"][0]
            if change=="team":a["homeTeamOdds"]["team"]["id"]="11"
            elif change=="book":a["provider"]["name"]="Other"
            else:
                for key in ("pointSpread","moneyline","total"):
                    for choice in a[key].values():choice["open"]=choice.pop("close")
            g,l=f.supplement_postseason([BASE],{"events":[e]},2026,NOW)
            self.assertEqual(len(g),2)
            self.assertEqual(l,{})

    def test_no_pregame_display_after_kickoff_and_reads_actual_final(self):
        e=event();c=e["competitions"][0]
        c["status"]["type"]={"state":"post","completed":True,"name":"STATUS_FINAL"}
        c["competitors"][0]["score"]="20"; c["competitors"][1]["score"]="17"
        g,l=f.supplement_postseason([BASE],{"events":[e]},2026,TIP+timedelta(hours=4))
        self.assertEqual(g[-1].scores,(20,17))
        self.assertEqual(l,{})

    def test_fallback_shows_model_but_never_enters_lock_or_trial(self):
        tick=TIP-timedelta(minutes=30)
        games,lines=f.supplement_postseason([BASE],{"events":[event()]},2026,tick)
        with patch.object(f,"train",return_value=object()),patch.object(f,"replay",return_value=None),patch.object(f,"predict",return_value=[(5,40)]):
            lockout=f.publish(games,tick,2026,{},[],"missing_key",display_lines=lines)
        (g,)=lockout["upcoming"]
        self.assertEqual(g["display_lines"]["home_spread"],-4)
        self.assertEqual(g["picks"]["ml"]["spread"],"home")
        self.assertFalse(g["lines"])
        locked=lockout["locks"][g["id"]]
        self.assertNotIn("display_lines",locked)
        self.assertFalse(locked["lines"])
        self.assertEqual(lockout["market_trial"]["spread"]["captured"],0)
        self.assertEqual(lockout["odds_coverage"]["postseason_projections"],1)
