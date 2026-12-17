from datetime import timedelta
import unittest

from college import playoff_capture as c


class PlayoffCaptureTests(unittest.TestCase):
    def setUp(self):
        self.target, self.other = list(c.GAMES)[:2]
        self.kick = c.trial.timestamp(c.GAMES[self.target])
        self.now = self.kick - timedelta(minutes=30)
        self.base = {"season": 2026, "records": {self.other: {"sentinel": True}},
                     "legacy_locks": {"old": {"value": 7}}}

    def receipt(self, captured=None, observed=None):
        captured = captured or self.now
        observed = observed or captured
        return {"captured": captured.isoformat(),
                "quote": {"event_id": "provider", "observed": observed.isoformat(),
                          "quoted": (observed - timedelta(seconds=10)).isoformat(), "values": [-1.5]},
                "models": {"regular": [4, 42], "ml": [2, 41]}}

    def staged(self, **markets):
        return {"records": {self.target: {"kickoff": c.GAMES[self.target], "teams": ["252", "84"],
                                           "markets": markets}, self.other: {"should_not_copy": True}}}

    def test_four_approved_windows_only(self):
        for ident, ts in c.GAMES.items():
            kickoff = c.trial.timestamp(ts)
            self.assertEqual(c.due(kickoff - timedelta(minutes=55), {}), ident)
            self.assertEqual(c.due(kickoff - timedelta(minutes=20), {}), ident)
            for minutes in (56, 19, 10, 0, -1):
                self.assertIsNone(c.due(kickoff - timedelta(minutes=minutes), {}))
        self.assertIsNone(c.due(self.now + timedelta(days=365), {}))

    def test_only_target_is_written_and_original_unchanged(self):
        result = c.merge_one(self.base, self.staged(spread=self.receipt()), self.target)
        self.assertEqual(result["records"][self.other], {"sentinel": True})
        self.assertEqual(result["legacy_locks"], self.base["legacy_locks"])
        self.assertEqual(result["records"][self.target]["markets"]["spread"], self.receipt())
        self.assertNotIn(self.target, self.base["records"])

    def test_no_overwrite_but_can_fill_missing_market(self):
        first = c.merge_one(self.base, self.staged(spread=self.receipt()), self.target)
        later = self.receipt(self.now + timedelta(minutes=5))
        second = c.merge_one(first, self.staged(spread=later, total=later), self.target)
        markets = second["records"][self.target]["markets"]
        self.assertEqual(markets["spread"], self.receipt())
        self.assertEqual(markets["total"], later)

    def test_reject_late_early_wrong_game_or_display_only(self):
        for item in (self.receipt(self.kick - timedelta(minutes=9)),
                     self.receipt(observed=self.kick - timedelta(minutes=56))):
            self.assertEqual(c.merge_one(self.base, self.staged(spread=item), self.target), self.base)
        bad = self.staged(spread=self.receipt())
        bad["records"][self.target]["kickoff"] = c.GAMES[self.other]
        self.assertEqual(c.merge_one(self.base, bad, self.target), self.base)
        display = self.staged()
        display["records"][self.target]["display_lines"] = {"display_only": True}
        self.assertEqual(c.merge_one(self.base, display, self.target), self.base)

    def test_skip_complete_game(self):
        records = {self.target: {"kickoff": c.GAMES[self.target],
                                 "markets": {market: {} for market in c.trial.FIELDS}}}
        self.assertIsNone(c.due(self.now, records))


if __name__ == "__main__":
    unittest.main()
