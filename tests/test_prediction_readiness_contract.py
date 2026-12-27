import copy
import json
import tempfile
import unittest
from pathlib import Path

from live.validate_published import validate_game_simulations
from tools.check_production_generator import COMMANDS, WORKFLOW, inspect
from tools.validate_prediction_refresh import report


def fixtures():
    f={"generated_at_utc":"2026-12-27T15:00:00Z","season":2026,"week":16,
       "games":[{"game_id":"2026_16_JAX_DAL","home":"DAL","away":"JAX",
                 "kickoff_utc":"2026-12-28T01:20:00Z","projected_home_score":23.5,"projected_away_score":26.1}]}
    s={"forecast_generated_at_utc":"2026-12-27T15:00:00+00:00","generated_at_utc":"2026-12-27T15:01:00Z","simulations":10000,
       "games":[{"game_id":"2026_16_JAX_DAL","home":"DAL","away":"JAX","kickoff_utc":"2026-12-28T01:20:00+00:00",
                 "forecast_points":[23.5,26.1],"simulations":10000,"raw_counts":{"winner":{"home":4500,"away":5200,"push":300}}}],
       "players":[{"game_id":"2026_16_JAX_DAL","player_id":"p","stat_key":"passing_yards","mean_projection":222.0}]}
    p={"season":2026,"week":16,"players":[{"game_id":"2026_16_JAX_DAL","player_id":"p","stat_key":"passing_yards","projection":222.0}]}
    return f,s,p


class PredictionReadiness(unittest.TestCase):
    def test_missing_quote_not_failure(self):
        f,s,_=fixtures()
        self.assertEqual(validate_game_simulations(f,s),1)
        s["games"][0]["dk_total"]=45.5
        with self.assertRaisesRegex(ValueError,"Invalid total"):
            validate_game_simulations(f,s)

    def test_reject_stale_or_wrong_team_or_corrupt_counts(self):
        f,s,_=fixtures()
        for field,value in (("forecast_points",[23,26]),("home","KC"),
                            ("kickoff_utc","2026-12-28T02:20:00Z"),
                            ("raw_counts",{"winner":{"home":4500,"away":5200,"push":299}}),
                            ("raw_counts",{"winner":{"home":True,"away":9999,"push":0}})):
            with self.subTest(field=field,value=value):
                q=copy.deepcopy(s);q["games"][0][field]=value
                with self.assertRaises(ValueError):
                    validate_game_simulations(f,q)
        for q in ({**s,"forecast_generated_at_utc":"2026-12-26T15:00:00Z"},
                  {**s,"generated_at_utc":"2026-12-26T15:00:00Z"},
                  {**s,"games":[*s["games"],*s["games"]]},
                  {**s,"games":[]}):
            with self.assertRaises(ValueError):
                validate_game_simulations(f,q)

    def test_real_entry_points_and_order_required(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            for name,_ in COMMANDS:
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text("# fixture")
            path=root/WORKFLOW;path.parent.mkdir(parents=True)
            lines="on:\n  schedule:\n    - cron: '8,38 * * * *'\n"+ "\n".join("      run: "+cmd for _,cmd in COMMANDS)
            path.write_text(lines)
            self.assertTrue(inspect(root)["automatic_forecast_refresh_configured"])
            path.write_text(lines.replace("run: python -m live.validate_published","# python -m live.validate_published"))
            self.assertFalse(inspect(root)["automatic_forecast_refresh_configured"])
            path.write_text(lines)
            (root/"live/generate.py").unlink()
            self.assertFalse(inspect(root)["production_generator_connected"])

    def test_readiness_reflects_actual_feed_not_legacy_placeholder(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            for name,_ in COMMANDS:
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text("# fixture")
            path=root/WORKFLOW;path.parent.mkdir(parents=True)
            path.write_text("on:\n  schedule:\n    - cron: '8,38 * * * *'\n"+"\n".join("      run: "+cmd for _,cmd in COMMANDS))
            (root/"data").mkdir()
            for name,data in zip(("live-v2.json","simulations.json","player-research.json"),fixtures()):
                (root/"data"/name).write_text(json.dumps(data))
            self.assertTrue(report(root)["published_feeds_coherent"])
            (root/"data/simulations.json").write_text("{}")
            self.assertFalse(report(root)["published_feeds_coherent"])


if __name__ == "__main__":
    unittest.main()
