from pathlib import Path
import json
import numpy as np
import pandas as pd
from research.nfl_position_efficiency import rate, shr_volume, clip_factor, saved_replay, stamp

def test_position_rates_shrink_and_fail_closed():
    totals=np.array([100.,20.])
    assert rate(totals,0,1,4.,0)==1.25
    assert 1<rate(totals,0,1,4.,20)<1.25
    assert rate(np.array([0.,0.]),0,1,4.,20)==1
    assert clip_factor(1.5)==1.1
    assert clip_factor(.5)==.9
    assert shr_volume([np.array([9.])],0,3)==1
    assert 1<shr_volume([np.array([9.])]*3,0,3)<3
    assert pd.isna(stamp(None))

def test_exact_saved_line_requires_pre_kickoff_evidence(tmp_path):
    gid="2026_16_TB_ATL"
    base={"game_id":gid,"player_id":"p1","team":"TB","market":"player_rec_yds","projection":20.,"dk_line":20.5,
      "kickoff":"2026-12-27T18:00:00Z","saved_at_utc":"2026-12-27T17:30:00Z","captured_at":"2026-12-27T16:30:00Z",
      "dk_captured_at":"2026-12-27T17:20:00Z","dk_provider_updated_at_utc":"2026-12-27T17:19:00Z"}
    grade={"game_id":gid,"player_id":"p1","team":"TB","stat_key":"receiving_yards","projection":20.,"dk_line":20.5,"actual":21.,"recommendation_result":"miss"}
    context=pd.DataFrame([{"game_id":gid,"player_id":"p1","market":"receiving_yards","team":"TB","position":"WR","actual":21.,"selected_factor":1.05}])
    def write(filename,d): (tmp_path/filename).write_text(json.dumps(d))
    write("player-results.json",{"rows":[grade]})
    write("game-official-results.json",{"rows":[{"game_id":gid}]})
    write("pregame-snapshots.json",{"records":[{**base,"dk_provider_updated_at_utc":None}]})
    assert "unavailable" in saved_replay(tmp_path,context)
    write("pregame-snapshots.json",{"records":[{**base,"saved_at_utc":base["kickoff"]}]})
    assert "unavailable" in saved_replay(tmp_path,context)
    write("pregame-snapshots.json",{"records":[{**base,"dk_line":21.5}]})
    assert "unavailable" in saved_replay(tmp_path,context)
    write("pregame-snapshots.json",{"records":[base]})
    r=saved_replay(tmp_path,context)
    output=r["markets"]["receiving_yards"]["regular"]
    assert r["matched_replay_rows"]==1
    assert output["baseline_hits"]==0 and output["candidate_hits"]==1
    wrong=context.copy();wrong.loc[0,"actual"]=22
    assert saved_replay(tmp_path,wrong)["matched_replay_rows"]==0
