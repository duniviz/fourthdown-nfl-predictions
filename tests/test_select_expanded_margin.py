import copy
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

from research.select_expanded_margin import EFFICIENCY, apply, publish_existing, valid_selection
from tools.weekly_card_comparison import batch_value

BASE = "2026-12-22T16:00:00+00:00"
RECORDED = "2026-12-22T16:05:00+00:00"
GENERATED = "2026-12-22T16:06:00+00:00"
NOW = dt.datetime.fromisoformat("2026-12-22T16:08:00+00:00")
KICK = "2026-12-25T01:15:00+00:00"
GID = "2026_16_HOU_PHI"
GAME = dict(game_id=GID, home="PHI", away="HOU", kickoff_utc=KICK)
LIVE = dict(season=2026, week=16, generated_at_utc=BASE, games=[GAME])
PREVIEW = dict(schema_version=1, status="verified_future_slate", target_season=2026, target_week=16,
    generated_at_utc=GENERATED, source_forecast_at_utc=BASE, source_commit="a"*40,
    model=EFFICIENCY, minimum_lead_minutes=30, games=[dict(GAME, projected_margin_home=-7.2,
    forecast_at_utc=RECORDED, pbp_prior_coverage=.9, training_rows=800, latest_pbp_game_ids=["h","a"])])
MARGIN = dict(game_id=GID, player_id="GAME", market="game_margin_home", kickoff_utc=KICK,
    generated_at_utc=BASE, source_forecast_at_utc=BASE, model_version="same-refresh-v1",
    predictions={"current":2.0,"ridge":3.0}, selected={"model":"ridge","samples":15})
TOTAL = dict(MARGIN, market="game_total", predictions={"current":44.0,"ridge":45.0})
PROP = dict(MARGIN, player_id="p", market="receiving_yards")
ROWS = [MARGIN,TOTAL,PROP]


class ExpandedSelectionTests(unittest.TestCase):
    def test_single_margin_replaces_selection_and_grades(self):
        rows=apply(ROWS,LIVE,PREVIEW,[],NOW)
        self.assertEqual(rows[1:],ROWS[1:])
        self.assertEqual(rows[0]["selected"]["model"],EFFICIENCY)
        self.assertEqual(rows[0]["prior_selected"],MARGIN["selected"])
        self.assertEqual(rows[0]["predictions"][EFFICIENCY],-7.2)
        self.assertTrue(valid_selection(rows[0]))
        self.assertEqual(batch_value(rows[0],2.0,dt.datetime.fromisoformat(BASE),
              NOW,dt.datetime.fromisoformat(KICK)),(-7.2,"Expanded efficiency ridge"))
        self.assertEqual(MARGIN["selected"]["model"],"ridge")

    def test_reject_lock_missing_total_wrong_slate_and_late_preview(self):
        self.assertEqual(apply(ROWS,LIVE,PREVIEW,[{"game_id":GID}],NOW),ROWS)
        self.assertEqual(apply(ROWS,LIVE,PREVIEW,None,NOW),ROWS)
        self.assertEqual(apply([MARGIN],LIVE,PREVIEW,[],NOW),[MARGIN])
        self.assertEqual(apply(ROWS,LIVE,dict(PREVIEW,target_week=15),[],NOW),ROWS)
        self.assertEqual(apply(ROWS,LIVE,PREVIEW,[],dt.datetime.fromisoformat(KICK)-dt.timedelta(minutes=14)),ROWS)
        bad=copy.deepcopy(PREVIEW);bad["games"][0]["projected_margin_home"]=99
        self.assertEqual(apply(ROWS,LIVE,bad,[],NOW),ROWS)
        bad=copy.deepcopy(PREVIEW);bad["games"][0]["latest_pbp_game_ids"]=[]
        self.assertEqual(apply(ROWS,LIVE,bad,[],NOW),ROWS)

    def test_fresh_prelock_refresh_can_reuse_an_already_generated_margin(self):
        near = dt.datetime.fromisoformat(KICK)-dt.timedelta(minutes=20)
        # Use a fresh receipt from the same morning, formed beyond T-30.
        live = dict(LIVE, generated_at_utc=(near-dt.timedelta(hours=1)).isoformat())
        preview = dict(PREVIEW, source_forecast_at_utc=live["generated_at_utc"],
                       generated_at_utc=(near-dt.timedelta(minutes=20)).isoformat(),
                       games=[dict(PREVIEW["games"][0],forecast_at_utc=(near-dt.timedelta(minutes=21)).isoformat())])
        rows=[dict(MARGIN, source_forecast_at_utc=live["generated_at_utc"]),
              dict(TOTAL, source_forecast_at_utc=live["generated_at_utc"])]
        self.assertTrue(valid_selection(apply(rows,live,preview,[],near)[0]))
        preview["generated_at_utc"]=(near-dt.timedelta(minutes=1)).isoformat()
        self.assertEqual(apply(rows,live,preview,[],near),rows)

    def test_archives_old_and_new_without_touching_other_rows(self):
        with tempfile.TemporaryDirectory() as home:
            root=Path(home)
            docs={"live-v2.json":LIVE, "nfl-expanded-ml-margin.json":PREVIEW,
                  "game-official-pregame-locks.json":{"records":[]},
                  "ml-card-rotation.json":{"season":2026,"week":16,"forecast_generated_at_utc":BASE,
                    "generated_at_utc":BASE,"candidates":ROWS},
                  "ml-card-batches.json":{"rows":ROWS},
                  "ml-card-batch-history.json":{"rows":[MARGIN]}}
            for name,obj in docs.items():(root/name).write_text(json.dumps(obj))
            self.assertEqual(publish_existing(root,NOW),1)
            rotation=json.loads((root/"ml-card-rotation.json").read_text())
            batch=json.loads((root/"ml-card-batches.json").read_text())
            history=json.loads((root/"ml-card-batch-history.json").read_text())
            self.assertEqual(rotation["candidates"],batch["rows"])
            self.assertEqual(batch["rows"][1:],ROWS[1:])
            self.assertIn(MARGIN,history["rows"]);self.assertIn(batch["rows"][0],history["rows"])
            self.assertEqual(json.loads((root/"live-v2.json").read_text()),LIVE)
            self.assertEqual(json.loads((root/"game-official-pregame-locks.json").read_text()),{"records":[]})

    def test_tampered_source_does_not_grade(self):
        row=apply(ROWS,LIVE,PREVIEW,[],NOW)[0]
        row["expanded_margin_source"]["projected_margin_home"]=100
        self.assertFalse(valid_selection(row))
        self.assertIsNone(batch_value(row,2.0,dt.datetime.fromisoformat(BASE),NOW,dt.datetime.fromisoformat(KICK)))
