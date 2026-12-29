import unittest
from datetime import datetime,timedelta,timezone
import pandas as pd
from tools.nfl_play_volume_challenger import *
UTC=timezone.utc
class TestProspectiveVolume(unittest.TestCase):
    def setUp(self):
        self.kick=datetime(2027,1,2,19,tzinfo=UTC);self.now=self.kick-timedelta(minutes=20)
        stamp=lambda m:(self.kick-timedelta(minutes=m)).isoformat()
        self.g={"game_id":"2026_17_NYG_DET","season":2026,"week":17,"home":"DET","away":"NYG","kickoff_utc":self.kick.isoformat()}
        self.row={"game_id":self.g["game_id"],"player_id":"00-0000001","player":"Test Receiver","team":"NYG","opponent":"DET","market":"player_rec_yds","projection":12.,"dk_line":9.5,"kickoff":self.kick.isoformat(),"captured_at":stamp(90),"saved_at_utc":stamp(30),"dk_captured_at":stamp(35),"dk_provider_updated_at_utc":stamp(36)}
        self.q={"market_key":"player_receiving_yards","player":"Test Receiver","away_team":"New York Giants","home_team":"Detroit Lions","commence_time":self.kick.isoformat(),"line":9.5,"observed_at_utc":stamp(35),"last_update":stamp(36),"bookmaker":"draftkings","over_price":-110,"under_price":-110}
        self.d={"games":[self.g],"locks":[{"game_id":self.g["game_id"],"kickoff_utc":self.kick.isoformat(),"lock_status":"official","captured_at_utc":stamp(30)}],"snapshots":[self.row],"odds":{"bookmaker":"draftkings","rows":[self.q]},"player":{"generated_at_utc":stamp(90),"players":[{**self.row,"market_key":"player_rec_yds"}]},"count":{}}
        rows=[{"posteam":t,"defteam":o,"season":2026,"plays":64,"passrate":.5} for t,o in [("NYG","DET"),("DET","NYG")] for _ in range(3)]
        self.hist=(pd.DataFrame(rows),pd.DataFrame([{"receiver_player_id":self.row["player_id"],"season":2026,"passes":40} for _ in range(3)]))
    def test_exact_quote_and_no_late_freeze(self):
        c=eligible(self.d,self.now);self.assertEqual(len(c),1)
        out=freeze([],c,{(2026,17):self.hist},self.now)
        self.assertEqual(len(out),1);self.assertAlmostEqual(out[0]["candidate"],9.6)
        self.assertEqual(freeze(out,c,{(2026,17):self.hist},self.now),out)
        self.assertEqual(freeze([],c,{(2026,17):self.hist},self.kick),[])
        self.assertEqual(eligible(self.d,self.kick),[])
        self.q["line"]=10.5
        self.assertEqual(eligible(self.d,self.now),[])
    def test_disallow_stale_provider_and_wrong_identity(self):
        self.row["dk_provider_updated_at_utc"]=(self.kick-timedelta(minutes=61)).isoformat()
        self.assertEqual(eligible(self.d,self.now),[])
        self.row["dk_provider_updated_at_utc"]=self.q["last_update"]
        self.d["player"]["players"][0]["projection"]=13.0
        self.assertEqual(eligible(self.d,self.now),[])
    def test_grade_only_exact_selected_line_and_identity(self):
        out=freeze([],eligible(self.d,self.now),{(2026,17):self.hist},self.now)
        result={**self.row,"stat_key":"receiving_yards","actual":10.}
        self.assertEqual(grade(out,[result],self.now),out)
        final=self.kick+timedelta(hours=6)
        self.assertEqual(grade(out,[{**result,"dk_line":10.5}],final),out)
        self.assertEqual(grade(out,[{**result,"player_id":"WRONG"}],final),out)
        graded=grade(out,[result],final);self.assertEqual(graded[0]["grade"]["candidate_result"],"hit")
        self.assertEqual(summarize(graded)["player_rec_yds"]["paired_decisions"],1)
        self.assertEqual(grade(graded,[{**result,"actual":0}],final),graded)
    def test_prior_weeks_only_and_missing_coverage_fail_closed(self):
        sched=pd.DataFrame([{"game_id":"g1","season":2026,"week":16,"game_type":"REG","gameday":"2026-12-27","gametime":"13:00","home_team":"DET","away_team":"NYG","home_score":20,"away_score":17},{"game_id":"g2","season":2026,"week":17,"game_type":"REG","gameday":"2027-01-02","gametime":"13:00","home_team":"DET","away_team":"NYG","home_score":40,"away_score":30}])
        rows=[{"game_id":gid,"posteam":t,"defteam":o,"play_type":"pass","pass_attempt":1,"sack":0,"receiver_player_id":"pid"} for gid in ["g1","g2"] for t,o in [("DET","NYG"),("NYG","DET")] for _ in range(25)]
        p=pd.DataFrame(rows);h=prior_stats(p,sched,2026,17,self.now)
        self.assertIsNotNone(h);self.assertEqual(set(h[0].game_id),{"g1"})
        self.assertIsNone(prior_stats(p[p.posteam=="DET"],sched,2026,17,self.now))
if __name__=="__main__":unittest.main()
