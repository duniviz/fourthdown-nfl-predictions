import unittest
from datetime import datetime,timedelta,timezone
import pandas as pd
from tools import nfl_last10_h2h as m

UTC=timezone.utc
KICK=datetime(2027,1,2,21,30,tzinfo=UTC)
NOW=KICK-timedelta(minutes=24)
def lock():
    return {"game_id":"2026_17_WAS_JAX","season":2026,"week":17,"home":"JAX","away":"WAS","kickoff_utc":KICK.isoformat(),
            "forecast_at_utc":(KICK-timedelta(minutes=90)).isoformat(),"captured_at_utc":(KICK-timedelta(minutes=30)).isoformat(),
            "dk_at_utc":(KICK-timedelta(minutes=40)).isoformat(),"dk_total_observed_at_utc":(KICK-timedelta(minutes=40)).isoformat(),
            "dk_total_updated_at_utc":(KICK-timedelta(minutes=42)).isoformat(),"source":"DraftKings","lock_status":"official",
            "projected_total":44.5,"projected_margin_home":1.,"predicted_winner":"JAX","dk_total":45.5}
def prediction():
    return {"home":"JAX","away":"WAS","kickoff":KICK.isoformat(),"trained_before":[2026,17],"train_games":400,
            "train_sha256":"a"*64,"features_sha256":"b"*64,"base":{"total":45.,"margin":3.},
            "both":{"total":51.,"margin":-1.}}
def freeze(ls=None,now=NOW,records=None,p=None,generated=NOW):
    return m.freeze(records or [],ls or [lock()],{lock()["game_id"]:p or prediction()},now,"commit","hash",generated)
class Challenger(unittest.TestCase):
    def test_exact_freeze_and_grade(self):
        r=freeze()[0]
        self.assertEqual(r["candidate"],{"total":47.5,"margin":-1.})
        self.assertEqual(r["candidate_winner"],"WAS")
        f={**lock(),"home_score":23.,"away_score":24.}
        result=m.grade([r],[lock()],[f],KICK+timedelta(hours=5))[0]
        self.assertEqual(result["grade"]["total"]["candidate_result"],"hit")
        self.assertEqual(result["grade"]["margin"]["candidate_result"],"hit")
        self.assertEqual(m.summary([result])["winner"]["candidate_hits"],1)
        self.assertEqual(freeze(records=[r],p={**prediction(),"both":{"total":10.,"margin":3.}}),[r])
        self.assertEqual(m.grade([result],[lock()],[f],KICK+timedelta(hours=6)),[result])
    def test_bad_line_or_time_rejected(self):
        for change in ({"lock_status":"early_pregame"},{"source":"SportsGameOdds"},{"dk_total":None},
                       {"forecast_at_utc":KICK.isoformat()},{"dk_total_updated_at_utc":KICK.isoformat()},
                       {"predicted_winner":"WAS"}):
            self.assertEqual(freeze(ls=[{**lock(),**change}]),[])
        self.assertEqual(freeze(now=KICK+timedelta(seconds=1)),[])
        self.assertEqual(freeze(generated=KICK),[])
        self.assertEqual(freeze(p={**prediction(),"trained_before":[2026,18]}),[])
        self.assertEqual(freeze(p={**prediction(),"away":"CHI"}),[])
        self.assertEqual(freeze(ls=[lock(),lock()]),[])
    def test_grade_preserves_identity(self):
        r=freeze()[0];f={**lock(),"home_score":20.,"away_score":25.}
        self.assertEqual(m.grade([r],[{**lock(),"dk_total":46.}], [f],KICK+timedelta(hours=5)),[r])
        self.assertEqual(m.grade([r],[lock()],[{**f,"dk_total":46.}],KICK+timedelta(hours=5)),[r])
        self.assertEqual(m.grade([r],[lock()],[f],KICK+timedelta(hours=2)),[r])
    def test_future_week_scores_do_not_change_features(self):
        def game(i,week,hs,aws):
            return dict(game_id=f"g{i}",season=2026,game_type="REG",week=week,home_team="JAX",away_team="WAS",
                        gameday=f"2026-09-{1+i:02}",gametime="13:00",home_rest=7,away_rest=7,div_game=0,roof="dome",home_score=hs,away_score=aws)
        earlier=[game(i,i+1,24,20) for i in range(8)]
        # Unit test the prior-history algorithm separately by supplying enough past rows in a replicated synthetic historical schedule.
        rows=[]
        for y in range(2010,2026):
            for i,r in enumerate(earlier):
                rows.append({**r,"game_id":f"{y}_{i}","season":y,"gameday":f"{y}-09-{1+i:02}"})
        # Add two legal rows per week, with a separate team pairing, to exceed the fit minimum.
        rows.extend([{**r,"game_id":r["game_id"]+"_b","home_team":"CHI","away_team":"GB"} for r in list(rows)])
        target=game(9,17,999,0)
        x=pd.DataFrame(rows+[target]);y=x.copy();y.loc[y.game_id==target["game_id"],["home_score","away_score"]]=[0,999]
        a=m.features(x,2026,17,NOW);b=m.features(y,2026,17,NOW)
        self.assertIsNotNone(a);self.assertEqual(a,b)
        # Missing historical results must fail closed.
        x.loc[0,"home_score"]=None
        self.assertIsNone(m.features(x,2026,17,NOW))
if __name__=="__main__":unittest.main()
