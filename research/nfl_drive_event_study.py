"""Research only: chronological NFL drive-event distributions; never update forecasts or locks.

Public nflverse PBP (CC BY 4.0): https://github.com/nflverse/nflverse-data/releases/tag/pbp
Study notes: research/nfl-drive-event-study-2026-12-27.md
"""
import argparse, concurrent.futures, hashlib, io, json, math, urllib.request
from pathlib import Path
from collections import defaultdict
from datetime import datetime, timezone
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from scipy.optimize import root

DRAWS=10_000
SEASONS=range(2021,2027)
FIRST_TEST=2024
THROUGH_2026_WEEK=15
HALFLIFE=18
DRIVE_PRIOR=40
GAME_PRIOR=10
PBP_URL="https://github.com/nflverse/nflverse-data/releases/download/pbp/play_by_play_{season}.parquet"
REPO="https://raw.githubusercontent.com/duniviz/fourthdown-nfl-predictions/main/data/"
COLS=["game_id","season_type","week","home_team","away_team","game_date","play_id","qtr",
      "posteam","fixed_drive","fixed_drive_result","total_home_score","total_away_score",
      "home_score","away_score","spread_line","total_line"]
def download(url):
    with urllib.request.urlopen(url,timeout=120) as r: return r.read()
def seed(label):
    return int.from_bytes(hashlib.sha256(str(label).encode()).digest()[:8],"big")
def ordinal(season,week): return season*18+week
def points(x):
    return int(x) if np.isfinite(x) and x>=0 and x==int(x) else None
def number(x):
    try:
        x=float(x)
        return x if math.isfinite(x) else None
    except (TypeError,ValueError): return None

def season_data(year,cache=None):
    path=Path(cache)/f"{year}.parquet" if cache else None
    raw=path.read_bytes() if path and path.exists() else download(PBP_URL.format(season=year))
    table=pq.read_table(io.BytesIO(raw),columns=COLS)
    pb=table.to_pandas()
    pb=pb[pb.season_type.eq("REG")]
    if year==2026: pb=pb[pb.week<=THROUGH_2026_WEEK]
    games=[];drives=[];excluded=[]
    for gid, g in pb.groupby("game_id",sort=False):
        g=g.sort_values("play_id").copy()
        home,away=g.home_team.dropna().iloc[0],g.away_team.dropna().iloc[0]
        w=int(g.week.iloc[0]); idx=ordinal(year,w)
        hs=points(g.home_score.dropna().iloc[0]) if g.home_score.notna().any() else None
        as_=points(g.away_score.dropna().iloc[0]) if g.away_score.notna().any() else None
        h=g.total_home_score.ffill().fillna(0).to_numpy();a=g.total_away_score.ffill().fillna(0).to_numpy()
        dh=np.diff(h,prepend=0);da=np.diff(a,prepend=0)
        if hs is None or as_ is None or h[-1]!=hs or a[-1]!=as_:
            excluded.append((gid,"incomplete or mismatched final score")); continue
        g["dh"]=dh;g["da"]=da
        if g.loc[g.fixed_drive.isna(),["dh","da"]].to_numpy().sum()!=0:
            excluded.append((gid,"scoring play without fixed drive"));continue
        current=[];bad=False
        for _,d in g[g.fixed_drive.notna()].groupby("fixed_drive"):
            team=d.posteam.dropna()
            hp,ap=int(d.dh.sum()),int(d.da.sum())
            # Replay review/timeouts can briefly reverse a score on a play.
            # Accept corrections that reconcile within a drive, not negative
            # scores crossing drive boundaries or implausible >8-point drives.
            if min(hp,ap)<0 or max(hp,ap)>8:bad=True;continue
            if team.empty:
                if hp or ap: bad=True
                continue
            # The fixed drive owner is the first identified possession; PAT and
            # return scores are included in actual drive score deltas.
            team=team.iloc[0]
            if team not in (home,away):bad=True;continue
            label=d.fixed_drive_result.dropna()
            label=str(label.iloc[0]) if not label.empty else "Unclassified"
            quarters=d.qtr.dropna()
            if quarters.empty:bad=True;continue
            ot=bool(quarters.iloc[0]>=5)
            own,opp=(hp,ap) if team==home else (ap,hp)
            current.append((idx,gid,team,away if team==home else home,team==home,label,own,opp,ot,hp,ap))
        if bad or sum(x[9] for x in current)!=hs or sum(x[10] for x in current)!=as_:
            excluded.append((gid,"unassigned drive scoring"));continue
        nh=sum(x[4] and not x[8] for x in current);na=sum(not x[4] and not x[8] for x in current)
        if nh<4 or na<4:
            excluded.append((gid,"implausible incomplete possessions"));continue
        hd=sum(x[9] for x in current if x[8]);ad=sum(x[10] for x in current if x[8])
        if (hd or ad) and hs-hd!=as_-ad:
            excluded.append((gid,"overtime without regulation tie"));continue
        games.append((idx,year,w,gid,home,away,hs,as_,nh,na,hd,ad,bool(g.qtr.ge(5).any()),
                      number(g.spread_line.iloc[0]),number(g.total_line.iloc[0]),str(g.game_date.iloc[0])))
        drives.extend(x[:8] for x in current if not x[8])
    return games,drives,excluded

def load_data(cache=None):
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        payload=list(pool.map(lambda y:season_data(y,cache),SEASONS))
    gs=pd.DataFrame([x for p in payload for x in p[0]],columns=["idx","season","week","id","home","away","h","a","nh","na","ot_h","ot_a","ot","spread","total","date"])
    ds=pd.DataFrame([x for p in payload for x in p[1]],columns=["idx","id","team","opp","home","event","own","other"])
    return gs,ds,[x for p in payload for x in p[2]]

class Fit:
    def __init__(self,games,drives,idx):
        self.g=games[games.idx<idx]
        d=drives[drives.idx<idx]
        assert len(self.g)>0 and (self.g.idx<idx).all() and (d.idx<idx).all()
        cats=sorted(set(zip(d.event,d.own,d.other)))
        cat={c:i for i,c in enumerate(cats)}
        self.out=np.array([[a,b] for _,a,b in cats],float)
        self.events=[c[0] for c in cats]
        k=np.array([cat[c] for c in zip(d.event,d.own,d.other)])
        w=np.power(.5,(idx-d.idx.to_numpy())/HALFLIFE)
        def dist(mask,prior=None,strength=DRIVE_PRIOR):
            count=np.bincount(k[mask],weights=w[mask],minlength=len(cats)).astype(float)
            count+=.05 if prior is None else strength*prior
            return count/count.sum()
        self.league=dist(np.ones(len(d),bool));self.hloc=dist(d.home.to_numpy(),self.league,200)
        self.aloc=dist(~d.home.to_numpy(),self.league,200)
        teams=set(d.team)|set(d.opp)
        self.off={t:dist(d.team.eq(t).to_numpy(),self.league) for t in teams}
        self.defn={t:dist(d.opp.eq(t).to_numpy(),self.league) for t in teams}
        g=self.g
        self.gw=np.power(.5,(idx-g.idx.to_numpy())/HALFLIFE)
        self.driveavg=np.array([np.average(g.nh,weights=self.gw),np.average(g.na,weights=self.gw)])
        two=pd.concat([pd.DataFrame({"team":g.home,"opp":g.away,"n":g.nh,"points":g.h,"allowed":g.a,"w":self.gw}),
                       pd.DataFrame({"team":g.away,"opp":g.home,"n":g.na,"points":g.a,"allowed":g.h,"w":self.gw})],ignore_index=True)
        league_drives=float(np.average(two.n,weights=two.w));league_pts=float(np.average(two.points,weights=two.w))
        def avg(field,group):
            return {t:(float(np.dot(x[field],x.w))+GAME_PRIOR*(league_drives if field=="n" else league_pts))/(x.w.sum()+GAME_PRIOR) for t,x in two.groupby(group)}
        self.off_n=avg("n","team");self.def_n=avg("n","opp");self.league_n=league_drives
        self.off_pts=avg("points","team");self.def_pts=avg("allowed","team");self.league_pts=league_pts
        self.pace=np.column_stack([g.nh,g.na])-self.driveavg
        self.weights=self.gw/self.gw.sum()
        # Empirical overtime increments for regulation ties, symmetrized to
        # avoid over-interpreting the small number of prior OT coin flips.
        ot=g[g.ot]
        era=ot[ot.season>=2025] if idx>=ordinal(2025,1) else ot[ot.season<2025]
        if len(era)>=20: ot=era
        self.ot=np.array(list(zip(ot.ot_h,ot.ot_a))+list(zip(ot.ot_a,ot.ot_h)),dtype=int).reshape(-1,2)
    def probs(self,team,opp,home):
        # Regularized multiplicative offensive/defensive/location factors,
        # normalized over only event outcomes observed in prior weeks.
        p=self.off.get(team,self.league)*self.defn.get(opp,self.league)*(self.hloc if home else self.aloc)/(self.league**2)
        return p/p.sum()
    def volumes(self,h,a,rng,n):
        avg=lambda team,opp: .5*(self.off_n.get(team,self.league_n)+self.def_n.get(opp,self.league_n))
        mean=np.array([avg(h,a),avg(a,h)])+self.driveavg-self.driveavg.mean()
        residual=self.pace[rng.choice(len(self.pace),size=n,p=self.weights)]
        counts=np.rint(mean+residual).astype(int).clip(4,20)
        return counts
    def score_history(self,h,a):
        hfa=.6 # fixed prior, not tuned on held-out years
        return np.array([.5*(self.off_pts.get(h,self.league_pts)+self.def_pts.get(a,self.league_pts))+hfa,
                         .5*(self.off_pts.get(a,self.league_pts)+self.def_pts.get(h,self.league_pts))-hfa])
    def simulate(self,g,anchor=None,n=DRAWS):
        rng=np.random.default_rng(seed(g.id+("|anchor" if anchor is not None else "|drive")))
        nh_na=self.volumes(g.home,g.away,rng,n)
        p_h=self.probs(g.home,g.away,True);p_a=self.probs(g.away,g.home,False)
        x=self.out
        mean=lambda ph,pa: nh_na.mean(axis=0)[0]*(ph@x)+nh_na.mean(axis=0)[1]*(pa@x) [::-1]
        # Compare identical forecast centers when testing distribution alone.
        if anchor is not None:
            def tilt(base,lam,rev=False):
                logw=np.log(base)+(x[:,::-1] if rev else x)@lam
                y=np.exp(logw-logw.max());return y/y.sum()
            target=np.asarray(anchor,float)
            sol=root(lambda lam: mean(tilt(p_h,lam),tilt(p_a,lam,True))-target,[0.,0.])
            if not sol.success or np.max(np.abs(sol.fun))>1e-4:
                raise ValueError(f"cannot anchor {g.id}: {sol.message}")
            p_h,p_a=tilt(p_h,sol.x),tilt(p_a,sol.x,True)
        center=mean(p_h,p_a)
        score=np.zeros((n,2),dtype=int)
        for side,p in enumerate((p_h,p_a)):
            for count in np.unique(nh_na[:,side]):
                mask=nh_na[:,side]==count
                summ=rng.multinomial(count,p,size=int(mask.sum()))@x
                score[mask]+=summ.astype(int)[:,::-1] if side else summ.astype(int)
        # No future drive fields or game state. If tied in regulation, resample
        # overtime points from prior ties, allowing actual no-score ties.
        tied=score[:,0]==score[:,1]
        if tied.any() and len(self.ot):
            score[tied]+=self.ot[rng.integers(len(self.ot),size=int(tied.sum()))]
        return score,center,float(nh_na.mean()),float((nh_na[:,0]+nh_na[:,1]).std())

def normal(center,label,n=DRAWS,ot=None):
    rng=np.random.default_rng(seed(label+"|normal"))
    pace=rng.normal(0,3,size=(n,1))
    score=np.rint(np.asarray(center)+pace+rng.normal(0,10,size=(n,2))).clip(0).astype(int)
    if ot is not None and len(ot):
        tied=score[:,0]==score[:,1]
        score[tied]+=ot[rng.integers(len(ot),size=int(tied.sum()))]
    return score
def probs3(x):
    return np.array([(x<0).mean(),(x==0).mean(),(x>0).mean()])
def outcome(x): return 0 if x<0 else 2 if x>0 else 1
def crps(draws,actual):
    z=np.sort(draws);n=len(z)
    # E|X-y| - .5 E|X-X'| using all sampled observations.
    return float(np.mean(np.abs(z-actual))-np.dot(np.arange(1,n+1)*2-n-1,z)/(n*n))
def evaluate(draw,g,spread,total):
    m=draw[:,0]-draw[:,1];t=draw.sum(axis=1);actual_m=g.h-g.a;actual_t=g.h+g.a
    row={"mae_margin":abs(float(m.mean())-actual_m),"mae_total":abs(float(t.mean())-actual_t),
         "mae_team":float(np.abs(draw.mean(axis=0)-[g.h,g.a]).mean()),
         "crps_margin":crps(m,actual_m),"crps_total":crps(t,actual_t),
         "interval_80":float(np.quantile(t,.1)<=actual_t<=np.quantile(t,.9)),
         "interval_width":float(np.quantile(t,.9)-np.quantile(t,.1)),
         "mean_total":float(t.mean()),"actual_total":actual_t,
         "predicted_tie":float((m==0).mean()),"actual_tie":float(actual_m==0),
         "predicted_home_median":float(np.median(draw[:,0])),"predicted_away_median":float(np.median(draw[:,1]))}
    for key,dist,y in (("winner",m,actual_m),("spread",m+spread,actual_m+spread) if spread is not None else ("spread",None,None),
                       ("total",t-total,actual_t-total) if total is not None else ("total",None,None)):
        if dist is None:continue
        p=probs3(dist);target=outcome(y)
        row[key+"_brier"]=float(np.sum((p-np.eye(3)[target])**2))
        row[key+"_push_prob"]=float(p[1]);row[key+"_push_actual"]=float(target==1)
        row[key+"_pick"]=None if target==1 or p[0]==p[2] else float((p[2]>p[0])==(target==2))
        row[key+"_confidence"]=float(max(p[0],p[2]))
        row[key+"_prob_positive"]=float(p[2]);row[key+"_actual_positive"]=float(target==2)
        row[key+"_hit_any"]=float((p[2]>p[0])==(target==2)) if target!=1 and p[2]!=p[0] else None
    return row
def aggregate(frames):
    d=pd.DataFrame(frames)
    result={"games":len(d)}
    for key in ("mae_margin","mae_total","mae_team","crps_margin","crps_total","interval_80","interval_width","mean_total","actual_total",
                "predicted_tie","actual_tie","winner_brier","spread_brier","total_brier","winner_pick","spread_pick","total_pick",
                "spread_push_prob","spread_push_actual","total_push_prob","total_push_actual"):
        if key in d: result[key]=round(float(d[key].mean()),5) if d[key].notna().any() else None
    for kind in ("winner","spread","total"):
        if kind+"_pick" in d:
            result[kind+"_n"]=int(d[kind+"_pick"].notna().sum())
            result[kind+"_hits"]=int(d[kind+"_pick"].fillna(0).sum())
            p=d[kind+"_prob_positive"];a=d[kind+"_actual_positive"]
            ok=p.notna()&a.notna();bins=np.minimum(9,np.floor(p[ok]*10)).astype(int)
            err=0.
            for b in range(10):
                mask=bins.eq(b)
                if mask.any():err+=float(mask.mean()*abs(p[ok][mask].mean()-a[ok][mask].mean()))
            result[kind+"_ece_10bins"]=round(err,5)
    # ECE uses the positive-side marginal probability (including pushes).
    return result
def verified_archives(gs):
    try:
        locks=json.loads(download(REPO+"game-official-pregame-locks.json"))["records"]
        finals=json.loads(download(REPO+"game-official-results.json"))["rows"]
    except Exception as e:
        print("Archive unavailable:",type(e).__name__,flush=True);return {}
    def dt(s):
        try:return datetime.fromisoformat(str(s).replace("Z","+00:00"))
        except (ValueError,TypeError):return None
    final={r["game_id"]:r for r in finals if r.get("lock_status")=="official"}
    eligible={}
    for r in locks:
        f=final.get(r.get("game_id"));k=dt(r.get("kickoff_utc"));fc=dt(r.get("forecast_at_utc"));cap=dt(r.get("captured_at_utc"));q=dt(r.get("dk_at_utc"))
        if not f or r.get("source")!="DraftKings" or r.get("lock_status")!="official" or not all((k,fc,cap,q)) or not fc<=cap<k or not q<=cap:continue
        if any(r.get(z)!=f.get(z) for z in ("home","away","kickoff_utc","forecast_at_utc","dk_home_spread","dk_total")):continue
        h=number(r.get("projected_home_score"));a=number(r.get("projected_away_score"))
        if h is None or a is None:continue
        match=gs[gs.id.eq(r["game_id"])]
        if len(match)!=1 or int(match.iloc[0].h)!=f.get("home_score") or int(match.iloc[0].a)!=f.get("away_score"):continue
        eligible[r["game_id"]]=r
    return eligible
def market_lock_probs(r,kind):
    ev=r.get("pregame_simulation") or {}
    if ev.get("draws")!=DRAWS or ev.get("method")!="nfl-matchup-panel-v1":return None
    parse=lambda s: datetime.fromisoformat(str(s).replace("Z","+00:00"))
    try:
        f,cap,k,sim,saved=(parse(x) for x in (r["forecast_at_utc"],r["captured_at_utc"],r["kickoff_utc"],ev["regular_simulated_at"],ev["saved_at"]))
        if parse(ev["forecast_at"])!=f or not f<=sim<=saved<k or not f<=cap<=saved:return None
    except (ValueError,KeyError,TypeError):return None
    c=ev.get("models",{}).get("regular",{}).get(kind)
    keys=["under","push","over"] if kind=="total" else ["away","push","home"]
    if not c or any(type(c.get(k)) is not int or c[k]<0 for k in keys) or sum(c[k] for k in keys)!=DRAWS:return None
    if kind in ("total","spread"):
        field="dk_total" if kind=="total" else "dk_home_spread"
        q=ev.get("quotes",{}).get(kind,{})
        if q.get("value")!=r.get(field) or not q.get("quoted") or not q.get("observed"):return None
        parse=lambda s: datetime.fromisoformat(str(s).replace("Z","+00:00"))
        try:
            if parse(q["quoted"])!=parse(r[field+"_updated_at_utc"]) or parse(q["observed"])!=parse(r[field+"_observed_at_utc"]):return None
        except (ValueError,KeyError,TypeError):return None
    return np.array([c[k]/DRAWS for k in keys])

def run(cache=None):
    gs,ds,excluded=load_data(cache)
    print("PBP",len(gs),"games",len(ds),"regulation drives",len(excluded),"excluded",flush=True)
    archives=verified_archives(gs)
    print("Official archived matched games",len(archives),flush=True)
    broad=defaultdict(list); ar=defaultdict(list); frozen=defaultdict(list); examples=[]
    hold=gs[gs.season>=FIRST_TEST]
    for idx,current in hold.groupby("idx",sort=True):
        fit=Fit(gs,ds,idx)
        for g in current.itertuples(index=False):
            score,center,nd,sd=fit.simulate(g)
            s=-float(g.spread) if g.spread is not None and np.isfinite(g.spread) else None
            t=float(g.total) if g.total is not None and np.isfinite(g.total) else None
            for name,draw in (("drive",score),("normal_same_center",normal(center,g.id)),("normal_same_center_ot",normal(center,g.id,ot=fit.ot)),("normal_score_history",normal(fit.score_history(g.home,g.away),g.id+"|history"))):
                r=evaluate(draw,g,s,t);r["season"]=g.season;broad[name].append(r)
            lock=archives.get(g.id)
            if lock:
                target=[lock["projected_home_score"],lock["projected_away_score"]]
                anchored,ac,_,_=fit.simulate(g,target)
                nrm=normal(target,g.id+"|archived")
                s=number(lock.get("dk_home_spread"));t=number(lock.get("dk_total"))
                for name,draw in (("drive_same_archived_center",anchored),("normal_same_archived_center",nrm),("normal_same_archived_center_ot",normal(target,g.id+"|archived",ot=fit.ot))):
                    r=evaluate(draw,g,s,t);r["season"]=g.season;ar[name].append(r)
                # Compare truly saved exact receipt probabilities, on paired markets only.
                for kind in ("winner","spread","total"):
                    p=market_lock_probs(lock,kind)
                    y=g.h-g.a if kind=="winner" else g.h-g.a+s if kind=="spread" and s is not None else g.h+g.a-t if kind=="total" and t is not None else None
                    if p is None or y is None:continue
                    dist=anchored[:,0]-anchored[:,1] if kind=="winner" else anchored[:,0]-anchored[:,1]+s if kind=="spread" else anchored.sum(axis=1)-t
                    pp=probs3(dist);actual=np.eye(3)[outcome(y)]
                    frozen[kind].append({"frozen_brier":float(np.sum((p-actual)**2)),"drive_replay_brier":float(np.sum((pp-actual)**2)),
                                         "actual_push":float(y==0),"frozen_push_prob":float(p[1]),"drive_push_prob":float(pp[1])})
                if len(examples)<2:
                    examples.append({"id":g.id,"actual":[g.h,g.a],"saved_center":target,"dk_spread":s,"dk_total":t,
                                     "drive_median":np.median(anchored,axis=0).tolist(),"drive_total_percentiles":np.percentile(anchored.sum(axis=1),[10,50,90]).tolist(),
                                     "normal_total_percentiles":np.percentile(nrm.sum(axis=1),[10,50,90]).tolist(),"draws":DRAWS})
        if int(current.week.iloc[0]) in (1,10,15,18): print("Finished",int(current.season.iloc[0]),int(current.week.iloc[0]),flush=True)
    result={"source":"nflverse public PBP parquet, derived completed regulation fixed drives and reconciled score deltas","years":list(SEASONS),
            "first_holdout":FIRST_TEST,"through_2026_week":THROUGH_2026_WEEK,"draws":DRAWS,"games_loaded":len(gs),"drives_loaded":len(ds),
            "excluded_count":len(excluded),"excluded_reasons":pd.Series([x[1] for x in excluded],dtype=str).value_counts().to_dict(),
            "game_counts_by_season":gs.groupby("season").size().to_dict(),"holdout":{k:aggregate(v) for k,v in broad.items()},
            "by_season":{str(y):{k:aggregate([r for r in v if r["season"]==y]) for k,v in broad.items()} for y in range(FIRST_TEST,2027)},
            "archived":{k:aggregate(v) for k,v in ar.items()},"official_exact_receipt_pairs":{k:{"n":len(v),**pd.DataFrame(v).mean().round(5).to_dict()} for k,v in frozen.items()},
            "examples":examples}
    print("RESULT_JSON="+json.dumps(result,allow_nan=False),flush=True)
    return result
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--cache");args=p.parse_args();run(args.cache)
