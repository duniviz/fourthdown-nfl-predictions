import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
import json
from datetime import datetime, timezone, timedelta
from tools.parlay_learning_lab import leg, combos, Learner, replay, signature, run, grade_frozen
from tools.parlay_scoring_markets import scoring_leg, td_box_results, price

def rows(i, actual=20):
    gid=f"2026_{i:02}_HOU_PHI"
    return [leg(gid,n,t,"receiving_yards",25,24,19.5,actual) for n,t in (("a","HOU"),("b","HOU"),("c","PHI"))]

def games(n, actual=20):
    return {str(i):{"week":(2026,i),"kickoff":datetime(2026,9,1,tzinfo=timezone.utc)+timedelta(days=7*i),"legs":rows(i,actual)} for i in range(1,n+1)}

class TestParlayLearning(unittest.TestCase):
    def test_agreement_and_half_points(self):
        self.assertIsNone(leg("2026_01_HOU_PHI","a","HOU","receiving_yards",25,10,19.5))
        self.assertIsNone(leg("2026_01_HOU_PHI","a","HOU","receiving_yards",25,24,20))
        self.assertIsNone(leg("2026_01_HOU_PHI","a","NYG","receiving_yards",25,24,19.5))
    def test_distinct_player(self):
        r=rows(1);r[1]["player"]="a"
        self.assertEqual(combos(r),[])
    def test_min_matching_games(self):
        c=combos(rows(10))[0]
        self.assertIsNone(Learner(games(7)).estimate(c))
        estimate=Learner(games(8)).estimate(c)
        self.assertEqual(estimate["training_games"],8)
        self.assertGreater(estimate["probability"],estimate["independent"])
        self.assertLessEqual(estimate["probability"],1)
        self.assertAlmostEqual(sum(estimate["distribution"]),1)
        self.assertAlmostEqual(estimate["distribution"][7],estimate["probability"],places=6)
    def test_same_team_relationship(self):
        c=rows(10);c[2]["team"]="HOU"
        self.assertIsNone(Learner(games(12)).estimate(c))
    def test_holdout_excludes_future(self):
        h=games(10)
        result=replay(h)
        self.assertEqual(result["games"],2)
        h["10"]["legs"]=rows(10,0)
        changed=replay(h)
        self.assertEqual(result["rows"][0],changed["rows"][0])
        self.assertEqual(result["rows"][1]["joint"],changed["rows"][1]["joint"])
        self.assertNotEqual(result["rows"][1]["outcome"],changed["rows"][1]["outcome"])

    def test_freeze_once_and_grade_only_after_final(self):
        now=datetime(2026,12,24,12,tzinfo=timezone.utc)
        hist=games(8)
        l=rows(12)
        for x in l:
            del x["actual"];del x["hit"];x["player_id"]=x["player"]
        gid=l[0]["game_id"]
        kickoff=now+timedelta(hours=2)
        current={gid:{"kickoff":kickoff.isoformat(),"home":"PHI","away":"HOU","legs":l}}
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            with patch("tools.parlay_learning_lab.historic",return_value=(hist,{})),patch("tools.parlay_learning_lab.live",return_value=current):
                a=run(root,now)
                self.assertEqual(a["prospective"]["frozen"],1)
                archive=(root/"lab/data/parlay-learning-snapshots.json").read_text()
                run(root,now+timedelta(minutes=1))
                self.assertEqual((root/"lab/data/parlay-learning-snapshots.json").read_text(),archive)
            (root/"data").mkdir()
            (root/"data/game-official-results.json").write_text(json.dumps({"rows":[{
                "game_id":gid,"kickoff_utc":kickoff.isoformat(),"home":"PHI","away":"HOU",
                "home_score":21,"away_score":14}]}))
            (root/"data/player-results.json").write_text(json.dumps({"rows":[{
                "game_id":gid,"player_id":x["player_id"],"team":x["team"],
                "stat_key":x["market"],"actual":20} for x in l]}))
            with patch("tools.parlay_learning_lab.historic",return_value=(hist,{})),patch("tools.parlay_learning_lab.live",return_value={}),patch("tools.parlay_learning_lab.paired_team_history"),patch("tools.parlay_learning_lab.scoring_candidates",return_value={}):
                self.assertEqual(run(root,kickoff+timedelta(hours=1))["prospective"]["graded"],0)
                self.assertEqual(run(root,kickoff+timedelta(hours=9))["prospective"]["hits"],1)

    def test_legacy_frozen_grade_exact_identity_and_original_line(self):
        gid="2026_16_LA_SEA"
        kick=datetime(2026,12,26,1,15,tzinfo=timezone.utc)
        legs=[dict(game_id=gid,player=name,player_id=pid,team=team,market=market,
                   line=line,side="over") for name,pid,team,market,line in (
            ("Stafford","a","LA","passing_yards",197.5),
            ("Atwell","b","LA","receiving_yards",9.5),
            ("Kupp","c","SEA","receiving_yards",20.5))]
        record=dict(game_id=gid,kickoff=kick.isoformat(),captured_at=(kick-timedelta(hours=3)).isoformat(),
                    top=dict(legs=legs,probability=.2))
        f=dict(game_id=gid,home="SEA",away="LA",kickoff_utc=kick.isoformat(),home_score=20,away_score=21)
        actuals=[dict(game_id=gid,player="different display",player_id=l["player_id"],team=l["team"],
                      stat_key=l["market"],actual=v,dk_line=0,recommendation_result="hit")
                 for l,v in zip(legs,[191,15,12])]
        settle=lambda rs=[record],fs=[f],ps=actuals,now=kick+timedelta(hours=9):grade_frozen(rs,fs,ps,now)
        grades,settled=settle()
        self.assertEqual(grades,[dict(game_id=gid,outcome=0,probability=.2)])
        self.assertEqual([l["status"] for l in settled[0]["legs"]],["miss","hit","miss"])
        self.assertEqual(settle(now=kick+timedelta(hours=8))[1][0]["status"],"pending")
        self.assertEqual(settle(fs=[])[1][0]["status"],"pending")
        self.assertEqual(settle(fs=[dict(f,away="LAR")])[1][0]["status"],"ambiguous")
        self.assertEqual(settle(fs=[dict(f,kickoff_utc=(kick+timedelta(minutes=1)).isoformat())])[1][0]["status"],"ambiguous")
        self.assertEqual(settle(rs=[dict(record,captured_at=kick.isoformat())])[1][0]["status"],"invalid")
        self.assertEqual(settle(ps=actuals[:-1])[1][0]["status"],"missing")
        self.assertEqual(settle(ps=actuals[:-1]+[dict(actuals[-1],team="LA")])[1][0]["status"],"missing")
        self.assertEqual(settle(ps=actuals+[dict(actuals[-1],actual=13)])[1][0]["status"],"ambiguous")
        self.assertEqual(settle(ps=actuals[:-1]+[dict(actuals[-1],actual=None)])[1][0]["status"],"missing")
        self.assertEqual(settle(ps=actuals[:-1]+[dict(actuals[-1],actual_status="void",actual=None)])[1][0]["status"],"void")
        self.assertEqual(settle(ps=actuals[:-1]+[dict(actuals[-1],actual=20.5)])[1][0]["status"],"push")
        self.assertEqual(settle(ps=actuals[:-1]+[dict(actuals[-1],actual=0)])[1][0]["legs"][-1]["actual"],0)


class TestScoringMarkets(unittest.TestCase):
    def test_spread_and_total_sides(self):
        gid="2026_01_HOU_PHI"
        x=scoring_leg(gid,"game_spread","PHI","HOU",3,4,5.5,1)
        self.assertEqual((x["team"],x["side"],x["hit"]),("HOU","under",1))
        self.assertIsNone(scoring_leg(gid,"game_spread","PHI","HOU",3,4,4,1))
        x=scoring_leg(gid,"game_total","PHI","HOU",45,44,42.5,49)
        self.assertEqual((x["team"],x["hit"]),("GAME",1))
        w=scoring_leg(gid,"game_winner","PHI","HOU",3,4,0,0)
        self.assertNotIn("hit",w)

    def test_no_redundant_winner_and_spread(self):
        gid="2026_01_HOU_PHI"
        winner=scoring_leg(gid,"game_winner","PHI","HOU",3,4,0)
        spread=scoring_leg(gid,"game_spread","PHI","HOU",3,4,1.5)
        self.assertEqual(combos([winner,spread,rows(1)[0]]),[])

    def test_td_requires_final_exact_game_and_participant(self):
        game={"home":"PHI","away":"HOU","kickoff":"2026-12-25T01:15:00Z"}
        def athlete(name,pid):
            return {"athlete":{"id":pid,"displayName":name},"stats":["1"]}
        detail={"header":{"competitions":[{"date": game["kickoff"],"status":{"type":{"completed":True}},
          "competitors":[{"homeAway":"home","team":{"abbreviation":"PHI"},"score":"7"},{"homeAway":"away","team":{"abbreviation":"HOU"},"score":"0"}]}]},
          "boxscore":{"players":[{"team":{"abbreviation":"PHI"},"statistics":[{"athletes":[athlete("A Runner","1"),athlete("B Player","2")]}]}]},
          "scoringPlays":[{"scoringType":{"abbreviation":"TD"},"team":{"abbreviation":"PHI"},"text":"A Runner 2 Yd Rush","homeScore":7,"awayScore":0}]}
        legs=[{"team":"PHI","espn_athlete_id":str(i),"player_id":str(i)} for i in (1,2,3)]
        self.assertEqual(td_box_results(detail,game,legs),{"1":1,"2":0})
        self.assertEqual(td_box_results(detail,dict(game,kickoff="2026-12-25T02:15:00Z"),legs),{})
        detail["scoringPlays"][0]["text"]="Unknown athlete 2 Yd Rush"
        self.assertEqual(td_box_results(detail,game,legs),{})
        self.assertIsNone(price("99"))
        self.assertEqual(price("+150"),150)

if __name__=="__main__":unittest.main()
