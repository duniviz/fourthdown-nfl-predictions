import unittest
from datetime import datetime,timezone,timedelta
from live.td_receipts import capture,grade,complete_scorers
UTC=timezone.utc
def t(h,m=0):return datetime(2026,12,27,h,m,tzinfo=UTC)
def iso(h,m=0):return t(h,m).isoformat()
class TDReceiptTests(unittest.TestCase):
    def setUp(self):
        self.g={"game_id":"2026_16_GB_CHI","home":"CHI","away":"GB","kickoff_utc":iso(18)}
        self.schedule={self.g["game_id"]:self.g}
        self.qb={"game_id":self.g["game_id"],"player_id":"q","player":"Quarter Back","team":"GB","opponent":"CHI","stat_key":"passing_tds","projection":1.8,"availability_status":"active"}
        self.wr={**self.qb,"player_id":"r","player":"Wide Receiver","stat_key":"anytime_td","projection":40,"projection_probability":.4}
        self.qb_td={**self.qb,"stat_key":"anytime_td","projection":15,"projection_probability":.15}
        self.feed={"generated_at_utc":iso(16),"players":[self.qb,self.wr,self.qb_td]}
        quote={"home_team":"Chicago Bears","away_team":"Green Bay Packers","commence_time":iso(18),"last_update":iso(17),"observed_at_utc":iso(17,10),"player":"Quarter Back","market_key":"player_passing_touchdowns","line":1.5,"over_price":-110,"under_price":-110}
        self.odds={"bookmaker":"draftkings","rows":[quote,{**quote,"player":"Wide Receiver","market_key":"player_anytime_td","line":.5,"yes_price":200},{**quote,"market_key":"player_anytime_td","line":.5,"yes_price":400}]}
        self.final={"game_id":self.g["game_id"],"home_team":"CHI","away_team":"GB","home_score":0,"away_score":7,"gameday":"2026-12-27","gametime":"13:00"}
        self.stats=[{"game_id":self.g["game_id"],"team":"GB","player_id":"q","passing_tds":1},{"game_id":self.g["game_id"],"team":"GB","player_id":"r","receiving_tds":1}]
        self.plays=[{"game_id":self.g["game_id"],"play_id":1,"home_team":"CHI","away_team":"GB","total_home_score":0,"total_away_score":6,"touchdown":1,"td_player_id":"r","td_team":"GB","play_type":"pass","two_point_attempt":0},{"game_id":self.g["game_id"],"play_id":2,"home_team":"CHI","away_team":"GB","total_home_score":0,"total_away_score":0,"touchdown":0,"play_type":"no_play"},{"game_id":self.g["game_id"],"play_id":3,"home_team":"CHI","away_team":"GB","total_home_score":0,"total_away_score":7,"touchdown":0,"play_type":"extra_point","two_point_attempt":0}]
    def receipts(self):return capture([],self.feed,self.odds,self.schedule,t(17,30))
    def test_capture_exact_alias_and_probability_units(self):
        rows=self.receipts()
        self.assertEqual(len(rows),3)
        anytime=next(r for r in rows if r["player_id"]=="r")
        self.assertEqual(anytime["projection"],.4)
        self.assertEqual(anytime["yes_price"],200)
        self.assertEqual(anytime["projection_unit"],"probability")
    def test_no_postkick_capture_or_missing_quote_stamp(self):
        self.assertEqual(capture([],self.feed,self.odds,self.schedule,t(18)),[])
        r=self.receipts()
        self.assertEqual(capture(r,self.feed,self.odds,self.schedule,t(18)),r)
        odds={"bookmaker":"draftkings","rows":[{k:v for k,v in self.odds["rows"][0].items() if k!="observed_at_utc"}]}
        self.assertEqual(capture([],self.feed,odds,self.schedule,t(17,30)),[])
    def test_competing_main_lines_and_wrong_matchup(self):
        q=self.odds["rows"][0];odds={"bookmaker":"draftkings","rows":[q,{**q,"line":2.5}]}
        self.assertEqual(capture([],self.feed,odds,self.schedule,t(17,30)),[])
        odds={"bookmaker":"draftkings","rows":[{**q,"away_team":"Dallas Cowboys"}]}
        self.assertEqual(capture([],self.feed,odds,self.schedule,t(17,30)),[])
    def test_count_and_scorer_grade_distinct(self):
        rows=grade(self.receipts(),[self.final],self.stats,self.plays)["rows"]
        keyed={(x["receipt"]["player_id"],x["receipt"]["stat_key"]):x for x in rows}
        self.assertEqual(keyed[("q","passing_tds")]["actual"],1)
        self.assertEqual(keyed[("q","passing_tds")]["result"],"miss")
        self.assertEqual(keyed[("q","anytime_td")]["actual"],0)
        self.assertEqual(keyed[("r","anytime_td")]["actual"],1)
    def test_unknown_participation_and_incomplete_scoring_not_miss(self):
        rows=grade(self.receipts(),[self.final],self.stats[:1],self.plays[:1])["rows"]
        st={(x["receipt"]["player_id"],x["receipt"]["stat_key"]):x["status"] for x in rows}
        self.assertEqual(st[("r","anytime_td")],"participation_unverified")
        self.assertEqual(st[("q","anytime_td")],"scoring_feed_incomplete")
        inactive={**self.stats[1],"active":False}
        rows=grade(self.receipts(),[self.final],[self.stats[0],inactive],self.plays)["rows"]
        self.assertEqual(next(x for x in rows if x["receipt"]["player_id"]=="r")["status"],"inactive")
    def test_push_and_missing_count_distinguished(self):
        receipts=self.receipts()
        r=next(x for x in receipts if x["stat_key"]=="passing_tds")
        r["line"]=1
        self.assertEqual(grade([r],[self.final],self.stats,self.plays)["rows"][0]["result"],"push")
        self.assertEqual(grade([r],[self.final],[{"game_id":r["game_id"],"player_id":"q","team":"GB"}],self.plays)["rows"][0]["status"],"stat_missing")
    def test_old_verified_scorer_result_survives_unavailable_feed(self):
        old=grade(self.receipts(),[self.final],self.stats,self.plays)["rows"]
        new=grade(self.receipts(),[self.final],self.stats,[],old)["rows"]
        self.assertEqual(old,new)
    def test_no_play_score_rollback_and_unnamed_scoring_event(self):
        self.assertEqual(complete_scorers(self.plays,self.final)[("GB","r")],1)
        bad=[{**self.plays[0],"td_player_id":None},*self.plays[1:]]
        self.assertIsNone(complete_scorers(bad,self.final))
    def test_collect_entry_point_writes_only_td_sidecar(self):
        import tempfile,json
        from pathlib import Path
        from unittest.mock import patch
        from scripts.capture_pregame_snapshots import collect
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            old={"game_id":"old","player_id":"p","market":"player_pass_yds","projection":200}
            paths={"live-v2.json":{"games":[self.g]},"player-research.json":self.feed,
                   "dk-odds.json":self.odds,"pregame-snapshots.json":{"records":[old]},
                   "player-history.json":{"players":[]}}
            for name,payload in paths.items():(d/name).write_text(json.dumps(payload))
            import scripts.capture_pregame_snapshots as module
            with patch.object(module,"DATA",d),patch.object(module,"committed_cards",return_value=[]):
                collect(d,t(17,30))
            result=json.loads((d/"pregame-snapshots.json").read_text())
            self.assertEqual(result["records"],[old])
            self.assertEqual(len(result["td_research_receipts"]),3)
            self.assertEqual(json.loads((d/"player-history.json").read_text())["players"],[])
if __name__=="__main__":unittest.main()
