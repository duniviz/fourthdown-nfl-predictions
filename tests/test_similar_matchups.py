import copy
import datetime as dt
import unittest
from scripts.build_similar_matchups import build

def fixture():
    games=[]; teams=[]; players=[]
    # Four interleaved teams, consistent pregame profiles, one future week.
    for w in range(1,11):
        for a,h in (("AAA","BBB"),("CCC","DDD")) if w%2 else (("AAA","DDD"),("CCC","BBB")):
            game=f"2026_{w:02d}_{a}_{h}"
            day=(dt.date(2026,9,1)+dt.timedelta(days=7*w)).isoformat()
            games.append(dict(season="2026",game_type="REG",week=str(w),game_id=game,gameday=day,gametime="13:00",
                              home_team=h,away_team=a,home_score="24" if w<10 else "",away_score="20" if w<10 else ""))
            for t,o in ((h,a),(a,h)):
                common=dict(season="2026",season_type="REG",week=str(w),game_id=game,team=t,opponent_team=o)
                teams.append(dict(common,passing_epa="5",rushing_epa="4",attempts="30",sacks_suffered="2",carries="25"))
                for pos,n in (("RB",1),("WR",2),("QB",3)):
                    players.append(dict(common,player_id=t+str(n),player_display_name=t+pos,position=pos,
                                        passing_yards="200",completions="20",attempts="30",rushing_yards="80",carries="15",
                                        receiving_yards=str(w*10),targets="8",receptions="4"))
    return games,teams,players

class SimilarTests(unittest.TestCase):
    def test_target_week_never_enters_context(self):
        schedule,teams,players=fixture()
        now=dt.datetime(2026,11,9,12,tzinfo=dt.timezone.utc)
        first=build(schedule,teams,players,2026,now)
        target=next(x for x in first.values() if x["home"]=="DDD")
        self.assertIn("DDD",target["teams"])
        self.assertTrue(target["players"])
        self.assertTrue(all(e["week"]<target["week"] for v in target["teams"].values() for e in v["examples"]))
        for p in target["players"].values():
            for m in p["markets"].values():
                for key in ("similar_players","similar_defenses"):
                    if m[key]:self.assertTrue(all(e["week"]<target["week"] for e in m[key]["examples"]))
        # Alter all target-week stats; final score still unavailable, report unchanged.
        for r in players:
            if r["week"]=="10":r["receiving_yards"]="99999"
        self.assertEqual(first,build(schedule,teams,players,2026,now))
    def test_insufficient_samples_omitted(self):
        schedule,teams,players=fixture()
        now=dt.datetime(2026,9,17,12,tzinfo=dt.timezone.utc)
        report=build(schedule,teams,players,2026,now)
        self.assertTrue(report)
        self.assertTrue(all(not r["teams"] and not r["players"] for r in report.values()))
    def test_missing_team_metrics_do_not_become_zero(self):
        schedule,teams,players=fixture()
        for r in teams:r["passing_epa"]=""
        now=dt.datetime(2026,11,9,12,tzinfo=dt.timezone.utc)
        report=build(schedule,teams,players,2026,now)
        self.assertTrue(report)
        self.assertTrue(all(not r["teams"] and not r["players"] for r in report.values()))
if __name__=="__main__":unittest.main()
