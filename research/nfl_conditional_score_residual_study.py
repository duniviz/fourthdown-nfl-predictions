"""Research only: prior-week conditional joint score residual distributions."""
import math,json
from collections import defaultdict
import numpy as np
import pandas as pd
from research.nfl_drive_event_study import (load_data, Fit, seed, evaluate, aggregate, verified_archives,
        DRAWS, FIRST_TEST, HALFLIFE, number)
from research.nfl_overtime_blend_study import baseline, center_of_drive, valid_ml, paired

METHODS=("fixed_normal","empirical_global","empirical_binned","gaussian_binned")
TUNE_YEAR=2023
def orientation(center):
    return center[0]>=center[1]
def bucket(center):
    t=float(sum(center));m=abs(center[0]-center[1])
    return (0 if t<42 else 1 if t<48 else 2,0 if m<3 else 1 if m<7 else 2)
class ResidualFit:
    def __init__(self,history,idx):
        # History includes predictions made before each game. Freeze residual
        # distribution training to completed prior seasons only; no outcomes
        # from the current evaluation season enter the residual fit.
        old=[x for x in history if (x[0]-1)//18 < (idx-1)//18]
        assert len(old)>0 and all((x[0]-1)//18 < (idx-1)//18 for x in old)
        self.z=np.array([x[2] for x in old])
        self.b=np.array([x[1] for x in old])
        self.w=np.power(.5,np.array([x[0]-idx for x in old])/HALFLIFE)
        self.global_w=self.w/self.w.sum()
    def weights(self,center,conditional):
        if not conditional:return self.global_w
        mask=np.all(self.b==bucket(center),axis=1)
        mass=float(self.w[mask].sum())
        if not mass:return self.global_w
        # 100 effective prior games of global shrinkage, set before 2023 tuning.
        strength=mass/(mass+100)
        return (1-strength)*self.global_w+strength*(self.w*mask/mass)
    def draws(self,center,label,method):
        center=np.asarray(center,float)
        w=self.weights(center,method!="empirical_global")
        # Residuals oriented favorite/underdog and centered at zero before
        # adding back the unchanged home/away score prediction.
        avg=w@self.z
        z=self.z-avg
        rng=np.random.default_rng(seed(label+"|"+method))
        if method=="gaussian_binned":
            cov=(z.T*w)@z
            # Symmetric PSD covariance with a 1-point lower variance floor.
            eig,vec=np.linalg.eigh(cov)
            cov=(vec*np.maximum(eig,1))@vec.T
            raw=rng.multivariate_normal([0,0],cov,size=DRAWS)
        else:
            raw=z[rng.choice(len(z),size=DRAWS,p=w)]
        if not orientation(center):raw=raw[:,::-1]
        return np.rint(center+raw).clip(0).astype(int)
def record(g,draw,s,t):
    r=evaluate(draw,g,s,t);r["season"]=g.season;r["week"]=g.week
    return r
def select(tune):
    def obj(name):return np.mean([r[k+"_brier"] for r in tune[name] for k in ("winner","spread","total") if k+"_brier" in r])
    def total(name):return np.mean([r["total_brier"] for r in tune[name] if "total_brier" in r])
    def hit(name):return np.mean([r["total_pick"] for r in tune[name] if r.get("total_pick") is not None])
    return {"all_brier":min(METHODS,key=obj),"total_brier":min(METHODS,key=total),"total_hit":max(METHODS,key=hit)}
def run_residual(cache=None):
    gs,ds,excluded=load_data(cache);archives=verified_archives(gs)
    print("Loaded",len(gs),len(ds),"completed games/drives; archived",len(archives),flush=True)
    history=[];tune=defaultdict(list);hold=defaultdict(list);reg=defaultdict(list);ml=defaultdict(list)
    selection=None
    for idx,current in gs[gs.season>=2022].groupby("idx",sort=True):
        fit=Fit(gs,ds,idx)
        y,w=int(current.season.iloc[0]),int(current.week.iloc[0])
        residual=ResidualFit(history,idx) if history and y>=TUNE_YEAR else None
        if y>=FIRST_TEST and selection is None:
            selection=select(tune);print("2023-only selected:",selection,flush=True)
        batch=[]
        for g in current.itertuples(index=False):
            center=center_of_drive(fit,g)
            observed=np.asarray([g.h,g.a])-center
            if not orientation(center):observed=observed[::-1]
            batch.append((idx,bucket(center),observed))
            if residual is None:continue
            s=-float(g.spread) if g.spread is not None and np.isfinite(g.spread) else None
            t=float(g.total) if g.total is not None and np.isfinite(g.total) else None
            b=record(g,baseline(center,g.id),s,t)
            for method in METHODS:
                a=b if method=="fixed_normal" else record(g,residual.draws(center,g.id,method),s,t)
                if y==TUNE_YEAR:tune[method].append(a)
                elif y>=FIRST_TEST:hold[method].append((b,a))
            if y<TUNE_YEAR+1 or g.id not in archives:continue
            r=archives[g.id];s=number(r.get("dk_home_spread"));t=number(r.get("dk_total"))
            for isml,target in ((False,[r["projected_home_score"],r["projected_away_score"]]),(True,valid_ml(r))):
                if target is None:continue
                b=record(g,baseline(target,g.id,ml=isml,kickoff=r["kickoff_utc"]),s,t)
                for method in METHODS:
                    a=b if method=="fixed_normal" else record(g,residual.draws(target,g.id+("|ml" if isml else "|regular"),method),s,t)
                    (ml if isml else reg)[method].append((b,a))
        # Only after all games of this week, add them as future training residuals.
        history.extend(batch)
        if w in (1,10,15,18):print("Finished",y,w,flush=True)
    result={"method":"Fixed current normal vs prior-season mean-centered joint empirical or conditional covariance residuals; unchanged prior-score centers",
        "games_loaded":len(gs),"drives_loaded":len(ds),"excluded_games":len(excluded),"training_forecast_start":2022,
        "tune_year":TUNE_YEAR,"selected":selection,"draws_per_game":DRAWS,
        "tune":{k:aggregate(v) for k,v in tune.items()},
        "holdout":{k:paired(v) for k,v in hold.items()},
        "by_season":{str(y):{k:paired([(b,a) for b,a in v if b["season"]==y]) for k,v in hold.items()} for y in range(FIRST_TEST,2027)},
        "archive_regular":{k:paired(v) for k,v in reg.items()},"archive_ml":{k:paired(v) for k,v in ml.items()}}
    print("RESULT_JSON="+json.dumps(result,allow_nan=False),flush=True)
    return result
if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser();p.add_argument("--cache");args=p.parse_args();run_residual(args.cache)
