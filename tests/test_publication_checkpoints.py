"""Offline publication checkpoint regression tests."""
import unittest
from datetime import datetime,timedelta,timezone
from scripts.publication_checkpoints import inspect

NOW=datetime(2026,12,22,21,0,tzinfo=timezone.utc) # Tuesday 3pm CT
KICK=datetime(2026,12,25,1,15,tzinfo=timezone.utc)
OLD=datetime(2026,12,21,1,20,tzinfo=timezone.utc)
def fixture():
    stamp=NOW.isoformat()
    gid="2026_15_NE_KC"
    pred=(OLD-timedelta(hours=1)).isoformat()
    forecast=[dict(game_id=gid,player_id="p",stat_key="passing_yards",model=m,
                   projection=200,kickoff_utc=OLD.isoformat(),predicted_at_utc=pred)
              for m in ("live","challenger")]
    return {
        "schedule":{"updated_at_utc":stamp,"events":[{"date":KICK.isoformat(),"season":{"year":2026,"type":2},"week":{"number":16}}]},
        "weekly":{"generated_at_utc":"2026-12-08T23:16:00Z","week_tested":"2026_week_13"},
        "games":{"rows":[{"game_id":gid,"kickoff_utc":OLD.isoformat(),"home_score":23,"away_score":20}]},
        "players":{"rows":[{"game_id":gid,"player_id":"p","stat_key":"passing_yards","actual":225}]},
        "forecasts":{"rows":forecast},
        "desk":{"season":2026,"week":15,"generated_at_utc":stamp,"status":"research_only_not_betting_recommendations","comparisons":[{"dk_line":None}]},
        "dk_games":{"bookmaker":"draftkings","snapshot_date_utc":stamp},
        "dk_players":{"bookmaker":"draftkings","generated_at_utc":stamp},
    }

def statuses(data, now=NOW):
    return {r["check"]:r["status"] for r in inspect(data,now)}

class PublicationCheckpointTests(unittest.TestCase):
    def test_stale_weekly_and_desk_despite_eligible_pairs(self):
        s=statuses(fixture())
        self.assertEqual(s["weekly_learning"],"stale_publication")
        self.assertEqual(s["research_desk"],"stale_publication")

    def test_early_tuesday_is_pending(self):
        f=fixture()
        now=NOW-timedelta(hours=4)
        f["schedule"]["updated_at_utc"]=now.isoformat()
        s=statuses(f,now)
        self.assertEqual(s["weekly_learning"],"pending")
        self.assertEqual(s["research_desk"],"pending")

    def test_current_proof_and_no_dk_line_not_failure(self):
        f=fixture()
        f["weekly"]={"week_tested":"2026_week_15","generated_at_utc":NOW.isoformat(),
                     "matched_player_game_markets":1,"completed_games_tested":1,
                     "frozen_forecasts_only":True,"post_kickoff_forecasts_excluded":True,
                     "verified_player_results_source":"data/player-results.json",
                     "verified_game_results_source":"data/game-official-results.json",
                     "forecast_archive_source":"data/weekly-shadow-forecasts.json",
                     "paired_challenger_comparisons":[{"matched_observations":1}]}
        f["desk"]["week"]=16
        s=statuses(f)
        self.assertEqual(s["weekly_learning"],"current")
        self.assertEqual(s["research_desk"],"current")
        f['weekly_sha256']='a'*64
        f['weekly_receipt']={'schema_version':1,'season':2026,'week':15,
            'workflow_run_id':'123','evaluation_run_id':'124','completed_at_utc':NOW.isoformat(),
            'proof_generated_at_utc':NOW.isoformat(),'proof_sha256':'a'*64}
        self.assertEqual(statuses(f)['weekly_cycle_receipt'],'current')
        f['weekly_receipt']['proof_sha256']='b'*64
        self.assertEqual(statuses(f)['weekly_cycle_receipt'],'stale_publication')

    def test_empty_or_postkickoff_data_unavailable_not_stale(self):
        f=fixture()
        f["forecasts"]["rows"]=[] 
        self.assertEqual(statuses(f)["weekly_learning"],"unavailable_evidence")
        f=fixture()
        for r in f["forecasts"]["rows"]:r["predicted_at_utc"]=NOW.isoformat()
        self.assertEqual(statuses(f)["weekly_learning"],"unavailable_evidence")

    def test_offseason_and_stale_schedule(self):
        f=fixture();f["schedule"]["events"]=[]
        self.assertEqual(statuses(f),{"secondary_checkpoints":"not_due"})
        f=fixture();f["schedule"]["events"][0]["date"]=(NOW+timedelta(days=30)).isoformat()
        self.assertEqual(statuses(f),{"secondary_checkpoints":"not_due"})
        f=fixture();f["schedule"]["updated_at_utc"]=(NOW-timedelta(days=3)).isoformat()
        self.assertEqual(statuses(f),{"secondary_checkpoints":"not_due"})

    def test_opening_week_and_postseason(self):
        f=fixture();f["schedule"]["events"][0]["week"]["number"]=1
        self.assertEqual(statuses(f)["weekly_learning"],"not_due")
        f["schedule"]["events"][0]["season"]["type"]=3
        self.assertEqual(statuses(f),{"secondary_checkpoints":"not_due"})

    def test_daily_deadline_and_no_line_is_unverified(self):
        f=fixture(); now=NOW+timedelta(hours=5) # Tuesday 8pm CT
        self.assertEqual(statuses(f,now)["daily_dk_publication"],"current")
        f["dk_players"]["generated_at_utc"]=(NOW-timedelta(days=1)).isoformat()
        self.assertEqual(statuses(f,now)["daily_dk_publication"],"unverified_publication")
        f["schedule"]["events"].append({"date":(now+timedelta(hours=1)).isoformat(),
               "season":{"year":2026,"type":2},"week":{"number":16}})
        self.assertEqual(statuses(f,now)["daily_dk_publication"],"not_due")

if __name__ == "__main__":
    unittest.main()
