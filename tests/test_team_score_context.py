import copy
import json
import math
import unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest.mock import patch

from live.team_score_context import (ACTIVE, VERSION, FIELDS, calculate_factor, load_weights,
    build_factors, apply_rows)
from research.player_opportunity_context.team_score_link import validate_report

NOW=datetime(2026,12,27,21,0,tzinfo=timezone.utc)
KICK="2026-12-28T01:20:00+00:00"
GID="2026_16_JAX_DAL"


def fixture():
    schedule=[];rows=[]
    for w,day in [(13,"2026-12-06"),(14,"2026-12-13"),(15,"2026-12-20")]:
        gid=f"2026_{w}_JAX_DAL"
        schedule.append({"game_id":gid,"season":2026,"week":w,"game_type":"REG","gameday":day,"gametime":"13:00",
                         "home_team":"DAL","away_team":"JAX","home_score":24,"away_score":20})
        for t in ("DAL","JAX"):
            for i in range(10):
                r={k:0 for k in FIELDS}
                r.update(game_id=gid,team=t,player_id=f"{t}{i}",season_type="REG")
                r.update(attempts=3,carries=2,targets=3,passing_yards=20,receiving_yards=20,receptions=2,passing_tds=.2)
                rows.append(r)
    schedule.append({"game_id":GID,"season":2026,"week":16,"game_type":"REG","gameday":"2026-12-27","gametime":"20:20","home_team":"DAL","away_team":"JAX"})
    live={"season":2026,"week":16,"generated_at_utc":"2026-12-27T20:00:00+00:00","games":[{"game_id":GID,"season":2026,"week":16,"kickoff_utc":KICK,
          "home":"DAL","away":"JAX","projected_home_score":28.5,"projected_away_score":24.5}]}
    return schedule,rows,live


class TeamScoreContextTests(unittest.TestCase):
    def test_exact_inference_and_probability_bounds(self):
        own=[{k:20. for k in (*FIELDS,"offensive_tds","points")}]*4
        allow=copy.deepcopy(own)
        e={"target":"receiving_yards","strength":1.,"offset":100.,"variant":"score","mean":[0.]*4,"scale":[1.]*4,"coef":[.01,0,0,0],"intercept":0.}
        self.assertAlmostEqual(calculate_factor(e,own,allow,21,20,20,True),1.05)
        self.assertLessEqual(calculate_factor(e,own,allow,90,20,20,True),1.2)

    def test_scope_and_pregame_identity(self):
        s,r,f=fixture()
        factors=build_factors(s,r,f,[],2026,16,NOW)
        self.assertEqual(len(factors),2*len(ACTIVE))
        self.assertEqual(set(x[2] for x in factors),ACTIVE)
        self.assertTrue(all(x["kickoff_utc"]==KICK for x in factors.values()))
        self.assertEqual(build_factors(s,r,f,[{"game_id":GID,"lock_status":"official"}],2026,16,NOW),{})
        self.assertEqual(build_factors(s,r,f,[],2026,16,NOW+timedelta(hours=5)),{})
        wrong=copy.deepcopy(f);wrong["games"][0]["kickoff_utc"]="2026-12-28T02:20:00+00:00"
        self.assertEqual(build_factors(s,r,wrong,[],2026,16,NOW),{})
        with patch.dict("os.environ",{"FOURTHDOWN_TEAM_SCORE_CONTEXT":"off"}):
            self.assertEqual(build_factors(s,r,f,[],2026,16,NOW),{})

    def test_no_target_week_stats(self):
        s,r,f=fixture();base=build_factors(s,r,f,[],2026,16,NOW)
        r+= [{**x,"game_id":GID,"receiving_yards":10000} for x in r]
        self.assertEqual(build_factors(s,r,f,[],2026,16,NOW),base)

    def test_adjustment_does_not_modify_ml_other_markets_or_repeat(self):
        proof={"version":VERSION,"factor":1.1}
        factors={(GID,"DAL","receiving_yards"):proof,(GID,"DAL","anytime_td"):proof,(GID,"DAL","passing_yards"):proof}
        rows=[{"game_id":GID,"team":"DAL","stat_key":"receiving_yards","projection":45,"player_ml_shadow":{"candidate":48}},
              {"game_id":GID,"team":"DAL","stat_key":"rushing_yards","projection":45},
              {"game_id":GID,"team":"DAL","stat_key":"anytime_td","projection":40,"projection_probability":.4},
              {"game_id":GID,"team":"DAL","stat_key":"passing_yards","projection":499}]
        self.assertEqual(apply_rows(rows,factors),2)
        self.assertEqual(rows[0]["projection"],49.5);self.assertEqual(rows[0]["player_ml_shadow"],{"candidate":48})
        self.assertEqual(rows[1]["projection"],45);self.assertEqual(rows[3]["projection"],499)
        self.assertTrue(0<rows[2]["projection_probability"]<1)
        self.assertEqual(apply_rows(rows,factors),0)

    def test_active_ml_candidate_is_authoritative(self):
        row={"game_id":GID,"team":"DAL","stat_key":"passing_yards","projection":205.,
             "player_ml_shadow":{"active":True,"baseline":195.,"candidate":205.}}
        original=copy.deepcopy(row)
        self.assertEqual(apply_rows([row],{(GID,"DAL","passing_yards"):{"factor":1.1,"version":VERSION}}),0)
        self.assertEqual(row,original)

    def test_impossible_completions_reverts_new_overlay(self):
        rows=[{"game_id":GID,"team":"DAL","player_id":"qb","stat_key":"attempts","projection":10.},
              {"game_id":GID,"team":"DAL","player_id":"qb","stat_key":"completions","projection":9.}]
        f={(GID,"DAL","attempts"):{"version":VERSION,"factor":.8},(GID,"DAL","completions"):{"version":VERSION,"factor":1.2}}
        self.assertEqual(apply_rows(rows,f),0)
        self.assertEqual([x["projection"] for x in rows],[10.,9.])
        self.assertTrue(all("team_scoring_context" not in x for x in rows))

    def test_research_report_and_coefficients_scoped(self):
        p=Path("lab/data/team-scoring-player-latest.json")
        self.assertTrue(validate_report(json.loads(p.read_text()))["research_only"])
        self.assertEqual(set(load_weights()["coefficients"]),ACTIVE)


if __name__=="__main__":unittest.main()
