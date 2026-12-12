import copy
import unittest
from datetime import datetime, timedelta, timezone

from live.generate import epa_rating, forecast
from live.publish_regular_margin import apply, VERSION

UTC=timezone.utc
NOW=datetime(2026,12,12,19,20,tzinfo=UTC)
KICK=NOW+timedelta(hours=20)


def row(gid, kickoff=KICK, active=False):
    return {"game_id":gid,"home":"NE","away":"BUF","kickoff_utc":kickoff.isoformat(),
            "_regular_epa_margin_delta":4,"projected_margin_home":-3,"projected_total":45,
            "projected_home_score":21,"projected_away_score":24,"predicted_winner":"BUF",
            "game_ml_shadow":{"markets":{"game_margin_home":{"candidate":-4.0,"active":active}}},
            "injury_adjustments":{"NE":{"points":-1}}}


class RegularMarginTests(unittest.TestCase):
    def test_candidate_has_expected_recency_and_staged_not_live(self):
        games=[];epa=[]
        for w in range(1,8):
            day=f"2026-11-{w+1:02d}"
            past=dict(game_id=str(w),season=2026,week=w,game_type="REG",gameday=day,
                      gametime="13:00",home_team="NE",away_team="BUF",home_score=20,away_score=17)
            games.append(past)
            a,b,c,d=.02*w,-.03*w,-.02*w,.04*w
            epa.extend([dict(season=2026,week=w,team="NE",offense_epa=a,defense_epa=b),
                        dict(season=2026,week=w,team="BUF",offense_epa=c,defense_epa=d)])
        games.append(dict(game_id="next",season=2026,week=8,game_type="REG",gameday="2026-12-13",
                          gametime="13:00",home_team="NE",away_team="BUF"))
        g=forecast(games,epa,now=NOW)["games"][0]
        from live.generate import epa_rating
        def core(half, off, de):
            h=[];a=[]
            for w in range(1,8):
                ho,hd,_=epa_rating(h,w,half);ao,ad,_=epa_rating(a,w,half)
                h.append((w,.02*w-.5*ad,-.03*w-.5*ao))
                a.append((w,-.02*w-.5*hd,.04*w-.5*ho))
            ho,hd,_=epa_rating(h,8,half);ao,ad,_=epa_rating(a,8,half)
            return 1.5+45*(off*(ho-ao)+de*(ad-hd))
        self.assertAlmostEqual(g["_regular_epa_margin_delta"],core(8,1.4,.8)-core(4,1,1),places=7)
        self.assertAlmostEqual(g["projected_margin_home"],core(4,1,1),places=2)

    def test_changes_unlocked_regular_only_and_is_idempotent(self):
        data={"generated_at_utc":NOW.isoformat(),"games":[row("ok"),row("locked"),row("ml",active=True),
                                                           row("near",NOW+timedelta(minutes=5)),row("past",NOW)]}
        first={**row("ok"),"published_at_utc":NOW.isoformat()}
        old={**row("old"),"published_at_utc":(NOW-timedelta(days=1)).isoformat()}
        history={"games":[first,old]}
        old_copy=copy.deepcopy(old); ml=copy.deepcopy(data["games"][0]["game_ml_shadow"])
        locks=[{"game_id":"locked","lock_status":"official"}]; before=copy.deepcopy(locks)
        self.assertEqual(apply(data,history,locks,NOW),1)
        g,*unchanged=data["games"]
        self.assertEqual((g["projected_margin_home"],g["projected_total"],g["predicted_winner"]),(1,45,"NE"))
        self.assertEqual((g["projected_home_score"],g["projected_away_score"]),(23,22))
        self.assertEqual(g["game_ml_shadow"],ml)
        self.assertEqual(g["regular_margin_weighting"]["version"],VERSION)
        self.assertEqual(first["projected_margin_home"],1)
        self.assertEqual(old,old_copy)
        self.assertEqual(locks,before)
        self.assertTrue(all(r["projected_margin_home"]==-3 for r in unchanged))
        self.assertEqual(apply(data,history,locks,NOW),0)
        self.assertEqual(g["projected_margin_home"],1)

    def test_early_lock_does_not_block_future_finalization_and_rollback(self):
        data={"generated_at_utc":NOW.isoformat(),"games":[row("game")]}
        hist={"games":[]}
        lock=[{"game_id":"game","lock_status":"early_pregame"}]
        backup=copy.deepcopy(data)
        self.assertEqual(apply(data,hist,lock,NOW,enabled=False),0)
        self.assertEqual(data["games"][0]["projected_margin_home"],-3)
        self.assertNotIn("_regular_epa_margin_delta",data["games"][0])
        self.assertEqual(apply(backup,hist,lock,NOW),1)
