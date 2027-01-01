"""Prospective Regular NFL last-10 plus head-to-head challenger; Lab only."""
from collections import defaultdict
from datetime import datetime,timedelta,timezone
from pathlib import Path
import argparse,hashlib,io,json,math,subprocess,urllib.request
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline

START=datetime(2027,1,1,22,tzinfo=timezone.utc)
VERSION="regular-last10-h2h-v1"
PATH=Path("lab/data/nfl-last10-h2h.json")
DATA=Path("data")
SCHEDULE="https://github.com/nflverse/nflverse-data/releases/download/schedules/games.csv"
REF=np.array([22.,22.,0.,.5])
INPUT_FIELDS=("game_id","season","week","home","away","kickoff_utc","forecast_at_utc",
              "captured_at_utc","dk_at_utc","dk_total","dk_total_updated_at_utc",
              "dk_total_observed_at_utc","source","lock_status","projected_total",
              "projected_margin_home","predicted_winner")

def clock(): return datetime.now(timezone.utc)
def dt(x):
    try:
        t=datetime.fromisoformat(str(x).replace("Z","+00:00"))
        return t.astimezone(timezone.utc) if t.tzinfo else None
    except (ValueError,TypeError):return None
def num(x):return type(x) in (int,float) and math.isfinite(x)
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def read(path,default):return json.loads(path.read_text()) if path.exists() else default
def index(rows):
    groups=defaultdict(list)
    for r in rows:
        if isinstance(r,dict) and r.get("game_id"):groups[r["game_id"]].append(r)
    return {k:v[0] for k,v in groups.items() if len(v)==1}
def signature(r):return digest({k:r.get(k) for k in INPUT_FIELDS})
def window(kick,now):
    return bool(kick and kick>=START and kick-timedelta(minutes=30)<=now<=kick-timedelta(minutes=5))
def eligible(r,now):
    if r.get("source") not in ("DraftKings","ParlayAPI") or r.get("lock_status")!="official":return False
    if not all(type(r.get(k)) is int for k in ("season","week")) or not 1<=r["week"]<=18:return False
    kick,fore,cap,obs,quote=(dt(r.get(k)) for k in ("kickoff_utc","forecast_at_utc","captured_at_utc","dk_total_observed_at_utc","dk_total_updated_at_utc"))
    from live.pregame_capture_guard import QUOTE_MAX_AGE, LOCK_LEAD, LOCK_TOLERANCE
    if not all((kick,fore,cap,obs,quote)) or not window(kick,now):return False
    if not (kick-LOCK_LEAD-timedelta(minutes=90)<=fore<=cap<=now<kick
        and kick-LOCK_LEAD-LOCK_TOLERANCE<=cap<=kick-LOCK_LEAD+LOCK_TOLERANCE
        and kick-QUOTE_MAX_AGE<=obs<=cap and quote<=obs and obs-quote<=timedelta(hours=2)):return False
    if not all(r.get(k) for k in ("game_id","home","away")) or r["home"]==r["away"]:return False
    p,m,l=(r.get(k) for k in ("projected_total","projected_margin_home","dk_total"))
    return bool(all(num(x) for x in (p,m,l)) and 0<p<100 and abs(m)<=p and 0<l<100
        and m!=0 and r.get("predicted_winner")==r["home" if m>0 else "away"])

def features(schedule,season,week,asof):
    """Fit only completed prior weeks; current-week rows contribute zero score history."""
    s=schedule[(schedule.season>=2010)&(schedule.game_type=="REG")&((schedule.season<season)|((schedule.season==season)&(schedule.week<=week)))].copy()
    if s.empty or s.game_id.duplicated().any():return None
    s["kickoff"]=pd.to_datetime(s.gameday.astype(str)+" "+s.gametime.astype(str),format="%Y-%m-%d %H:%M",errors="coerce").dt.tz_localize("America/New_York",ambiguous="NaT",nonexistent="NaT").dt.tz_convert("UTC")
    prior=s[(s.season<season)|((s.season==season)&(s.week<week))]
    required=["home_score","away_score","home_rest","away_rest","div_game"]
    if prior.empty or prior[required].isna().any().any() or prior.kickoff.isna().any() or (prior.kickoff+pd.Timedelta(hours=8)>asof).any():return None
    if not np.isfinite(prior[required].to_numpy(float)).all():return None
    # Match the retrospective model: no target-week score can influence features.
    hist=defaultdict(list);pair=defaultdict(list);league=[];rows=[]
    def state(t,y):
        q=hist[t][-32:]
        if len(q)<4:return REF
        w=np.array([.65**(y-r[0]) for r in q]);x=np.array([r[1] for r in q])
        return (w@x+4*REF)/(w.sum()+4)
    def form(t,y):
        q=hist[t][-10:];base=state(t,y)
        if not q:return base
        w=np.array([.7**(y-r[0]) for r in q]);x=np.array([r[1] for r in q])
        return (w@x+3*base)/(w.sum()+3)
    def h2h(t,o,y):
        q=[r for r in pair[t,o][-6:] if r[0]>=y-3]
        if not q:return [0,0,0,0]
        w=np.array([.5**(y-r[0]) for r in q]);x=np.array([r[1] for r in q])
        return list(w@x/(w.sum()+5))+[min(1,w.sum()/5)]
    for (y,w),block in s.groupby(["season","week"],sort=True):
        pending=[]
        for g in block.itertuples():
            if pd.isna(g.kickoff) or not g.home_team or not g.away_team or pd.isna(g.div_game) or pd.isna(g.home_rest) or pd.isna(g.away_rest):continue
            h,a=g.home_team,g.away_team;H,A=state(h,y),state(a,y);hf,af=form(h,y),form(a,y)
            gm=float(np.mean(league[-272:])) if len(league)>10 else 44.
            def side(t,o,H,A,F,G,home):
                base=list(H)+list(A)+[home,int(g.div_game),int(g.roof=="dome"),float(g.home_rest-g.away_rest if home else g.away_rest-g.home_rest),gm,int(w)]
                return {"base":base,"both":base+list(F-H)+list(G-A)+h2h(t,o,y)}
            target=(y,w)==(season,week)
            rows.append({"game_id":g.game_id,"season":int(y),"week":int(w),"home":h,"away":a,"kickoff":g.kickoff.isoformat(),
                         "hs":None if target else float(g.home_score),"as":None if target else float(g.away_score),
                         "h":side(h,a,H,A,hf,af,1),"a":side(a,h,A,H,af,hf,0)})
            if not target:pending.append((h,a,g.home_score,g.away_score,(H[0]+A[1])/2+1,(A[0]+H[1])/2-1))
        for h,a,ph,pa,eh,ea in pending:
            for t,o,pf,allow,xp,xa in [(h,a,ph,pa,eh,ea),(a,h,pa,ph,ea,eh)]:
                hist[t].append((y,np.array([pf,allow,pf-allow,float(pf>allow)+.5*float(pf==allow)])))
                pair[t,o].append((y,np.array([pf-xp,allow-xa,float(pf>allow)-.5])))
            league.append(ph+pa)
    train=[r for r in rows if (r["season"],r["week"])<(season,week)]
    target=[r for r in rows if (r["season"],r["week"])==(season,week)]
    if len(train)!=len(prior) or not target or len(train)<250:return None
    return train,target

def prepare(schedule,season,week,asof):
    built=features(schedule,season,week,asof)
    if built is None:return {}
    train,target=built
    pred={}
    for k in ("base","both"):
        reg=make_pipeline(StandardScaler(),Ridge(alpha=100)).fit(
            np.array([r["h"][k] for r in train]+[r["a"][k] for r in train]),np.array([r["hs"] for r in train]+[r["as"] for r in train]))
        ph=reg.predict(np.array([r["h"][k] for r in target]));pa=reg.predict(np.array([r["a"][k] for r in target]))
        for i,r in enumerate(target):
            pred.setdefault(r["game_id"],{})[k]={"total":float(ph[i]+pa[i]),"margin":float(ph[i]-pa[i])}
    train_hash=digest(train)
    return {r["game_id"]:{**pred[r["game_id"]],"home":r["home"],"away":r["away"],"kickoff":r["kickoff"],
             "season":season,"week":week,"trained_before":[season,week],"train_games":len(train),"train_sha256":train_hash,
             "features_sha256":digest(r)} for r in target}
def overlay(old,new,base):return round(old+float(np.clip(.5*(new-base),-4.,4.)),8)
def freeze(records,locks,predictions,now,commit,raw_sha,generated):
    out=index(records)
    if len(out)!=len(records):raise ValueError("duplicate challenger record")
    for gid,r in index(locks).items():
        p=predictions.get(gid)
        if gid in out or not eligible(r,now) or not p or not dt(r["captured_at_utc"])<=generated<=now:continue
        if p.get("home")!=r["home"] or p.get("away")!=r["away"] or dt(p.get("kickoff"))!=dt(r["kickoff_utc"]) or p.get("trained_before")!=[r["season"],r["week"]]:continue
        if not commit or not raw_sha or not p.get("train_sha256") or not p.get("features_sha256"):continue
        reg={"total":r["projected_total"],"margin":r["projected_margin_home"]}
        candidate={k:overlay(reg[k],p["both"][k],p["base"][k]) for k in reg}
        if not all(num(v) for v in candidate.values()) or not 0<candidate["total"]<100 or abs(candidate["margin"])>candidate["total"]:continue
        out[gid]={"game_id":gid,"season":r["season"],"week":r["week"],"home":r["home"],"away":r["away"],"kickoff_utc":r["kickoff_utc"],
                  "forecast_at_utc":r["forecast_at_utc"],"lock_captured_at_utc":r["captured_at_utc"],"quote_observed_at_utc":r["dk_total_observed_at_utc"],
                  "quote_updated_at_utc":r["dk_total_updated_at_utc"],"quote_source":r["source"],"line":r["dk_total"],"regular":reg,"candidate":candidate,
                  "regular_winner":r["predicted_winner"],"candidate_winner":r["home"] if candidate["margin"]>0 else r["away"] if candidate["margin"]<0 else None,
                  "generated_at_utc":generated.isoformat(),"frozen_at_utc":now.isoformat(),"source_commit":commit,"source_schedule_sha256":raw_sha,
                  "lock_sha256":signature(r),"model":p,"version":VERSION}
    return sorted(out.values(),key=lambda r:(r["season"],r["week"],r["game_id"]))
def side(p,a,l):
    if a==l:return "push"
    if p==l:return "no_pick"
    return "hit" if (p-l)*(a-l)>0 else "miss"
def grade(records,locks,finals,now):
    out=[];ls=index(locks);fs=index(finals)
    for r in records:
        if "grade" in r:out.append(r);continue
        l=ls.get(r["game_id"]);f=fs.get(r["game_id"]);kick=dt(r.get("kickoff_utc"))
        if not l or not f or not kick or now<kick+timedelta(hours=5) or signature(l)!=r["lock_sha256"] or f.get("lock_status")!="official":out.append(r);continue
        if any(l.get(k)!=f.get(k) for k in ("game_id","season","week","home","away","kickoff_utc","forecast_at_utc","dk_at_utc","dk_total","projected_total","projected_margin_home")):out.append(r);continue
        h,a=f.get("home_score"),f.get("away_score")
        if not all(num(v) and 0<=v<=100 for v in (h,a)):out.append(r);continue
        actual={"total":h+a,"margin":h-a};g={"actual":actual,"graded_at":now.isoformat()}
        for k in actual:
            line=r["line"] if k=="total" else 0
            g[k]={"regular_result":side(r["regular"][k],actual[k],line),"candidate_result":side(r["candidate"][k],actual[k],line),
                  "regular_error":abs(r["regular"][k]-actual[k]),"candidate_error":abs(r["candidate"][k]-actual[k])}
        out.append({**r,"grade":g})
    return out
def summary(records):
    out={}
    for k in ("total","margin"):
        g=[r["grade"][k] for r in records if "grade" in r]; paired=[v for v in g if v["regular_result"] in ("hit","miss") and v["candidate_result"] in ("hit","miss")]
        out["winner" if k=="margin" else k]={"frozen":len(records),"graded":len(g),"pending":len(records)-len(g),"pushes":sum(v["regular_result"]=="push" for v in g),
            "paired_decisions":len(paired),"regular_hits":sum(v["regular_result"]=="hit" for v in paired),"candidate_hits":sum(v["candidate_result"]=="hit" for v in paired),
            "regular_no_picks":sum(v["regular_result"]=="no_pick" for v in g),"candidate_no_picks":sum(v["candidate_result"]=="no_pick" for v in g),
            "regular_mae":round(float(np.mean([v["regular_error"] for v in g])),4) if g else None,"candidate_mae":round(float(np.mean([v["candidate_error"] for v in g])),4) if g else None}
    return out
def payload(records):
    return {"version":VERSION,"research_only":True,"automatic_promotion":False,"records":records,"summary":summary(records),
            "weekly":[{"season":y,"week":w,"summary":summary([r for r in records if (r["season"],r["week"])==(y,w)])} for y,w in sorted({(r["season"],r["week"]) for r in records})]}
def main():
    p=argparse.ArgumentParser();p.add_argument("--before-publish",action="store_true");args=p.parse_args()
    prev=read(PATH,{"records":[]});records=prev["records"]; now=clock()
    if args.before_publish:
        try:old=json.loads(subprocess.check_output(["git","show",f"HEAD:{PATH}"],text=True,stderr=subprocess.DEVNULL))["records"]
        except subprocess.CalledProcessError:old=[]
        committed=set(index(old));records=[r for r in records if r["game_id"] in committed or window(dt(r["kickoff_utc"]),now)]
    else:
        locks=read(DATA/"game-official-pregame-locks.json",{})["records"];finals=read(DATA/"game-official-results.json",{})["rows"]
        existing=index(records)
        candidates=[r for r in index(locks).values() if r["game_id"] not in existing and eligible(r,now)]
        if candidates:
            try:
                with urllib.request.urlopen(SCHEDULE,timeout=25) as f:raw=f.read()
                source_hash=hashlib.sha256(raw).hexdigest();schedule=pd.read_csv(io.BytesIO(raw),low_memory=False)
                pred={}
                for y,w in sorted({(r["season"],r["week"]) for r in candidates}):pred.update(prepare(schedule,y,w,now))
                generated=clock();commit=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
                records=freeze(records,locks,pred,clock(),commit,source_hash,generated)
            except (OSError,ValueError,KeyError,TypeError) as exc:print("Prior schedule unavailable; no new receipts:",type(exc).__name__)
        records=grade(records,locks,finals,clock())
    report=payload(records)
    if report!=prev:PATH.parent.mkdir(parents=True,exist_ok=True);PATH.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    print("Research only:",len(records),"immutable pregame challenger records")

if __name__=="__main__":main()
