import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from college_basketball import project as b, postseason as p

NOW=datetime(2027,3,4,15,tzinfo=timezone.utc)
TIP=NOW+timedelta(days=15)
BASE=b.Game("7",2027,NOW-timedelta(days=5),"Iowa","Duke",False,(75,68),"52","150","Big Ten","ACC")


def event():
    tip=TIP.isoformat()
    c={"id":"901","date":tip,"timeValid":True,"neutralSite":True,"type":{"id":"6"},
       "notes":[{"headline":"MAC Championship - Quarterfinal"}],
       "status":{"type":{"name":"STATUS_SCHEDULED","state":"pre","completed":False}},
       "competitors":[{"id":"150","homeAway":"home","team":{"id":"150"},"score":"0"},
                      {"id":"52","homeAway":"away","team":{"id":"52"},"score":"0"}],
       "odds":[{"provider":{"id":"100","name":"DraftKings"},
                "homeTeamOdds":{"team":{"id":"150"}},"awayTeamOdds":{"team":{"id":"52"}},
                "pointSpread":{"home":{"close":{"line":"-4.5"}},"away":{"close":{"line":"+4.5"}}},
                "moneyline":{"home":{"close":{"odds":"-200"}},"away":{"close":{"odds":"+170"}}},
                "total":{"over":{"close":{"line":"o139.5"}},"under":{"close":{"line":"u139.5"}}}}]}
    return {"id":"901","season":{"type":2,"year":2027},"date":tip,"competitions":[c]}


class BasketballPostseason(unittest.TestCase):
    def add(self,e,now=NOW,seen=None):
        return p.supplement([BASE],[(seen or now,{"events":[e]})],2027,now,b.Game,b.dt)

    def test_keeps_regular_season_horizon_and_recognizes_championship_labels(self):
        csv=("id,start_date,home_location,away_location,home_id,away_id,neutral_site,status_type_completed,"
             "status_type_state,season_type,type_id,time_valid,notes_headline\n"
             f"2,{TIP.isoformat()},Iowa,Duke,52,150,false,false,pre,2,6,true,MAC Championship - Quarterfinal\n")
        g=b.current_schedule(csv,2027)[0]
        self.assertTrue(p.on_slate(g,NOW))
        self.assertFalse(p.on_slate(replace(g,postseason_label=""),NOW))
        nov=datetime(2026,11,25,tzinfo=timezone.utc)
        self.assertEqual(p.label_for(nov,2,"Invitational Tournament Final",6),"")
        self.assertEqual(p.label_for(TIP,3,"NIT Quarterfinal",6),"NIT Quarterfinal")

    def test_dk_quotes_orient_to_neutral_ids_and_are_display_only(self):
        rows,price=self.add(event())
        self.assertEqual((rows[1].home,rows[1].away),("Iowa","Duke"))
        line=price["901"]
        self.assertEqual((line["home_spread"],line["home_moneyline"],line["total"]),(4.5,170,139.5))
        self.assertEqual(line["source"],"DraftKings via ESPN")
        self.assertIsNone(b.trial.snapshot(line,"spread",TIP,NOW))

    def test_rejects_unknown_pairings_other_books_and_unbalanced_spreads(self):
        e=event();c=e["competitions"][0]; c["competitors"][0]["id"]="-1"; c["competitors"][0]["team"]["id"]="-1"
        self.assertEqual(self.add(e),([BASE],{}))
        e=event();e["competitions"][0]["odds"][0]["provider"]["name"]="Other"
        self.assertEqual(self.add(e)[1],{})
        e=event();e["competitions"][0]["odds"][0]["pointSpread"]["away"]["close"]["line"]="+5"
        self.assertNotIn("home_spread",self.add(e)[1]["901"])

    def test_restores_final_without_showing_closed_prices_and_keeps_orientation(self):
        e=event(); c=e["competitions"][0]
        c["status"]["type"]={"name":"STATUS_FINAL","state":"post","completed":True}
        c["competitors"][0]["score"]="70";c["competitors"][1]["score"]="66"
        games,prices=self.add(e,TIP+timedelta(hours=9))
        self.assertEqual(games[-1].scores,(66,70));self.assertFalse(prices)

    def test_no_duplicates_and_no_timestamp_guess(self):
        e=event();games,_=self.add(e); g=games[-1]
        same,prices=p.supplement([BASE,g],[(NOW,{"events":[e,e]})],2027,NOW,b.Game,b.dt)
        self.assertEqual(len(same),2)
        self.assertTrue(prices["901"]["display_only"])
        self.assertNotIn("home_spread_updated_at",prices["901"])
