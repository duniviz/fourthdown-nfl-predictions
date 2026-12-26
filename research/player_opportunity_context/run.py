"""Weekly, research-only expected opportunity / role / matchup learner.

Fetches versioned free inputs. Output contains aggregate research scores only,
never updates a live forecast, saved pick, or model selector.
"""
import argparse
import concurrent.futures
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import pandas as pd
try:
    from .safeguards import validate_report
except ImportError:
    from safeguards import validate_report

NFL="https://github.com/nflverse/nflverse-data/releases/download/"
EP="https://github.com/ffverse/ffopportunity/releases/download/v1.0.0-data/"
PLAYER_COLUMNS=["game_id","player_id","player_display_name","position","season","week","season_type","team","opponent_team","attempts","completions","passing_yards","passing_tds","passing_interceptions","carries","rushing_yards","rushing_tds","targets","receptions","receiving_yards","receiving_tds"]

def fetch(url,path,columns=None,rename=None,reuse=False):
    if reuse and path.exists():
        frame=pd.read_parquet(path)
        if frame.empty: raise RuntimeError(f"Empty cached input: {path.name}")
        return len(frame)
    for attempt in range(3):
        try:
            frame=pd.read_parquet(url,columns=columns)
            if frame.empty: raise RuntimeError(f"Empty input: {path.name}")
            if rename:frame=frame.rename(columns=rename)
            frame.to_parquet(path,index=False)
            return len(frame)
        except Exception:
            if attempt==2:raise
            time.sleep(2**attempt)
    raise RuntimeError("Unreachable")

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--work-dir",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--end",type=int)
    parser.add_argument("--as-of",type=lambda x:datetime.strptime(x,"%Y-%m-%d").date())
    parser.add_argument("--reuse-cache",action="store_true",help="Local reproducibility only; weekly job always fetches fresh.")
    parser.add_argument("--skip-if-no-recent-finals",action="store_true",help="Weekly job skips the off-season.")
    a=parser.parse_args()
    now=datetime.now(timezone.utc); asof=a.as_of or now.date()
    if asof>now.date():raise SystemExit("Invalid evaluation cutoff")
    if a.output.name!="player-opportunity-learning-latest.json":raise SystemExit("Research report filename required; refusing another output target")
    wd=a.work_dir.resolve();wd.mkdir(parents=True,exist_ok=True)
    schedule_n=fetch(NFL+"schedules/games.parquet",wd/"schedule.parquet",reuse=a.reuse_cache)
    schedule=pd.read_parquet(wd/"schedule.parquet")
    complete=schedule[(schedule.game_type=="REG")&schedule.home_score.notna()&schedule.away_score.notna()&(schedule.gameday<str(asof))]
    if complete.empty:raise RuntimeError("No completed games")
    available_end=int(complete.season.max())
    end=a.end or available_end
    if not 2026<=end<=available_end:raise SystemExit("Invalid evaluation end season")
    if a.skip_if_no_recent_finals and (asof-datetime.strptime(str(complete.gameday.max()),"%Y-%m-%d").date()).days>10:
        print("No regular-season finals in the last ten days; no research refresh needed.")
        return
    tasks=[]
    for season in range(2016,end+1):
        tasks.append((f"player-{season}",NFL+f"stats_player/stats_player_week_{season}.parquet",wd/f"player-{season}.parquet",PLAYER_COLUMNS,{"passing_interceptions":"interceptions"}))
        if season>=2021:
            tasks.append((f"ep-{season}",EP+f"ep_weekly_{season}.parquet",wd/f"ep-{season}.parquet",None,None))
            tasks.append((f"depth-{season}",NFL+f"depth_charts/depth_charts_{season}.parquet",wd/f"depth-{season}.parquet",None,None))
    def retrieve(t):
        name,url,path,cols,rename=t
        return name,fetch(url,path,cols,rename,a.reuse_cache)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        coverage=dict(pool.map(retrieve,tasks))
    coverage["schedule"]=schedule_n
    env={**os.environ,"FD_CONTEXT_WORKDIR":str(wd),"FD_CONTEXT_END":str(end),"FD_CONTEXT_ASOF":str(asof)}
    for name in ["replay.py","construct.py","fit.py","depth_check.py"]:
        subprocess.run([sys.executable,str(Path(__file__).with_name(name))],env=env,check=True)
    results=json.loads((wd/"results.json").read_text());depth=json.loads((wd/"depth-current-results.json").read_text())
    if len(results)!=12:raise RuntimeError("Incomplete 12-market research result")
    report={"schema_version":1,"research_only":True,"production_changed":False,"automatic_promotion":False,
            "generated_at_utc":now.isoformat(),"before_date":str(asof),"end_season":end,"input_row_counts":coverage,
            "method":"Historical observed-player core replay; fixed 2024 feature selection, untouched 2025 onward holdouts and separate recent weekly refits using strictly earlier weeks. Not frozen live forecasts. No DraftKings hits or wagering returns.",
            "source_attribution":"Expected production: ffopportunity fixed v1.0.0 (trained on 2006–2020), CC BY-SA 4.0; player stats and dated depth charts: nflverse. Aggregate scores only.",
            "markets":results,"timestamped_depth_experiment":depth}
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(validate_report(report),indent=2,allow_nan=False)+"\n")
    print("Research-only report published",a.output,len(results),"markets")
if __name__=="__main__":main()
