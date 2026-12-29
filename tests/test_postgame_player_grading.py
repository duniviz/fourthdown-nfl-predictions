import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch, Mock
from scripts.pending_player_grades import pending_games
from live import player_results

class TestPostgameCollection(unittest.TestCase):
    def setUp(self):
        self.now=datetime.now(timezone.utc)
        self.game=f"{self.now.year}_16_AAA_BBB"
        self.kickoff=self.now-timedelta(hours=4)
        self.base={
            "game_id":self.game,"player_id":"stable","player":"Player One","stat_key":"rushing_yards",
            "team":"AAA","market":"Rush yards","projection":20,"dk_line":15.5,"recommended_side":"under",
            "kickoff_utc":self.kickoff.isoformat(),
            "forecast_captured_at_utc":(self.kickoff-timedelta(minutes=15)).isoformat(),
            "dk_quote_time":(self.kickoff-timedelta(minutes=12)).isoformat()}
        self.final={"game_id":self.game,"player":"Player One","stat_key":"rushing_yards","actual":0,
                    "source":"ESPN final box score","event_id":"event1"}

    def test_gate_needs_final_and_eligible_observation(self):
        self.assertEqual(pending_games([self.base],[self.final],[],self.now),{self.game})
        self.assertFalse(pending_games([self.base],[],[],self.now))
        self.assertFalse(pending_games([self.base],[self.final],[self.base],self.now))
        late={**self.base,"dk_quote_time":self.now.isoformat()}
        self.assertFalse(pending_games([late],[self.final],[],self.now))
        counts={**self.base,"stat_key":"carries"}
        self.assertEqual(pending_games([counts],[self.final],[],self.now),{self.game})
        self.assertFalse(pending_games([{**self.base,"stat_key":"anytime_td"}],[self.final],[],self.now))

    def test_actual_entry_point_preserves_existing_and_missing(self):
        old={"game_id":"2025_01_AAA_BBB","player_id":"old","stat_key":"rushing_yards","error":1}
        previous={"generated_at_utc":"old","rows":[old],"td_research":{"rows":[{"status":"graded"}]}}
        other={**self.base,"player_id":"other","player":"Same Name"}
        missing={**self.base,"stat_key":"carries"}
        with tempfile.TemporaryDirectory() as tmp:
            original=Path.cwd()
            try:
                os.chdir(tmp); Path("data").mkdir()
                def write(name,doc): Path("data",name).write_text(json.dumps(doc))
                write("player-history.json",{"players":[self.base,other,missing]})
                write("player-final-stats.json",{"rows":[self.final]})
                write("player-results.json",previous)
                write("player-calibration.json",{"generated_at_utc":"unchanged","markets":[]})
                calibration=Path("data/player-calibration.json").read_bytes()
                schedule={"game_id":self.game,"home_team":"BBB","away_team":"AAA","home_score":17,"away_score":10,"week":16,"game_type":"REG"}
                with patch.object(player_results.nfl,"load_schedules",return_value=Mock(to_dicts=lambda:[schedule])), patch.object(player_results.nfl,"load_player_stats",return_value=Mock(to_dicts=lambda:[{"week":16,"team":"AAA","opponent_team":"BBB","player_id":"stable","rushing_yards":0,"carries":None}])):
                    player_results.main(postgame=True)
                    result=json.loads(Path("data/player-results.json").read_text())
                    self.assertEqual(result["rows"][0],old)
                    self.assertEqual(len(result["rows"]),2)
                    self.assertEqual(result["rows"][1]["actual"],0)
                    self.assertEqual(result["rows"][1]["recommendation_result"],"hit")
                    self.assertEqual(result["td_research"],previous["td_research"])
                    self.assertEqual(Path("data/player-calibration.json").read_bytes(),calibration)
                    before=Path("data/player-results.json").read_bytes()
                    player_results.main(postgame=True)
                    self.assertEqual(Path("data/player-results.json").read_bytes(),before)
                    self.assertEqual(Path("data/player-calibration.json").read_bytes(),calibration)
            finally:
                os.chdir(original)

if __name__=="__main__":
    unittest.main()
