import unittest
from unittest.mock import patch

from replay_player_yards import evaluate, start


class PlayerTrainingHistory(unittest.TestCase):
    def test_windows_are_relative_to_the_target(self):
        self.assertEqual(start("last-5", 2026), 2021)
        self.assertEqual(start("last-10", 2026), 2016)
        self.assertEqual(start("all-1999", 2026), 1999)

    def test_no_target_or_future_label_in_training_and_cap_applies(self):
        rows = [{"season": 2025, "week": w, "player_id": str(w), "market": "passing_yards",
                 "new": 100, "actual": a} for w,a in [(2,25),(3,125),(4,125)]]
        seen = []
        def fit(training):
            seen.append(tuple(r["week"] for r in training))
            if not training:
                return {}
            return {"passing_yards": {"trained_season": 2025, "trained_week": training[-1]["week"],
                                      "coefficients": (2,0), "intercept": 0., "training_rows": len(training)}}
        with patch("replay_player_yards.train", side_effect=fit):
            result = evaluate(rows)
        self.assertEqual(seen, [()]*4+[(2,)]*4+[(2,3)]*4)
        self.assertEqual(result["2025"]["passing_yards"]["all-1999"]["n"], 2)
        self.assertEqual(result["2025"]["passing_yards"]["all-1999"]["mae"], 0)
