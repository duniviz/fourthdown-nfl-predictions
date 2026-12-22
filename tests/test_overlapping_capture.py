"""Regression for overlapping late-afternoon groups; no network or data writes."""
import unittest
from datetime import datetime,timedelta,timezone
from unittest.mock import patch
from live.pregame_capture_guard import pending_lock_games, next_open_capture, target_capture_games
from scripts.pregame_window_wait import capture_plan, follow_up_arms
from live import pregame_cycle as cycle

K1=datetime(2026,12,20,21,5,tzinfo=timezone.utc)
K2=datetime(2026,12,20,21,25,tzinfo=timezone.utc)
NOW=datetime(2026,12,20,20,53,6,tzinfo=timezone.utc)
G1=dict(game_id="early",home="A",away="B",kickoff_utc=K1.isoformat())
G2=dict(game_id="late-a",home="C",away="D",kickoff_utc=K2.isoformat())
G3=dict(game_id="late-b",home="E",away="F",kickoff_utc=K2.isoformat())
GAMES=[G1,G2,G3]


def receipt(g, status="official"):
    k=cycle.observations.dt(g["kickoff_utc"])
    return {**g,"lock_status":status,"forecast_at_utc":(k-timedelta(minutes=80)).isoformat(),
            "captured_at_utc":(k-timedelta(minutes=30)).isoformat()}


def quote(g, at):
    return {**g,"bookmaker":"draftkings","commence_time":g["kickoff_utc"],"total":42.5,
            "total_observed_at_utc":at.isoformat(),"total_last_verified_at_utc":at.isoformat(),
            "provider_timestamp_status":"valid"}


class OverlappingCaptureTests(unittest.TestCase):
    def test_actual_dec20_t32_later_window_not_skipped(self):
        d=capture_plan(GAMES,NOW,[receipt(G1)])
        self.assertEqual(d.action,"run")
        self.assertEqual(d.kickoff,K2)
        self.assertTrue(follow_up_arms(d))
        self.assertEqual(next_open_capture(GAMES,[receipt(G1)],NOW),K2)

    def test_partial_group_remaining_game_still_pending(self):
        t=K2-timedelta(minutes=29)
        saved=[receipt(G1),receipt(G2)]
        self.assertEqual(pending_lock_games(GAMES,saved,t),[G3])
        self.assertEqual(target_capture_games(GAMES,saved,K2,t),[G3])

    def test_completed_group_and_late_cutoff_never_self_dispatch(self):
        t=K2-timedelta(minutes=29)
        done=[receipt(g) for g in GAMES]
        self.assertFalse(target_capture_games(GAMES,done,K2,t))
        self.assertFalse(follow_up_arms(capture_plan(GAMES,t,done)))
        self.assertFalse(target_capture_games(GAMES,[],K2,K2-timedelta(minutes=14)))
        self.assertFalse(target_capture_games(GAMES,[],K2,K2))
        self.assertIsNone(next_open_capture(GAMES,[],K2))
        self.assertFalse(follow_up_arms(capture_plan([],NOW)))

    def test_near_partial_forecast_only_receipt_is_terminal(self):
        t=K2-timedelta(minutes=29)
        self.assertEqual(pending_lock_games([G2],[receipt(G2,"forecast_only")],t),[])

    def test_mismatched_early_future_and_postkick_receipts_never_count(self):
        t=K2-timedelta(minutes=29)
        row=receipt(G2)
        bad=[{**row,"home":"X"},{**row,"lock_status":"early_pregame"},
             {**row,"captured_at_utc":K2.isoformat()},
             {**row,"forecast_at_utc":(K2-timedelta(hours=3)).isoformat()}]
        for r in bad:
            self.assertEqual(pending_lock_games([G2],[r],t),[G2])

    def test_fresh_total_must_cover_every_game_and_exact_market_timestamp(self):
        with patch.object(cycle,"read",return_value={"games":[quote(G2,NOW)]}):
            self.assertFalse(cycle.fresh_dk_totals(GAMES,[K2.isoformat()],NOW))
        with patch.object(cycle,"read",return_value={"games":[quote(G2,NOW),quote(G3,NOW)]}):
            self.assertTrue(cycle.fresh_dk_totals(GAMES,[K2.isoformat()],NOW))
        bad={**quote(G3,NOW),"total_observed_at_utc":(NOW-timedelta(hours=1)).isoformat()}
        with patch.object(cycle,"read",return_value={"games":[quote(G2,NOW),bad]}):
            self.assertFalse(cycle.fresh_dk_totals(GAMES,[K2.isoformat()],NOW))

    def test_writer_waits_for_explicit_second_target_not_earlier_due_group(self):
        stamp=[NOW]; wakes=[]; captured=[]
        def sleep(seconds):
            wakes.append(seconds);stamp[0]+=timedelta(seconds=seconds)
        def checkpoint(games, game_ids=None):
            captured.append((stamp[0],game_ids))
        with patch.object(cycle,"now",side_effect=lambda:stamp[0]),patch.object(cycle,"final_receipts",return_value=[receipt(G1)]),patch.object(cycle,"read",return_value={"slates":[K2.isoformat()],"refreshes":{K2.isoformat():{"game_odds":{"status":"request_completed"},"player_props":{"status":"request_completed"}}}}),patch.object(cycle,"refresh") as refresh,patch.object(cycle.time,"sleep",side_effect=sleep),patch.object(cycle,"checkpoint",side_effect=checkpoint):
            self.assertTrue(cycle.capture_once(GAMES,K2))
        self.assertEqual(wakes,[114.0])
        self.assertEqual(captured,[(K2-timedelta(minutes=30),{"late-a","late-b"})])
        refresh.assert_not_called()

    def test_writer_rechecks_completed_or_late_target_before_any_work(self):
        with patch.object(cycle,"now",return_value=K2-timedelta(minutes=20)),patch.object(cycle,"final_receipts",return_value=[receipt(G2),receipt(G3)]),patch.object(cycle,"refresh") as r,patch.object(cycle,"checkpoint") as c:
            self.assertFalse(cycle.capture_once(GAMES,K2));r.assert_not_called();c.assert_not_called()
        with patch.object(cycle,"now",return_value=K2-timedelta(minutes=10)),patch.object(cycle,"final_receipts",return_value=[]),patch.object(cycle,"refresh") as r,patch.object(cycle,"checkpoint") as c:
            self.assertFalse(cycle.capture_once(GAMES,K2));r.assert_not_called();c.assert_not_called()

    def test_targeted_lock_writer_does_not_revisit_frozen_game(self):
        import json
        from pathlib import Path
        from live import game_official_pregame_locks as locks
        old=receipt(G2,"forecast_only")
        docs={"game-pregame-observations.json":{"records":[{"game_id":"late-a"}]},
              "game-official-pregame-locks.json":{"records":[old]},
              "live-v2.json":{"games":[G2,G3]},"simulations.json":{}}
        def read(p): return json.dumps(docs[p.name])
        with patch.object(Path,"read_text",read),patch.object(Path,"exists",return_value=True),patch.object(Path,"write_text"),patch.object(locks,"save_simulations"),patch.object(locks,"freeze",return_value=[old]) as freeze:
            locks.main((),game_ids={"late-b"})
        args=freeze.call_args.args
        self.assertEqual(args[0]["games"],[G3])
        self.assertEqual(args[1],[])
        self.assertEqual(args[2],[old])

    def test_partial_checkpoint_does_not_block_later_group_or_hide_failure(self):
        error=cycle.IncompletePregameLock("earlier missing total")
        with patch.object(cycle.subprocess,"run"),patch.object(cycle,"read",return_value={"games":GAMES}),patch.object(cycle,"now",return_value=NOW),patch.object(cycle,"final_receipts",return_value=[]),patch.object(cycle,"capture_once",side_effect=[error,True]) as call,patch.dict(cycle.os.environ,{"CAPTURE_TARGET_UTC":K1.isoformat()}):
            with self.assertRaises(cycle.IncompletePregameLock): cycle.main()
        self.assertEqual([args[0][1] for args in call.call_args_list],[K1,K2])

    def test_main_uses_same_writer_for_overlap_once(self):
        with patch.object(cycle.subprocess,"run"),patch.object(cycle,"read",return_value={"games":GAMES}),patch.object(cycle,"now",return_value=NOW),patch.object(cycle,"final_receipts",return_value=[receipt(G1)]),patch.object(cycle,"capture_once",return_value=True) as call,patch.dict(cycle.os.environ,{"CAPTURE_TARGET_UTC":K1.isoformat()}):
            cycle.main()
        self.assertEqual([args[0][1] for args in call.call_args_list],[K1,K2])


if __name__=="__main__":unittest.main()
