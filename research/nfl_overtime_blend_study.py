"""Research-only paired test of the existing NFL simulation with empirical OT outcomes.

No historical locks are altered. Uses the exact existing Python regular-score RNG
and browser ML RNG, and does not change any score center or regulation draw.
"""
import hashlib, math, random
from collections import defaultdict
import numpy as np
import pandas as pd
from datetime import datetime
from scipy.stats import beta,binomtest
from research.nfl_drive_event_study import (load_data, Fit, seed, ordinal, verified_archives,
        evaluate, aggregate, market_lock_probs, probs3, DRAWS, FIRST_TEST, number)

def baseline(center,label,ml=False,kickoff=None):
    home,away=map(float,center)
    score=np.empty((DRAWS,2),dtype=np.int16)
    if not ml:
        # Same algorithm and seed as live/simulate.py.
        rng=random.Random(int(hashlib.sha256(label.encode()).hexdigest()[:16],16))
        for i in range(DRAWS):
            pace=rng.gauss(0,3)
            score[i]=(max(0,round(rng.gauss(home+pace,10))),max(0,round(rng.gauss(away+pace,10))))
    else:
        # Same FNV/Mulberry32/Box-Muller and Math.round semantics as
        # assets/fd-nfl-simulation.js (game id and kickoff are ASCII).
        mask=(1<<32)-1
        h=2166136261
        for c in f"{label}|{kickoff}|ml-v1": h=((h^ord(c))*16777619)&mask
        def uniform():
            nonlocal h
            h=(h+0x6d2b79f5)&mask
            t=((h^(h>>15))*(1|h))&mask
            t=(t^((t+((t^(t>>7))*(61|t)))&mask))&mask
            return ((t^(t>>14))&mask)/4294967296
        def norm():return math.sqrt(-2*math.log(1-uniform()))*math.cos(2*math.pi*uniform())
        for i in range(DRAWS):
            pace=3*norm()
            score[i]=(max(0,math.floor(home+pace+10*norm()+.5)),max(0,math.floor(away+pace+10*norm()+.5)))
    return score

def overtime_prior(games,idx):
    # 2025 regular season changed: both teams have a possession opportunity,
    # still limited to 10 minutes. Use same-era OT whenever available, with
    # past-regime prior weighted to eight games only in the new era.
    hist=games[(games.idx<idx)&games.ot]
    new=idx>=ordinal(2025,1)
    same=hist[hist.season.ge(2025) if new else hist.season.lt(2025)]
    old=hist[hist.season.lt(2025)] if new else hist.iloc[:0]
    # Weight the prior era as eight effective games, not the full old history.
    old_w=min(1.0,8/len(old)) if len(old) else 0.
    both=pd.concat([same,old],ignore_index=True)
    w=np.r_[np.ones(len(same)),np.full(len(old),old_w)]
    vals=np.array(list(zip(both.ot_h,both.ot_a))+list(zip(both.ot_a,both.ot_h)),dtype=int).reshape(-1,2)
    w=np.r_[w,w]
    return vals,w/w.sum() if len(w) else w,(len(same),len(old))

def add_ot(score,label,prior):
    # Separate RNG: not modifying the old seed or altering untouched draws.
    arr=score.copy();tied=arr[:,0]==arr[:,1];vals,w,_=prior
    if tied.any() and len(vals):
        rng=np.random.default_rng(seed(label+"|overtime-challenger-v1"))
        arr[tied]+=vals[rng.choice(len(vals),int(tied.sum()),p=w)]
    return arr

def valid_ml(r):
    def dt(s):
        try:return datetime.fromisoformat(str(s).replace("Z","+00:00"))
        except (ValueError,TypeError):return None
    k,fc,cap=(dt(r.get(z)) for z in ("kickoff_utc","forecast_at_utc","captured_at_utc"))
    if not all((k,fc,cap)):return None
    out={}
    for key in ("game_margin_home","game_total"):
        e=r.get("game_ml_card_evidence",{}).get(key,{})
        c=(e.get("selected") or {}).get("model");candidate=number((e.get("predictions") or {}).get(c))
        ga,pa=dt(e.get("generated_at_utc")),dt(e.get("published_at_utc"))
        if candidate is None or not ga or not pa or not fc<=ga<=pa<=cap<k or e.get("game_id")!=r.get("game_id") or e.get("player_id")!="GAME" or e.get("market")!=key or dt(e.get("source_forecast_at_utc"))!=fc or dt(e.get("kickoff_utc"))!=k or not e.get("source_commit"):
            return None
        out[key]=candidate
    m,t=out["game_margin_home"],out["game_total"]
    return [(t+m)/2,(t-m)/2] if t>0 and abs(m)<=t else None

def center_of_drive(fit,g):
    rng=np.random.default_rng(seed(g.id+"|drive"))
    n=fit.volumes(g.home,g.away,rng,DRAWS).mean(axis=0)
    ph=fit.probs(g.home,g.away,True);pa=fit.probs(g.away,g.home,False)
    return n[0]*(ph@fit.out)+n[1]*(pa@fit.out)[::-1]

def paired(rows):
    b=[r[0] for r in rows];a=[r[1] for r in rows]
    result={"n":len(rows),"baseline":aggregate(b),"overtime":aggregate(a),"paired":{}}
    for key in ("winner","spread","total"):
        pairs=[(x[key+"_pick"],y[key+"_pick"]) for x,y in zip(b,a) if x.get(key+"_pick") is not None and y.get(key+"_pick") is not None]
        block=defaultdict(list)
        for x,y in zip(b,a):
            if key+"_brier" in x and key+"_brier" in y:block[(x["season"],x["week"])].append(y[key+"_brier"]-x[key+"_brier"])
        vals=np.array([sum(z) for z in block.values()]);ns=np.array([len(z) for z in block.values()])
        # Resample week blocks (paired) rather than treating each draw as data.
        ci=None
        if len(vals)>1:
            rng=np.random.default_rng(seed(key+"|weekblocks"));idx=rng.integers(len(vals),size=(5000,len(vals)))
            boots=vals[idx].sum(axis=1)/ns[idx].sum(axis=1)
            ci=np.percentile(boots,[2.5,97.5]).round(6).tolist()
        n=len(pairs);gain=int(sum(x==0 and y==1 for x,y in pairs));loss=int(sum(x==1 and y==0 for x,y in pairs))
        disc=gain+loss;hit_ci=None;hit_p=None
        if disc and n:
            lo=0 if gain==0 else beta.ppf(.025,gain,loss+1)
            hi=1 if loss==0 else beta.ppf(.975,gain+1,loss)
            hit_ci=[round(float((2*z-1)*disc/n*100),3) for z in (lo,hi)]
            hit_p=round(float(binomtest(gain,disc,.5).pvalue),4)
        result["paired"][key]={"conditional_paired_hit_difference_95pct_ci_pp":hit_ci,"conditional_paired_sign_p":hit_p,"n":len(pairs),"baseline_hits":int(sum(x for x,y in pairs)),"ot_hits":int(sum(y for x,y in pairs)),
                               "changed_to_hit":int(sum(x==0 and y==1 for x,y in pairs)),"changed_to_miss":int(sum(x==1 and y==0 for x,y in pairs)),
                               "delta_brier":float(vals.sum()/ns.sum()) if len(vals) else None,"week_block_95pct_ci":ci}
    return result

def compare(g,scores,prior,label,s,t):
    other=add_ot(scores,label,prior)
    b=evaluate(scores,g,s,t);a=evaluate(other,g,s,t)
    for r,z in ((b,scores),(a,other)):
        r["season"]=g.season;r["week"]=g.week
        r["mae_home"]=abs(z[:,0].mean()-g.h);r["mae_away"]=abs(z[:,1].mean()-g.a)
    return b,a,other

BLEND_WEIGHTS=(0,.25,.5,.75,1)
TUNE_YEAR=2023
def mix(normal,event,w,label):
    # Exactly 10,000 draws from an independently sampled distribution mixture.
    if w==0:return normal
    if w==1:return event
    rng=np.random.default_rng(seed(label+"|blend|"+str(w)))
    n=int(DRAWS*w)
    return np.concatenate([normal[rng.choice(DRAWS,DRAWS-n,replace=False)],event[rng.choice(DRAWS,n,replace=False)]])
def blend_score(scores,g,spread,total):
    return evaluate(scores,g,spread,total)
def annotate(r,g):
    r["season"]=g.season;r["week"]=g.week
    return r
def run_ot(cache=None):
    import json
    gs,ds,excluded=load_data(cache);archives=verified_archives(gs)
    print("Loaded",len(gs),len(ds),"drive data; archived receipts",len(archives),flush=True)
    hold=gs[gs.season>=TUNE_YEAR]
    broad=[];regular=[];ml=[];verify=defaultdict(lambda:[0,0]);prior_details={}
    tune=defaultdict(list);blend_hold=defaultdict(list);blend_archive=defaultdict(lambda:defaultdict(list));chosen=None
    for idx,current in hold.groupby("idx",sort=True):
        fit=Fit(gs,ds,idx);prior=overtime_prior(gs,idx)
        fit.ot=np.empty((0,2),dtype=int) # both event and normal get the same OT challenger
        y,w=int(current.season.iloc[0]),int(current.week.iloc[0])
        if w in (1,10,15,18):prior_details[f"{y}_week{w}"]=list(prior[2])
        if y>=FIRST_TEST and chosen is None:
            def objective(rows):return float(np.mean([r[k+"_brier"] for r in rows for k in ("winner","spread","total") if k+"_brier" in r]))
            chosen=min(BLEND_WEIGHTS,key=lambda w:(objective(tune[w]),w))
            print("Selected event mixture weight on 2023 tune seasons only:",chosen,flush=True)
        for g in current.itertuples(index=False):
            s=-float(g.spread) if g.spread is not None and np.isfinite(g.spread) else None
            t=float(g.total) if g.total is not None and np.isfinite(g.total) else None
            score=baseline(center_of_drive(fit,g),g.id)
            b,a,alt=compare(g,score,prior,g.id,s,t)
            event_reg,_,_,_=fit.simulate(g)
            event=add_ot(event_reg,g.id+"|event",prior)
            if y==TUNE_YEAR:
                for weight in BLEND_WEIGHTS:tune[weight].append(annotate(blend_score(mix(alt,event,weight,g.id),g,s,t),g))
                continue
            broad.append((b,a))
            for weight in BLEND_WEIGHTS:
                blend_hold[weight].append((b,annotate(blend_score(mix(alt,event,weight,g.id),g,s,t),g)))
            r=archives.get(g.id)
            if not r:continue
            s=number(r.get("dk_home_spread"));t=number(r.get("dk_total"))
            for model,target in (("regular",[r["projected_home_score"],r["projected_away_score"]]),("ml",valid_ml(r))):
                if target is None:continue
                base=baseline(target,g.id,ml=model=="ml",kickoff=r["kickoff_utc"])
                b,a,alt=compare(g,base,prior,g.id+"|"+model,s,t)
                (regular if model=="regular" else ml).append((b,a))
                anchored,_,_,_=fit.simulate(g,target)
                event=add_ot(anchored,g.id+"|"+model+"|event",prior)
                for weight in BLEND_WEIGHTS:
                    blend_archive[model][weight].append((b,annotate(blend_score(mix(alt,event,weight,g.id+"|"+model),g,s,t),g)))
                # Check reconstructed exact seeded counts against saved official
                # receipts. Only regular receipt validation helper is needed for
                # frozen regular; ML uses existing valid evidence and winner proof.
                for kind in ("winner","spread","total"):
                    p=market_lock_probs(r,kind) if model=="regular" else None
                    if model=="ml":
                        ev=r.get("pregame_simulation") or {}
                        proof=ev.get("ml_inputs") or {}
                        ok=all(proof.get(k,{}).get("candidate")==r["game_ml_card_evidence"][k]["predictions"][r["game_ml_card_evidence"][k]["selected"]["model"]] and proof.get(k,{}).get("source_commit")==r["game_ml_card_evidence"][k]["source_commit"] for k in ("game_margin_home","game_total"))
                        if ok and market_lock_probs(r,kind) is not None:
                            c=ev.get("models",{}).get("ml",{}).get(kind)
                            keys=["under","push","over"] if kind=="total" else ["away","push","home"]
                            if c and all(type(c.get(k)) is int and c[k]>=0 for k in keys) and sum(c[k] for k in keys)==DRAWS:
                                p=np.array([c[k]/DRAWS for k in keys])
                    if p is None:continue
                    d=base[:,0]-base[:,1] if kind=="winner" else base[:,0]-base[:,1]+s if kind=="spread" and s is not None else base.sum(axis=1)-t if kind=="total" and t is not None else None
                    if d is None:continue
                    z=verify[model+"_"+kind];z[0]+=1;z[1]+=int(np.array_equal(probs3(d),p))
        if w in (1,10,15,18): print("Finished",y,w,flush=True)
    result={"method":"Exact seeded current regulation draws, empirical prior-rule-era symmetric overtime correction only; 10,000 each",
            "games_loaded":len(gs),"drives_loaded":len(ds),"excluded":len(excluded),"holdout":paired(broad),
            "by_season":{str(y):paired([(b,a) for b,a in broad if b["season"]==y]) for y in range(FIRST_TEST,2027)},
            "archived_regular":paired(regular),"archived_ml":paired(ml) if ml else None,
            "frozen_exact_counts_reproduced":dict(verify),"era_sample_examples_same_prior":prior_details,
            "blend_tune_year":TUNE_YEAR,"blend_tune_selected_event_weight":chosen,
            "blend_tune":{str(w):aggregate(v) for w,v in tune.items()},
            "blend_holdout":{str(w):paired(v) for w,v in blend_hold.items()},
            "blend_selected_by_season":{str(y):paired([(b,a) for b,a in blend_hold[chosen] if b["season"]==y]) for y in range(FIRST_TEST,2027)},
            "blend_archived":{name:{str(w):paired(v) for w,v in weights.items()} for name,weights in blend_archive.items()},
            "team_point_mae_homeaway":{name:{k:[round(float(np.mean([x[k] for x,y in v])),5),round(float(np.mean([y[k] for x,y in v])),5)] for k in ("mae_home","mae_away")} for name,v in (("heldout",broad),("archived_regular",regular),("archived_ml",ml)) if v}}
    print("RESULT_JSON="+json.dumps(result,allow_nan=False),flush=True)
    return result
if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser();p.add_argument("--cache");args=p.parse_args()
    run_ot(args.cache)
