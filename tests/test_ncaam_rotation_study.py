import unittest

import numpy as np
import pandas as pd

from tools.ncaam_rotation_study import (
    BASE, CONTEXT, COLUMNS, STATS, build_rows, prior_features,
)


class RotationStudyTest(unittest.TestCase):
    def test_prior_absence_uses_old_rotation_and_excludes_own_minutes(self):
        prior = np.ones((10, 3, 6))
        prior[:, :, 0] = 25
        prior[-1, 0, :] = 0
        prior[-2, 0, :] = 0
        eligible, features, _, _, _ = prior_features(prior)
        abs1, abs2 = CONTEXT.index("abs1"), CONTEXT.index("abs2")
        self.assertTrue(eligible.all())
        self.assertEqual(features[0, abs1], 0)
        self.assertEqual(features[1, abs1], 25)
        self.assertEqual(features[2, abs2], 25)

    def test_new_player_has_no_prior_eligibility(self):
        prior = np.ones((10, 3, 6))
        prior[:, :, 0] = 25
        prior[:, 2, :] = 0
        eligible, features, _, _, _ = prior_features(prior)
        self.assertFalse(eligible[2])
        self.assertTrue(eligible[:2].all())
        self.assertNotIn("oracle", CONTEXT)
        self.assertNotIn("oracle", BASE)
        self.assertTrue(np.isfinite(features).all())

    def test_current_and_future_data_do_not_change_eligible_features(self):
        rows = []
        for j in range(13):
            for k in range(8):
                rows.append([100+j, 1, k+1, f"2025-01-{j+1:02}",
                             25, 10+k, 3, 2, 7, 2, 80, 70, 2])
        data = pd.DataFrame(rows, columns=COLUMNS)
        original, _ = build_rows(2025, data)
        changed = data.copy()
        changed["minutes"] = changed.minutes.astype(float)
        mask = changed.game_id.eq(110) & changed.athlete_id.eq(1)
        changed.loc[mask, STATS] = 0
        changed.loc[changed.game_id.eq(110) & changed.athlete_id.isin([2, 3]), "minutes"] += 12.5
        changed.loc[changed.game_id.eq(112), "points"] += 10
        replay, _ = build_rows(2025, changed)
        old = original[original.game.eq(110)].sort_values("player").reset_index(drop=True)
        new = replay[replay.game.eq(110)].sort_values("player").reset_index(drop=True)
        self.assertEqual(len(old), 8)
        pd.testing.assert_frame_equal(old[CONTEXT], new[CONTEXT])
        self.assertNotEqual(old.loc[0, "minutes"], new.loc[0, "minutes"])
        self.assertGreater(new.loc[1, "oracle"], old.loc[1, "oracle"])

    def test_short_history_fails_closed(self):
        with self.assertRaises(ValueError):
            prior_features(np.zeros((9, 3, 6)))


if __name__ == "__main__":
    unittest.main()
