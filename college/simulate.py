"""Deterministic college score simulations using paired historical forecast errors."""
from bisect import bisect_right
from hashlib import blake2s
import json
import math
from pathlib import Path
from random import Random
from college.score_draw_summary import summary

DRAWS=10000
MODELS=("regular","ml")
CUTS=(7,14,24)
CAL=Path(__file__).with_name("simulation-errors.json")
VERSION=1


def read_calibration():
    try:
        data=json.loads(CAL.read_text())
        return data if isinstance(data,dict) and data.get("version")==VERSION else {}
    except (OSError,ValueError):
        return {}


def select_pool(cal,model,margin):
    pools=cal["models"][model]
    return pools["groups"][bisect_right(CUTS,abs(margin))] or pools["pooled"]


def draw_scores(margin,total,errors,sport,rng):
    delta_margin,delta_total=rng.choice(errors)
    # Align margin errors to the pregame favorite before mixing home/away games.
    m=margin+delta_margin*(-1 if margin<0 else 1)
    t=total+delta_total
    h=max(0,round((t+m)/2)); a=max(0,round((t-m)/2))
    if h==a:
        # Final college scores cannot tie; approximate extra time without forcing a home edge.
        home_wins=m>0 if m else rng.random()<.5
        points=3 if sport=="FBS" else 1
        h+=points if home_wins else 0
        a+=points if not home_wins else 0
    return h,a


def shift_score_total(scores, old_total, new_total, rng):
    """Move both integer team scores equally, retaining the exact sampled margin.
    Independent stochastic rounding preserves the requested mean change unless
    a nonnegative-score floor is binding. The original RNG is never consumed.
    """
    shift=(new_total-old_total)/2
    floor=math.floor(shift)
    frac=shift-floor
    result=[]
    for h,a in scores:
        delta=max(-min(h,a),floor + int(rng.random()<frac))
        result.append((h+delta,a+delta))
    return result


def market_counts(scores,line,market):
    positive=negative=push=0
    for h,a in scores:
        delta=(h-a+line) if market=="spread" else (h+a-line) if market=="total" else (h-a)
        if delta>0:positive+=1
        elif delta<0:negative+=1
        else:push+=1
    first,second=("over","under") if market=="total" else ("home","away")
    return {first:positive,second:negative,"push":push}


def simulate(row,cal,sport,draws=DRAWS):
    line=(row.get("display_lines") if row.get("display_lines",{}).get("display_only") else row.get("lines")) or {}
    fields={k:v for k,v in line.items() if k in ("home_spread","total") and isinstance(v,(int,float))
            and not isinstance(v,bool) and math.isfinite(v)}
    if not fields and "home_moneyline" not in line:
        return None
    result={"draws":draws,"source":line.get("source"),"line":fields,"models":{},
            "error_season":cal["error_season"],"method":VERSION}
    for model in MODELS:
        p=row[model]
        margin,total=p["home_margin"],p["total"]
        errors=select_pool(cal,model,margin)
        seed=str((VERSION,sport,row["id"],row["kickoff"],model)).encode()
        rng=Random(int.from_bytes(blake2s(seed,digest_size=8).digest()))
        reference=row.get("ml_simulation_reference_total")
        preserve=(sport=="NCAAM" and model=="ml"
                  and row.get("ml_variant")=="scoring_context_total_v1"
                  and type(reference) in (int,float) and math.isfinite(reference))
        scores=[draw_scores(margin,reference if preserve else total,errors,sport,rng) for _ in range(draws)]
        if preserve:
            shift_seed=b"scoring-context-total-v1:"+seed
            shift_rng=Random(int.from_bytes(blake2s(shift_seed,digest_size=8).digest()))
            scores=shift_score_total(scores,reference,total,shift_rng)
        totals=sorted(h+a for h,a in scores)
        margins=sorted(h-a for h,a in scores)
        bounds=lambda x:[x[int((draws-1)*.1)],x[int((draws-1)*.9)]]
        out={"winner":market_counts(scores,0,"winner"),"score_draw_summary":summary(scores),"total_range":bounds(totals),
             "margin_range":bounds(margins)}
        if "home_spread" in fields:out["spread"]=market_counts(scores,fields["home_spread"],"spread")
        if "total" in fields:out["total"]=market_counts(scores,fields["total"],"total")
        result["models"][model]=out
    return result


def attach(feed):
    calibration=read_calibration().get(feed["league"])
    if not isinstance(calibration,dict) or not isinstance(calibration.get("error_season"),int):
        return feed
    try:
        for model in MODELS:
            pools=calibration["models"][model]
            if not pools["pooled"] or len(pools["groups"])!=len(CUTS)+1:
                return feed
            for group in [pools["pooled"],*pools["groups"]]:
                if not all(len(pair)==2 and all(type(v) in (int,float) and math.isfinite(v) for v in pair) for pair in group):
                    return feed
    except (KeyError,TypeError):
        return feed
    for row in feed["upcoming"]:
        result=simulate(row,calibration,feed["league"])
        if result:
            row["simulation"]=result
    return feed
