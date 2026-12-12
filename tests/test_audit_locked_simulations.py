import unittest
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from tools import audit_locked_simulations as audit


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.k = datetime(2026, 12, 12, 19, tzinfo=timezone.utc)
        self.obs = (self.k - timedelta(minutes=35)).isoformat()
        self.cap = (self.k - timedelta(minutes=34)).isoformat()
        self.lock = {"captured": self.cap, "quote": {"event_id": "a", "observed": self.obs,
                     "quoted": self.obs, "values": [-3.0]}}

    def test_requires_valid_lock_and_quote(self):
        self.assertTrue(audit.college_receipt("spread", self.lock, self.k))
        for value in [self.k.isoformat(), (self.k-timedelta(hours=4)).isoformat(), "garbage"]:
            changed = deepcopy(self.lock)
            changed["quote"]["quoted"] = value
            self.assertFalse(audit.college_receipt("spread", changed, self.k))
        self.lock["captured"] = (self.k-timedelta(minutes=9)).isoformat()
        self.assertFalse(audit.college_receipt("spread", self.lock, self.k))

    def test_preserves_push_as_separate_outcome(self):
        self.assertEqual(audit.outcome("spread", -3, [74,71]), "push")
        self.assertEqual(audit.outcome("total", 145, [74,71]), "push")
        r = audit.summarize([("regular","spread",{"home":7200,"away":2000,"push":800},"push")])
        t = r["regular"]["spread"]
        self.assertEqual((t["n"],t["pushes"],t["buckets"][0]["actual_hits"]), (1,1,0))
        self.assertEqual(r["ml"]["spread"], {"n":0})

    def test_nfl_only_matching_timely_evidence(self):
        forecast = (self.k-timedelta(minutes=75)).isoformat()
        fixture = {"game_id":"G","home":"LA","away":"NE","kickoff_utc":self.k.isoformat(),
                   "lock_status":"official","source":"DraftKings",
                   "forecast_at_utc":forecast,"captured_at_utc":self.cap,
                   "projected_home_score":22.4,"projected_away_score":18.2,
                   "dk_home_spread":-3.5,"dk_home_spread_updated_at_utc":self.obs,
                   "dk_home_spread_observed_at_utc":self.obs}
        ev = {"game_id":"G","market":"game_total","selected":{"model":"a"},"predictions":{"a":40.6},
              "source_forecast_at_utc":forecast,"generated_at_utc":self.obs,
              "published_at_utc":self.obs,"kickoff_utc":fixture["kickoff_utc"],"source_commit":"abc"}
        fixture["game_ml_card_evidence"] = {"game_total":ev}
        result = {"game_id":"G","home":"LAR","away":"NE","kickoff_utc":self.k.isoformat(),
                  "home_score":24,"away_score":17,"dk_home_spread":-3.5}
        with patch.object(audit, "simulate_games", return_value=[{}]):
            p, final = audit.nfl_input(fixture,result)
            self.assertEqual((final, p["line"],p["candidates"]),
                             ([24,17],{"home_spread":-3.5},{"game_total":{"candidate":40.6}}))
            ev["published_at_utc"] = self.k.isoformat()
            result["dk_home_spread"] = -4
            p,_ = audit.nfl_input(fixture,result)
            self.assertFalse(p["line"] or p["candidates"])
            result["home"] = "NYJ"
            self.assertIsNone(audit.nfl_input(fixture,result))
