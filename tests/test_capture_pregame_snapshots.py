import datetime, importlib.util, pathlib, unittest
spec=importlib.util.spec_from_file_location("capture",pathlib.Path(__file__).resolve().parents[1]/"scripts"/"capture_pregame_snapshots.py")
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
UTC=datetime.timezone.utc
def date(h):return datetime.datetime(2026,11,1,h,tzinfo=UTC)
class CaptureTests(unittest.TestCase):
 def setUp(self):
  self.p={"game_id":"game","player_id":"123","player":"Example","team":"GB","opponent":"CHI","market_key":"player_rushing_yards","projection":82,"generated_at_utc":date(16).isoformat()}
  self.q={"game_id":"game","player_id":"123","market_key":"player_rushing_yards","line":75.5,"captured_at":date(16).isoformat()}
  self.games={("GB","CHI"):date(18)}
 def test_latest_pregame(self):
  rows=m.capture([], [self.p], [self.q],self.games,date(17))
  self.assertEqual((rows[0]["projection"],rows[0]["dk_line"]),(82,75.5))
 def test_no_post_kickoff_capture(self):
  self.assertEqual(m.capture([], [self.p],[self.q],self.games,date(19)),[])
 def test_no_post_kickoff_source(self):
  p=dict(self.p,generated_at_utc=date(19).isoformat())
  self.assertEqual(m.capture([], [p],[self.q],self.games,date(17)),[])
 def test_missing_line_is_not_fabricated(self):
  self.assertIsNone(m.capture([],[self.p],[],self.games,date(17))[0]["dk_line"])
 def test_existing_snapshot_preserved_after_kickoff(self):
  old=m.capture([],[self.p],[self.q],self.games,date(17))
  self.assertEqual(m.capture(old,[self.p],[],self.games,date(19)),old)
 def test_newer_quote_updates_without_new_projection(self):
  old=m.capture([],[self.p],[self.q],self.games,date(17))
  later=dict(self.q,line=79.5,captured_at=date(17).isoformat())
  updated=m.capture(old,[self.p],[later],self.games,date(17))
  self.assertEqual(updated[0]["projection"],82)
  self.assertEqual(updated[0]["dk_line"],79.5)
 def test_stale_quote_does_not_replace_newer(self):
  newer=dict(self.q,line=79.5,captured_at=date(17).isoformat())
  old=m.capture([],[self.p],[newer],self.games,date(17))
  updated=m.capture(old,[self.p],[self.q],self.games,date(17))
  self.assertEqual(updated[0]["dk_line"],79.5)
 def test_unchanged_provider_line_freezes_latest_verification_and_original_update(self):
  checked={**self.q,"bookmaker":"draftkings","last_update":date(12).isoformat(),
           "observed_at_utc":date(17).isoformat()}
  row=m.capture([],[self.p],[checked],self.games,date(17))[0]
  self.assertEqual(row["dk_line"],75.5)
  self.assertEqual(row["dk_captured_at"],date(17).isoformat())
  self.assertEqual(row["dk_provider_updated_at_utc"],date(12).isoformat())
if __name__=="__main__":unittest.main()

class CountEvidenceTests(unittest.TestCase):
 def test_capture_keeps_a_committed_pick_for_unchanged_republish(self):
  from tools.count_prop_lineage import count_row_hash
  source={"game_id":"g","player_id":"p","player":"Player","market_key":"player_receptions","projection":4}
  digest=count_row_hash(source)
  quote={**source,"line":3.5,"captured_at":"2026-12-03T23:45:00Z"}
  now=m.dt("2026-12-04T00:45:00Z")
  kickoff=m.dt("2026-12-04T01:15:00Z")
  p={**source,"generated_at_utc":"2026-12-03T23:25:00Z","count_source_sha256":digest}
  batch={"game_id":"g","player_id":"p","market":"player_receptions","kickoff_utc":kickoff.isoformat(),
         "source_forecast_at_utc":"2026-12-03T23:00:00Z","generated_at_utc":"2026-12-03T23:20:00Z",
         "published_at_utc":"2026-12-03T23:21:00Z","source_commit":"a"*40,
         "count_source_sha256":digest,"selected":{"model":"ridge","samples":11},
         "predictions":{"ridge":3.2}}
  frozen=m.capture([], [p], [quote], {"g":kickoff}, now, count_batches=[batch])
  self.assertEqual(frozen[0]["count_ml_card_evidence"],batch)
  self.assertEqual(frozen[0]["dk_line"],3.5)
  self.assertEqual(m.capture(frozen,[p],[quote],{"g":kickoff},kickoff,count_batches=[batch]),frozen)
  bad={**batch,"published_at_utc":"2026-12-04T00:46:00Z"}
  self.assertNotIn("count_ml_card_evidence",m.capture([], [p], [quote], {"g":kickoff}, now,count_batches=[bad])[0])
  changed={**p,"projection":4.1,"count_source_sha256":count_row_hash({**source,"projection":4.1})}
  self.assertNotIn("count_ml_card_evidence",m.capture([], [changed], [quote], {"g":kickoff}, now,count_batches=[batch])[0])
