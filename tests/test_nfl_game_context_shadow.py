import datetime as dt
import unittest
from research import nfl_game_context_shadow as m

def fixture():
    schedule=[]
    plays=[]
    for season in (2024,2025,2026):
        for week in range(1,9):
            day=(dt.date(season,9,1)+dt.timedelta(days=7*(week-1))).isoformat()
            for n,(home,away) in enumerate((("A","B"),("C","D"),("E","F"),("G","H"))):
                gid=f"{season}_{week:02}_{away}_{home}"
                schedule.append(dict(game_id=gid,season=season,week=week,home_team=home,away_team=away,
                                     home_score=25+n+week,away_score=20+n-week,game_type="REG",
                                     gameday=day,gametime="13:00",location="Home",div_game=1))
                for side,(team,op) in enumerate(((home,away),(away,home))):
                    for j in range(30):
                        plays.append(dict(game_id=gid,play_id=side*100+j,posteam=team,defteam=op,
                                          play_type="pass" if j%2 else "run",epa=(week+side)*.01,
                                          success=.5,yardline_100=10 if j<5 else 50,
                                          interception=0,fumble_lost=0,sack=0,qb_dropback=j%2,
                                          yards_gained=j,cpoe=2))
    parsed=m.schedule_rows(schedule)
    targets=[g for g in parsed.values() if g["key"]==(2026,8)]
    kickoff=targets[0]["kickoff"]
    now=kickoff-dt.timedelta(hours=3)
    live={"season":2026,"week":8,"generated_at_utc":now.isoformat(),"games":[
        dict(game_id=g["id"],home=g["home"],away=g["away"],kickoff_utc=g["kickoff"].isoformat()) for g in targets]}
    return schedule,plays,parsed,targets,now,live

class ContextTest(unittest.TestCase):
    def test_frozen_full_research_and_missing_source(self):
        schedule,plays,parsed,targets,now,live=fixture()
        def loader(y,subset):return [p for p in plays if p["game_id"] in subset]
        existing=[{"game_id":"previous","player_id":"GAME","stat_key":"game_total","model":"existing","actual":None}]
        report=m.run(schedule,live,existing,now,loader,min_train=8,clock=lambda:now)
        self.assertEqual(report["new_frozen_rows"],4*2*4)
        self.assertEqual(report["rows"][0],existing[0])
        self.assertEqual({r["model"] for r in report["rows"][1:]},{m.BASE,m.CONTEXT,m.EFFICIENCY,m.BOOST})
        self.assertIn("rich",report["historical_replay"]["2025"])
        self.assertTrue(report["research_only"])
        self.assertFalse(report["production_changed"])
        self.assertFalse(report["automatic_promotion"])
        self.assertTrue(all(m.stamp(r["predicted_at_utc"])<m.stamp(r["kickoff_utc"]) for r in report["rows"][1:]))
        replay=m.run(schedule,live,report["rows"],now,loader,min_train=8,clock=lambda:now)
        self.assertEqual(replay["new_frozen_rows"],0)
        self.assertEqual(replay["rows"],report["rows"])
        def absent(*args):raise TimeoutError()
        fallback=m.run(schedule,live,[],now,absent,min_train=8,clock=lambda:now)
        self.assertEqual(fallback["new_frozen_rows"],4*2*2)
        self.assertEqual({r["model"] for r in fallback["rows"]},{m.BASE,m.CONTEXT})
        self.assertTrue(all(r["pbp_prior_coverage"]==0 for r in fallback["rows"]))
    def test_target_scores_and_current_week_pbp_not_inputs(self):
        schedule,plays,parsed,targets,now,live=fixture()
        original=m.game_metrics(plays,parsed,now)
        first=m.build(parsed,original,now,(2026,8))
        for g in targets:
            g["final"]=(999.,0.)
        for p in plays:
            if p["game_id"] in {g["id"] for g in targets}:p["epa"]=99
        after=m.game_metrics(plays,parsed,now)
        second=m.build(parsed,after,now,(2026,8))
        self.assertEqual(first,second)
        self.assertTrue(all((g["id"],g["home"]) not in after for g in targets))
    def test_duplicate_plays_and_late_guard(self):
        schedule,plays,parsed,targets,now,live=fixture()
        p=next(p for p in plays if p["game_id"].startswith("2026_07"))
        add=dict(p)
        result=m.game_metrics(plays+[add],parsed,now)
        self.assertNotIn((p["game_id"],p["posteam"]),result)
        _,n=m.freeze(parsed,result,live,[],now,clock=lambda:targets[0]["kickoff"],min_train=8)
        self.assertEqual(n,0)
    def test_delayed_previous_week_excluded(self):
        schedule,plays,parsed,targets,now,live=fixture()
        late=next(g for g in parsed.values() if g["key"]==(2026,7))
        late["kickoff"]=now-dt.timedelta(hours=2)
        metrics=m.game_metrics(plays,parsed,now)
        self.assertNotIn((late["id"],late["home"]),metrics)
        _,a=m.build(parsed,metrics,now,(2026,8))
        late["final"]=(999,999)
        _,b=m.build(parsed,metrics,now,(2026,8))
        self.assertEqual(a,b)
    def test_invalid_team_or_missing_time_not_frozen(self):
        schedule,plays,parsed,targets,now,live=fixture()
        live["games"][0]["home"]="MISMATCH"
        live["games"][1]["kickoff_utc"]="invalid"
        metrics=m.game_metrics(plays,parsed,now)
        rows,n=m.freeze(parsed,metrics,live,[],now,clock=lambda:now,min_train=8)
        self.assertEqual(n,2*2*4)
        self.assertTrue(all(r["game_id"] not in {targets[0]["id"],targets[1]["id"]} for r in rows))

    def test_cli_writes_only_explicit_artifact(self):
        import json,sys,types
        from unittest.mock import patch
        schedule,plays,parsed,targets,now,live=fixture()
        nfl=types.ModuleType("nflreadpy")
        nfl.load_schedules=lambda years:types.SimpleNamespace(to_dicts=lambda:schedule)
        def unavailable(*args):raise TimeoutError()
        nfl.load_pbp=unavailable
        polars=types.ModuleType("polars")
        writes=[]
        with patch.dict(sys.modules,{"nflreadpy":nfl,"polars":polars}), \
             patch.object(sys,"argv",["nfl_game_context_shadow","--output","/tmp/research-context-report.json"]), \
             patch.object(m.Path,"read_text",return_value=json.dumps(live)), \
             patch.object(m.Path,"mkdir"), \
             patch.object(m.Path,"write_text",lambda self,content:writes.append((str(self),json.loads(content)))):
            m.main()
        self.assertEqual(len(writes),1)
        self.assertEqual(writes[0][0],"/tmp/research-context-report.json")
        self.assertTrue(writes[0][1]["research_only"])
        self.assertFalse(writes[0][1]["automatic_promotion"])

if __name__=="__main__":unittest.main()
