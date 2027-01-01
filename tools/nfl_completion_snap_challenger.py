"""Prospective ML-completions snap/usage challenger, isolated from production.

No odds requests, no changes to selected model/forecasts/locks. Prepare on a
non-pregame workflow; capture only from an already published count card.
"""
from __future__ import annotations
import argparse, collections, hashlib, io, json, math, subprocess, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

VERSION = "ml-completions-snap-v1"
MARKET = "player_pass_completions"
START = datetime(2027, 1, 1, 22, 0, tzinfo=timezone.utc)
FORM = [f"{v}{w}" for v in ("count","yards","complete") for w in (5,3,16)]
USAGE = ["share5","share3","share16","eff5","catchrate5","own_vol","opp_vol","count_share"]
SNAPS = [f"{v}{w}" for v in ("offense_pct","offense_snaps","touchpersnap") for w in (3,5,16)]
FEATURES = FORM+USAGE+SNAPS
CAP = 2.0
ROOT = "https://github.com/nflverse/nflverse-data/releases/download/"
PBP = ["game_id","season","week","season_type","posteam","defteam","pass_attempt","sack","two_point_attempt","passer_player_id","passing_yards","complete_pass"]
ARTIFACT = Path("lab/data/nfl-completion-snap-inputs.json")
OUTPUT = Path("lab/data/nfl-completion-snap-challenger.json")

def now(): return datetime.now(timezone.utc)
def stamp(v):
    try:
        d=datetime.fromisoformat(str(v).replace("Z","+00:00"))
        return d.astimezone(timezone.utc) if d.tzinfo else None
    except (ValueError,TypeError): return None
def finite(v):
    try: return float(v) if not isinstance(v,bool) and math.isfinite(float(v)) else None
    except (ValueError,TypeError): return None
def digest(v):
    return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def read(path,default):
    return json.loads(path.read_text()) if path.exists() else default
def git(*args):
    return subprocess.check_output(["git",*args],text=True,stderr=subprocess.DEVNULL).strip()
def uniq(rows,key):
    g=collections.defaultdict(list)
    for r in rows:g[key(r)].append(r)
    return {k:v[0] for k,v in g.items() if len(v)==1}
def key(r): return tuple(str(r.get(k,"")) for k in ("game_id","player_id","market"))
def trusted_window(kick,at):
    return bool(kick and kick>=START and kick-timedelta(minutes=40)<=at<=kick-timedelta(minutes=5))

def fetch(path,hashes,columns=None,csv=False):
    req=urllib.request.Request(ROOT+path,headers={"User-Agent":"FourthDown research"})
    with urllib.request.urlopen(req,timeout=90) as resp: payload=resp.read()
    hashes[path]=hashlib.sha256(payload).hexdigest()
    if csv:return pd.read_csv(io.BytesIO(payload),low_memory=False)
    return pd.read_parquet(io.BytesIO(payload),columns=columns)

def final_schedule(schedule,season,week,asof):
    s=schedule[(schedule.game_type=="REG")&(schedule.season>=2020)&((schedule.season<season)|((schedule.season==season)&(schedule.week<week)))].copy()
    if s.empty or s.game_id.duplicated().any() or s[["home_score","away_score"]].isna().any().any():return None
    starts=pd.to_datetime(s.gameday.astype(str)+" "+s.gametime.astype(str),errors="coerce").dt.tz_localize("America/New_York",ambiguous="NaT",nonexistent="NaT").dt.tz_convert("UTC")
    if starts.isna().any() or (starts+pd.Timedelta(hours=8)>asof).any():return None
    return s

def build_history(pbp,snaps,players,schedule,season,week,asof):
    s=final_schedule(schedule,season,week,asof)
    if s is None:return None
    # Use only completed previous weeks and stable disambiguated IDs.
    a=pbp[pbp.game_id.isin(s.game_id)&pbp.season_type.eq("REG")&pbp.posteam.notna()&pbp.defteam.notna()&pbp.two_point_attempt.ne(1)].copy()
    a["att"]=(a.passer_player_id.notna()&a.pass_attempt.eq(1)&a.sack.ne(1)).astype(int)
    team=a.groupby(["season","week","game_id","posteam","defteam"],as_index=False).att.sum().sort_values(["season","week","game_id"])
    expected={(r.game_id,t) for r in s.itertuples() for t in (r.home_team,r.away_team)}
    if set(zip(team.game_id,team.posteam))!=expected or (team.att<=0).any():return None
    team["own_vol"]=team.groupby("posteam").att.transform(lambda v:v.shift().rolling(5,min_periods=3).mean())
    team["opp_vol"]=team.groupby("defteam").att.transform(lambda v:v.shift().rolling(5,min_periods=3).mean())
    q=a[a.att.eq(1)].copy()
    q["player"]=q.passer_player_id;q["count"]=1;q["yards"]=q.passing_yards.fillna(0);q["complete"]=q.complete_pass.fillna(0)
    q=q.groupby(["game_id","posteam","player"],as_index=False)[["count","yards","complete"]].sum()
    m=players[["pfr_id","gsis_id"]].dropna().drop_duplicates()
    m=m[~m.pfr_id.duplicated(False)&~m.gsis_id.duplicated(False)]
    n=snaps[snaps.game_id.isin(s.game_id)&snaps.game_type.eq("REG")&snaps.offense_snaps.gt(0)&snaps.position.eq("QB")].copy()
    n=n.merge(m,left_on="pfr_player_id",right_on="pfr_id",validate="many_to_one")
    n=n.drop(columns="player").rename(columns={"gsis_id":"player"})
    n["posteam"]=n.team.replace({"OAK":"LV","SD":"LAC","STL":"LA","LAR":"LA","WSH":"WAS"})
    n=n[["season","week","game_id","posteam","player","offense_pct","offense_snaps"]]
    if n.duplicated(["game_id","posteam","player"]).any() or set(zip(n.game_id,n.posteam))!=expected:return None
    if n[["offense_pct","offense_snaps"]].isna().any().any():return None
    # Non-QB trick-play passers need not have QB snap rows. Preserve their
    # attempts in team volume, but only train the QB player cohort.
    x=n.merge(q,on=["game_id","posteam","player"],how="left",validate="one_to_one")
    x[["count","yards","complete"]]=x[["count","yards","complete"]].fillna(0)
    x=x.merge(team,on=["season","week","game_id","posteam"],validate="many_to_one").sort_values(["season","week","game_id"])
    x["share"]=x["count"]/x.att.clip(lower=1)
    x["touchpersnap"]=x["count"]/x.offense_snaps.clip(lower=1)
    x["eff"]=x["yards"]/x["count"].clip(lower=1)
    x["catchrate"]=x["complete"]/x["count"].clip(lower=1)
    return x,team

def lagged(x):
    x=x.copy()
    g=x.groupby(["player","posteam"])
    for field in ("count","yards","complete","share","eff","catchrate","offense_pct","offense_snaps","touchpersnap"):
        for w in (3,5,16):
            x[field+str(w)]=g[field].transform(lambda z:z.shift().rolling(w,min_periods=3).mean())
    x["count_share"]=x.share5*(x.own_vol+x.opp_vol)/2
    x=x.dropna(subset=FEATURES)
    return x[x.count5>=5]

def fit(x,season):
    # Fixed prior-year model, the tested 2026 specification trains through 2025.
    train=lagged(x);train=train[train.season<season]
    if len(train)<500 or train.season.nunique()<3:return None
    models={}
    for name,features in (("form",FORM),("extended",FEATURES)):
        mod=make_pipeline(StandardScaler(),Ridge(alpha=50)).fit(train[features],train.complete)
        scaler=mod[0];ridge=mod[1]
        coef=ridge.coef_/scaler.scale_
        models[name]={"features":features,"coefficients":[float(v) for v in coef],"intercept":float(ridge.intercept_-coef@scaler.mean_)}
    return {"models":models,"training_rows":int(len(train)),"trained_through_season":int(train.season.max())}

def next_features(x,team,player,t,o):
    p=x[(x.player==player)&(x.posteam==t)]
    own=team[team.posteam==t];opp=team[team.defteam==o]
    if min(len(p),len(own),len(opp))<3:return None
    # The most recent appearance must be in the team's last two completed games.
    if p.iloc[-1].game_id not in set(own.tail(2).game_id):return None
    f={}
    for field in ("count","yards","complete","share","eff","catchrate","offense_pct","offense_snaps","touchpersnap"):
        for w in (3,5,16):f[field+str(w)]=float(p[field].tail(w).mean())
    f["own_vol"]=float(own.att.tail(5).mean());f["opp_vol"]=float(opp.att.tail(5).mean())
    f["count_share"]=f["share5"]*(f["own_vol"]+f["opp_vol"])/2
    if f["count5"]<5 or any(finite(f.get(k)) is None for k in FEATURES):return None
    return {"features":{k:f[k] for k in FEATURES},"player_prior_games":p.tail(16).game_id.tolist(),"team_prior_games":own.tail(5).game_id.tolist(),"opponent_prior_games":opp.tail(5).game_id.tolist()}

def predict(model,features):
    if model.get("features") not in (FORM,FEATURES):return None
    vals=[finite(features.get(k)) for k in model["features"]]
    c=[finite(v) for v in model.get("coefficients",[])];b=finite(model.get("intercept"))
    if len(vals)!=len(c) or b is None or any(v is None for v in vals+c):return None
    return max(0.0,b+sum(v*w for v,w in zip(vals,c)))
def residual(model,features):
    a=predict(model["models"]["form"],features);b=predict(model["models"]["extended"],features)
    return None if a is None or b is None else min(CAP,max(-CAP,b-a))

def prepare(data,artifact,dry_run=False):
    live=read(data/"live-v2.json",{});season=live.get("season");week=live.get("week");at=now()
    if not isinstance(season,int) or not isinstance(week,int) or week>18 or week<2:return False
    old=read(artifact,{})
    if old.get("version")==VERSION and (old.get("season"),old.get("week"))==(season,week):return False
    hashes={};schedule=fetch("schedules/games.csv",hashes,csv=True)
    pbp=[];snaps=[]
    for y in range(2020,season+1):
        pbp.append(fetch(f"pbp/play_by_play_{y}.parquet",hashes,PBP))
        snaps.append(fetch(f"snap_counts/snap_counts_{y}.parquet",hashes))
    players=fetch("players/players.parquet",hashes,["pfr_id","gsis_id"])
    hist=build_history(pd.concat(pbp,ignore_index=True),pd.concat(snaps,ignore_index=True),players,schedule,season,week,now())
    if hist is None:return False
    x,team=hist;model=fit(x,season)
    if model is None:return False
    rows=[]
    for g in live.get("games",[]):
        kick=stamp(g.get("kickoff_utc"))
        if not kick or kick<=now() or (g.get("season"),g.get("week"))!=(season,week):continue
        for t,o in ((g["home"],g["away"]),(g["away"],g["home"])):
            for pid in x[x.posteam.eq(t)].player.unique():
                f=next_features(x,team,pid,t,o)
                if f:rows.append({"game_id":g["game_id"],"player_id":pid,"market":MARKET,"team":t,"opponent":o,"kickoff":kick.isoformat(),**f})
    if not rows:return False
    payload={"version":VERSION,"research_only":True,"season":season,"week":week,"generated_at":now().isoformat(),"history_cutoff":{"season":season,"strictly_before_week":week},"source_commit":git("rev-parse","HEAD"),"sources":hashes,"model":model,"rows":rows}
    payload["artifact_sha256"]=digest(payload)
    if not dry_run: write(artifact,payload)
    print("Prepared",len(rows),"prior-only input rows; no live changes")
    return True

def write(path,payload):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".tmp");tmp.write_text(json.dumps(payload,indent=2,allow_nan=False)+"\n");tmp.replace(path)

def valid_artifact(a,g,at):
    try:
        generated=stamp(a["generated_at"]);model=a["model"]
        return (a["version"]==VERSION and a["research_only"] is True and (a["season"],a["week"])==(g["season"],g["week"])
            and a["history_cutoff"]=={"season":g["season"],"strictly_before_week":g["week"]}
            and generated and generated<=at and at-generated<=timedelta(days=8)
            and model["trained_through_season"]==g["season"]-1 and model["training_rows"]>=500
            and a["artifact_sha256"]==digest({k:v for k,v in a.items() if k!="artifact_sha256"}))
    except (KeyError,TypeError,ValueError):return False

def committed_batch(batch):
    """Exact original count batch, not a reconstructed or merely selected value."""
    import re
    sha=batch.get("source_commit")
    if not isinstance(sha,str) or not re.fullmatch(r"[0-9a-f]{40}",sha):return False
    try:
        if stamp(git("show","-s","--format=%cI",sha))!=stamp(batch.get("published_at_utc")):return False
        raw=json.loads(git("show",f"{sha}:data/ml-card-batches.json")).get("rows",[])
        expected={k:v for k,v in batch.items() if k not in ("source_commit","published_at_utc")}
        return len([r for r in raw if r==expected])==1
    except (subprocess.CalledProcessError,OSError,ValueError):return False

def freeze(records,snapshots,live,players,counts,odds,artifact,at,source_commit,verify_batch=committed_batch):
    from live.dk_identity import QuoteIndex, team, canonical_player
    from tools.count_prop_lineage import count_row_hash
    from tools.weekly_card_comparison import count_pair
    out={key(r):r for r in records}
    games=uniq(live.get("games",[]),lambda r:r.get("game_id"))
    inputs=uniq(artifact.get("rows",[]),key)
    count=uniq([{**r,"market":r.get("market_key")} for r in counts.get("players",[]) if r.get("market_key")==MARKET],key)
    starters=uniq([{**r,"market":r.get("market_key")} for r in players.get("players",[]) if r.get("market_key")==MARKET and r.get("position")=="QB" and r.get("starter_status")=="confirmed_starter" and r.get("availability_status") in ("active","available","confirmed_active")],key)
    idx=QuoteIndex(odds.get("rows",[]) if odds.get("bookmaker")=="draftkings" else [],at)
    for k,r in uniq(snapshots,key).items():
        if k in out or k[2]!=MARKET or k not in inputs or k not in count or k not in starters:continue
        g=games.get(k[0]);f=inputs[k];p=count[k];s=starters[k]
        if not g or not valid_artifact(artifact,g,at):continue
        kick=stamp(g.get("kickoff_utc"))
        if not trusted_window(kick,at) or stamp(r.get("kickoff"))!=kick or stamp(f.get("kickoff"))!=kick:continue
        if any(z.get("team")!=r.get("team") or z.get("opponent")!=r.get("opponent") for z in (f,p,s)):continue
        if {team(r.get("team")),team(r.get("opponent"))}!={team(g.get("home")),team(g.get("away"))}:continue
        if sum(1 for q in starters.values() if q.get("game_id")==k[0] and q.get("team")==r.get("team"))!=1:continue
        if not s.get("starter_source") or not s.get("starter_source_url"):continue
        st=stamp(players.get("generated_at_utc"));saved=stamp(r.get("saved_at_utc"));forecast=stamp(r.get("captured_at"));obs=stamp(r.get("dk_captured_at"));qtime=stamp(r.get("dk_provider_updated_at_utc"))
        if not all((st,saved,forecast,obs,qtime)) or not (kick-timedelta(hours=2)<=st<=saved<=at<kick and kick-timedelta(hours=2)<=forecast<=saved and kick-timedelta(hours=2)<=qtime<=obs<=saved):continue
        if saved<kick-timedelta(minutes=45) or stamp(counts.get("generated_at_utc"))!=forecast:continue
        regular=finite(r.get("projection"));line=finite(r.get("dk_line"))
        if regular is None or line is None or line<=0 or regular!=finite(p.get("projection")):continue
        original={a:b for a,b in p.items() if a!="market"}
        if r.get("count_source_sha256")!=count_row_hash(original):continue
        batch=r.get("count_ml_card_evidence")
        if not isinstance(batch,dict):continue
        value=count_pair(r,batch)
        if not value or not verify_batch(batch):continue
        quote=idx.find({"player":r.get("player"),"team":r.get("team"),"opponent":r.get("opponent"),"market_key":MARKET},kick)
        if not quote:continue
        qobs,q,_,qline=quote
        if qobs!=obs or qline!=line or stamp(q.get("last_update"))!=qtime or q.get("provider_timestamp_status") not in (None,"valid") or str(q.get("source_provider","")).casefold()!="parlayapi":continue
        if any(canonical_player(z.get("player"))!=canonical_player(r.get("player")) for z in (p,s)):continue
        d=residual(artifact["model"],f["features"]);inc=finite(value[0])
        if d is None or inc is None or inc<0:continue
        out[k]={"version":VERSION,"game_id":k[0],"player_id":k[1],"market":MARKET,"player":r["player"],"team":r["team"],"opponent":r["opponent"],"kickoff":kick.isoformat(),"frozen_at":at.isoformat(),
            "source_commit":source_commit,"source_forecast_at":r["captured_at"],"source_count_sha256":r["count_source_sha256"],"snapshot_saved_at":r["saved_at_utc"],"snapshot_sha256":digest(r),
            "starter":{"status":s["starter_status"],"availability":s["availability_status"],"source":s["starter_source"],"url":s["starter_source_url"],"forecast_at":players["generated_at_utc"]},
            "quote":{"player":q.get("player"),"market_key":MARKET,"away_team":q.get("away_team"),"home_team":q.get("home_team"),"commence_time":q.get("commence_time"),"line":line,"bookmaker":"draftkings","source_provider":q["source_provider"],"observed_at":r["dk_captured_at"],"provider_updated_at":r["dk_provider_updated_at_utc"]},
            "artifact_sha256":artifact["artifact_sha256"],"artifact_source_commit":artifact["source_commit"],"history_cutoff":artifact["history_cutoff"],"training_source_hashes":artifact["sources"],"input_sha256":digest(f),"input":f,
            "incumbent_model":value[1],"incumbent":inc,"incumbent_batch":batch,"regular":regular,"line":line,"delta":round(d,8),"candidate":round(max(0,inc+d),8)}
    return sorted(out.values(),key=key)

def grade(records,results,finals,at):
    by=uniq(results,lambda r:(str(r.get("game_id")),str(r.get("player_id")),str(r.get("stat_key"))));games=uniq(finals,lambda r:r.get("game_id"))
    out=[]
    for r in records:
        if r.get("grade"):out.append(r);continue
        p=by.get((r["game_id"],r["player_id"],"completions"));g=games.get(r["game_id"])
        if not p or not g or finite(g.get("home_score")) is None or finite(g.get("away_score")) is None or at<stamp(r["kickoff"])+timedelta(hours=5) or p.get("dnp") or p.get("played") is False or p.get("team")!=r["team"] or p.get("player")!=r["player"] or finite(p.get("dk_line"))!=r["line"] or finite(p.get("projection"))!=r["regular"] or finite(p.get("actual")) is None:
            out.append(r);continue
        a=float(p["actual"]);line=r["line"]
        def pick(v):return "push" if a==line else "no_pick" if v==line else "hit" if (v-line)*(a-line)>0 else "miss"
        out.append({**r,"grade":{"actual":a,"incumbent_result":pick(r["incumbent"]),"candidate_result":pick(r["candidate"]),"incumbent_error":abs(r["incumbent"]-a),"candidate_error":abs(r["candidate"]-a),"graded_at":at.isoformat(),"result_sha256":digest(p)}})
    return out
def summarize(rows):
    grades=[r["grade"] for r in rows if "grade" in r];pair=[g for g in grades if {g["incumbent_result"],g["candidate_result"]}<={"hit","miss"}]
    return {"frozen":len(rows),"graded":len(grades),"pending":len(rows)-len(grades),"paired":len(pair),"incumbent_hits":sum(g["incumbent_result"]=="hit" for g in pair),"candidate_hits":sum(g["candidate_result"]=="hit" for g in pair),"pushes":sum(g["incumbent_result"]=="push" for g in grades),"incumbent_no_picks":sum(g["incumbent_result"]=="no_pick" for g in grades),"candidate_no_picks":sum(g["candidate_result"]=="no_pick" for g in grades),"incumbent_mae":float(np.mean([g["incumbent_error"] for g in grades])) if grades else None,"candidate_mae":float(np.mean([g["candidate_error"] for g in grades])) if grades else None}
def publish_guard(path,at):
    payload=read(path,{"records":[]})
    try:previous=json.loads(git("show",f"HEAD:{path.as_posix()}")).get("records",[])
    except (subprocess.CalledProcessError,ValueError):previous=[]
    old={key(r) for r in previous}
    rows=[r for r in payload["records"] if key(r) in old or trusted_window(stamp(r.get("kickoff")),at)]
    if rows!=payload["records"]:write(path,{**payload,"records":rows,"summary":summarize(rows)})
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--prepare",action="store_true");ap.add_argument("--before-publish",action="store_true");ap.add_argument("--dry-run",action="store_true")
    ap.add_argument("--data",type=Path,default=Path("data"));ap.add_argument("--artifact",type=Path,default=ARTIFACT);ap.add_argument("--output",type=Path,default=OUTPUT)
    args=ap.parse_args()
    if not str(args.artifact).startswith("lab/data/") or not str(args.output).startswith("lab/data/"):raise ValueError("Research outputs only")
    if args.prepare:
        print("Prepared:",prepare(args.data,args.artifact,args.dry_run));return
    if args.before_publish:
        if not args.dry_run:publish_guard(args.output,now())
        return
    d=args.data;old=read(args.output,{"records":[]})["records"]
    load=lambda name:read(d/name,{})
    artifact=read(args.artifact,{})
    if artifact:
        rows=freeze(old,load("pregame-snapshots.json").get("records",[]),load("live-v2.json"),load("player-research.json"),load("count-projections.json"),load("dk-odds.json"),artifact,now(),git("rev-parse","HEAD"))
    else:rows=old
    rows=grade(rows,load("player-results.json").get("rows",[]),load("game-official-results.json").get("rows",[]),now())
    if not args.dry_run and (rows!=old or not args.output.exists()):write(args.output,{"version":VERSION,"research_only":True,"automatic_promotion":False,"records":rows,"summary":summarize(rows)})
    print("Prospective completion snap receipts:",len(rows),"; no live changes")
if __name__=="__main__":main()
