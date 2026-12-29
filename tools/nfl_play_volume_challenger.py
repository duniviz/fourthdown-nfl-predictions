"""Research-only immutable pregame challenger: Regular NFL receiving yards/catches.

Never writes production files. Only actual wall clock can open a freeze window.
"""
from datetime import datetime,timedelta,timezone
from pathlib import Path
from collections import Counter,defaultdict
import argparse,json,tempfile,urllib.request,subprocess,hashlib
import numpy as np
import pandas as pd
from live.dk_identity import QuoteIndex,market,canonical_player,team,finite
from live.game_pregame_observations import dt

MARKETS={"player_rec_yds":("receiving_yards",1.0),"player_receptions":("receptions",.75)}
START=datetime(2026,12,29,2,tzinfo=timezone.utc)
VERSION="prior-week-volume-v1"
DATA=Path("data")
OUTPUT=Path("lab/data/nfl-play-volume-challenger.json")
def read(path,default):
    return json.loads(path.read_text()) if path.exists() else default
def key(r):
    return (str(r.get("game_id","")),str(r.get("player_id","")),str(r.get("market","")))
def unique_index(rows,keyfunc):
    groups=defaultdict(list)
    for row in rows:groups[keyfunc(row)].append(row)
    return {k:v[0] for k,v in groups.items() if len(v)==1}
def clock():
    return datetime.now(timezone.utc)
def in_window(kick,now):
    return bool(kick and kick>=START and kick-timedelta(minutes=40)<=now<=kick-timedelta(minutes=5))
def valid_times(row,kick,now):
    saved,fore,obs,provider=(dt(row.get(k)) for k in ("saved_at_utc","captured_at","dk_captured_at","dk_provider_updated_at_utc"))
    return bool(all((saved,fore,obs,provider)) and
        kick-timedelta(minutes=45)<=saved<=now and kick-timedelta(hours=2)<=fore<=saved
        and kick-timedelta(hours=1)<=provider<=obs<=saved and in_window(kick,now))
def eligible(data,now):
    gs=unique_index(data["games"],lambda g:g.get("game_id"))
    locks=unique_index(data["locks"],lambda r:r.get("game_id"))
    # Current published Regular inputs and their exact timestamped provenance.
    current=[]
    for feed in ("player","count"):
        for p in data[feed].get("players",[]):
            mk=market(p.get("market_key"))
            if (feed=="player" and mk=="player_rec_yds") or (feed=="count" and mk=="player_receptions"):
                current.append({**p,"market":mk,"forecast_time":data[feed].get("generated_at_utc")})
    current=unique_index(current,key)
    names=Counter((p.get("game_id"),canonical_player(p.get("player")),p["market"],team(p.get("team"))) for p in current.values())
    index=QuoteIndex(data["odds"].get("rows",[]) if data["odds"].get("bookmaker")=="draftkings" else [],now)
    candidates=[]
    for row in unique_index(data["snapshots"],key).values():
        mk=row.get("market");p=current.get(key(row)); g=gs.get(row.get("game_id")); l=locks.get(row.get("game_id"))
        if mk not in MARKETS or not p or not g or not l or not row.get("player_id"):continue
        kick=dt(g.get("kickoff_utc"))
        if not in_window(kick,now) or dt(row.get("kickoff"))!=kick or dt(l.get("kickoff_utc"))!=kick:continue
        if l.get("lock_status") not in ("official","last_available") or not valid_times(row,kick,now):continue
        if not (dt(l.get("captured_at_utc")) and dt(l["captured_at_utc"])<=now):continue
        if dt(p.get("forecast_time"))!=dt(row.get("captured_at")) or finite(row.get("projection")) is None or finite(row["projection"])!=finite(p.get("projection")):continue
        if not p.get("player") or p.get("player")!=row.get("player") or p.get("team")!=row.get("team") or p.get("opponent")!=row.get("opponent"):continue
        if not {team(row.get("team")),team(row.get("opponent"))}=={team(g.get("home")),team(g.get("away"))}:continue
        if names[(p["game_id"],canonical_player(p["player"]),mk,team(p["team"]))]!=1:continue
        quote=index.find(p,kick)
        if not quote:continue
        observed,q,_,line=quote
        if line!=finite(row.get("dk_line")) or observed!=dt(row["dk_captured_at"]) or dt(q.get("last_update"))!=dt(row["dk_provider_updated_at_utc"]):continue
        if q.get("provider_timestamp_status") not in (None,"valid"):continue
        candidates.append((row,g,q))
    return candidates

def wavg(history,year):
    if len(history)<3:return None
    history=history[-12:]
    weights=np.array([.85**(len(history)-i-1)*(1 if e[0]==year else .5) for i,e in enumerate(history)])
    return np.average(np.stack([e[1] for e in history]),axis=0,weights=weights)
def prior_stats(pbp,schedule,season,week,asof):
    """Exclude all target-week rows and previous-season playoff games.
    Require complete game coverage for regular-season prior team histories.
    """
    s=schedule[(schedule.game_type=="REG")&((schedule.season<season)|((schedule.season==season)&(schedule.week<week)))].copy()
    s=s[s.season>=season-1]
    # Schedule is authoritative: every eligible prior game must be final.
    if s.empty or s[["home_score","away_score"]].isna().any().any():return None
    # Avoid using an incomplete or future official schedule, including unusual rescheduling.
    starts=pd.to_datetime(s.gameday.astype(str)+" "+s.gametime.astype(str),errors="coerce").dt.tz_localize("America/New_York",ambiguous="NaT",nonexistent="NaT").dt.tz_convert("UTC")
    if starts.isna().any() or (starts+pd.Timedelta(hours=8)>asof).any():return None
    p=pbp[pbp.game_id.isin(s.game_id)&pbp.posteam.notna()&pbp.defteam.notna()&pbp.play_type.isin(["pass","run","qb_kneel","qb_spike"])].copy()
    p["snaps"]=1;p["passes"]=((p.pass_attempt==1)&(p.sack!=1)).astype(int)
    game=p.groupby(["game_id","posteam","defteam"],as_index=False).agg(plays=("snaps","sum"),passes=("passes","sum"))
    # Insufficient feed coverage means no challenger, not a reconstructed partial one.
    expected={(r.game_id,t) for r in s.itertuples() for t in [r.home_team,r.away_team]}
    if set(zip(game.game_id,game.posteam))!=expected or (game.plays<20).any():return None
    game["passrate"]=game.passes/game.plays
    order=s.set_index("game_id")[["season","week"]]
    game=game.join(order,on="game_id").sort_values(["season","week","game_id"])
    targets=p[(p.pass_attempt==1)&(p.sack!=1)&p.receiver_player_id.notna()].groupby(["game_id","posteam","receiver_player_id"],as_index=False).size()
    targets=targets.merge(game[["game_id","posteam","passes","season","week"]],on=["game_id","posteam"],validate="many_to_one").sort_values(["season","week","game_id"])
    return game,targets

def volume_factor(history,row,season):
    game,targets=history;t,o=row["team"],row["opponent"]
    def stats(g):
        return wavg([(v.season,np.array([v.plays,v.passrate])) for v in g.itertuples()],season)
    own,opp=stats(game[game.posteam==t]),stats(game[game.defteam==o])
    ph=targets[targets.receiver_player_id==row["player_id"]]
    player=wavg([(v.season,np.array([max(v.passes,1)])) for v in ph.itertuples()],season)
    if own is None or opp is None or player is None:return None
    est_plays=(own[0]+opp[0])/2;est_pass=est_plays*(.65*own[1]+.35*opp[1]);denom=float(player[0])
    if denom<=0:return None
    return {"estimated_plays":float(est_plays),"estimated_pass_attempts":float(est_pass),"prior_player_game_team_pass_attempts":denom,"multiplier":float(np.clip(est_pass/denom,.65,1.35))}
def freeze(records,candidates,history_by_season_week,now,source_commit=None,history_sources=None):
    out={key(r):r for r in records}
    for row,g,q in candidates:
        kick=dt(g.get("kickoff_utc"))
        k=key(row)
        if k in out or not in_window(kick,now):continue
        hist=history_by_season_week.get((g.get("season"),g.get("week")))
        if hist is None:continue
        factor=volume_factor(hist,row,g["season"])
        if factor is None:continue
        stat,blend=MARKETS[row["market"]]
        out[k]={"game_id":row["game_id"],"player_id":row["player_id"],"player":row["player"],"team":row["team"],"opponent":row["opponent"],"market":row["market"],"stat_key":stat,"kickoff":kick.isoformat(),"forecast_at":row["captured_at"],"snapshot_saved_at":row["saved_at_utc"],"quote_observed_at":row["dk_captured_at"],"quote_provider_updated_at":row["dk_provider_updated_at_utc"],"quote":{"player":q.get("player"),"market_key":q.get("market_key"),"away_team":q.get("away_team"),"home_team":q.get("home_team"),"commence_time":q.get("commence_time"),"line":q.get("line"),"over_price":q.get("over_price"),"under_price":q.get("under_price"),"bookmaker":"draftkings"},"line":float(row["dk_line"]),"regular":float(row["projection"]),"candidate":round(float(row["projection"])*(1-blend+blend*factor["multiplier"]),6),"blend":blend,"factors":factor,"history_cutoff":{"season":g["season"],"strictly_before_week":g["week"]},"version":VERSION,"history_sources":(history_sources or {}).get(g["season"],{}),"source_commit":source_commit,"frozen_at":now.isoformat()}
    return sorted(out.values(),key=key)
def grade(records,results,now):
    idx=unique_index(results,lambda r:(str(r.get("game_id")),str(r.get("player_id")),str(r.get("stat_key"))))
    out=[]
    for r in records:
        if "grade" in r:out.append(r);continue
        a=idx.get((r["game_id"],r["player_id"],r["stat_key"]))
        # Grade against immutable captured baseline/line only; refuse revised or mismatched records.
        if not a or now<dt(r["kickoff"])+timedelta(hours=5) or a.get("player")!=r["player"] or a.get("team")!=r["team"] or finite(a.get("projection"))!=r["regular"] or finite(a.get("dk_line"))!=r["line"] or finite(a.get("actual")) is None:out.append(r);continue
        actual=float(a["actual"]);line=r["line"]
        def side(pred):
            if actual==line:return "push"
            if pred==line:return "no_pick"
            return "hit" if (pred-line)*(actual-line)>0 else "miss"
        out.append({**r,"grade":{"actual":actual,"regular_result":side(r["regular"]),"candidate_result":side(r["candidate"]),"regular_error":abs(actual-r["regular"]),"candidate_error":abs(actual-r["candidate"]),"graded_at":now.isoformat(),"source":"data/player-results.json exact identity, baseline and line"}})
    return out
def summarize(records):
    summary={}
    for mk in MARKETS:
        rows=[r for r in records if r["market"]==mk];graded=[r["grade"] for r in rows if "grade" in r]
        paired=[g for g in graded if g["regular_result"] in ("hit","miss") and g["candidate_result"] in ("hit","miss")]
        summary[mk]={"frozen":len(rows),"graded":len(graded),"pending":len(rows)-len(graded),"pushes":sum(g["regular_result"]=="push" for g in graded),"regular_no_pick":sum(g["regular_result"]=="no_pick" for g in graded),"candidate_no_pick":sum(g["candidate_result"]=="no_pick" for g in graded),"paired_decisions":len(paired),"regular_hits":sum(g["regular_result"]=="hit" for g in paired),"candidate_hits":sum(g["candidate_result"]=="hit" for g in paired),"regular_mae":round(float(np.mean([g["regular_error"] for g in graded])),4) if graded else None,"candidate_mae":round(float(np.mean([g["candidate_error"] for g in graded])),4) if graded else None}
    return summary
def fetch_history(season):
    root="https://github.com/nflverse/nflverse-data/releases/download/"
    cols=["game_id","posteam","defteam","play_type","pass_attempt","sack","receiver_player_id"]
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp);schedule=path/"games.csv";urllib.request.urlretrieve(root+"schedules/games.csv",schedule)
        def digest(f):
            with f.open("rb") as stream:return hashlib.file_digest(stream,"sha256").hexdigest()
        checks={"schedule_sha256":digest(schedule)};chunks=[]
        for yr in [season-1,season]:
            f=path/f"{yr}.parquet";urllib.request.urlretrieve(root+f"pbp/play_by_play_{yr}.parquet",f);chunks.append(pd.read_parquet(f,columns=cols));checks[f"pbp_{yr}_sha256"]=digest(f)
        return pd.concat(chunks,ignore_index=True),pd.read_csv(schedule,low_memory=False),checks
def before_publish(path,now):
    """Remove never-published rows if runner delay consumed the safety buffer."""
    payload=read(path,{"records":[]})
    try:
        committed=json.loads(subprocess.check_output(["git","show",f"HEAD:{path.as_posix()}"],text=True,stderr=subprocess.DEVNULL))
    except (subprocess.CalledProcessError,ValueError):committed={"records":[]}
    oldkeys={key(r) for r in committed.get("records",[])}
    rows=[r for r in payload["records"] if key(r) in oldkeys or in_window(dt(r.get("kickoff")),now)]
    if rows!=payload["records"]:
        path.write_text(json.dumps({**payload,"records":rows,"summary":summarize(rows)},indent=2)+"\n")
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--data",type=Path,default=DATA);ap.add_argument("--output",type=Path,default=OUTPUT);ap.add_argument("--before-publish",action="store_true");args=ap.parse_args()
    if "lab" not in args.output.parts:raise ValueError("Output must remain in research lab")
    data=args.data;out=args.output
    if args.before_publish:before_publish(out,clock());return
    previous=read(out,{"records":[]});records=previous["records"]
    d={"games":read(data/"live-v2.json",{}).get("games",[]),"locks":read(data/"game-official-pregame-locks.json",{}).get("records",[]),"snapshots":read(data/"pregame-snapshots.json",{}).get("records",[]),"odds":read(data/"dk-odds.json",{}),"player":read(data/"player-research.json",{}),"count":read(data/"count-projections.json",{})}
    candidates=eligible(d,clock());oldkeys={key(x) for x in records};candidates=[c for c in candidates if key(c[0]) not in oldkeys]
    candidates=[c for c in candidates if c[1].get("week",99)<=18]
    games=[c[1] for c in candidates]
    histories={};sources={}
    for season in sorted({g["season"] for g in games if g.get("week",99)<=18}):
        try:
            pbp,s,sources[season]=fetch_history(season)
            for week in {g["week"] for g in games if g["season"]==season and g.get("week",99)<=18}:histories[season,week]=prior_stats(pbp,s,season,week,clock())
        except Exception as exc:print("Prior nflverse feed unavailable; no late freeze",type(exc).__name__)
    now=clock();source_commit=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip() if candidates else None;records=freeze(records,candidates,histories,now,source_commit,sources)
    records=grade(records,read(data/"player-results.json",{}).get("rows",[]),clock())
    if records!=previous["records"] or not out.exists():
        out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps({"version":VERSION,"research_only":True,"automatic_promotion":False,"records":records,"summary":summarize(records)},indent=2)+"\n")
    print("Research-only receipts:",len(records),"; no live output modified")
if __name__=="__main__":main()
