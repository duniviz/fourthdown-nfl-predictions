"""Research only: prior-week NFL scoring bias corrections on exact official lines.
Fixed shrinkage candidates, no production or historic lock writes. The scoring bands
were motivated by the same archive, so this is exploratory, not independent confirmation.
Run from repository root: python research/nfl/total-band-calibration/study.py
"""
import argparse, datetime as dt, json, math, random, statistics as st
from pathlib import Path

def timestamp(x):
    return dt.datetime.fromisoformat(x.replace("Z", "+00:00"))
def finite(v):
    return isinstance(v, (int,float)) and not isinstance(v,bool) and math.isfinite(v)
def load(locks, finals):
    final={r["game_id"]:r for r in json.loads(finals.read_text())["rows"]}
    rows=[]
    for x in json.loads(locks.read_text())["records"]:
        r=final.get(x["game_id"])
        if not r or x.get("lock_status")!="official" or not all(finite(v) for v in (x.get("dk_total"),x.get("projected_total"),r.get("home_score"),r.get("away_score"))): continue
        if any(r.get(k)!=x.get(k) for k in ("dk_total","forecast_at_utc","dk_at_utc")): continue
        if not x.get("forecast_at_utc") or not x.get("dk_at_utc") or max(timestamp(x[k]) for k in ("forecast_at_utc","dk_at_utc"))>=timestamp(x["kickoff_utc"]): continue
        c=x.get("game_ml_card_evidence",{}).get("game_total",{}); ml=c.get("predictions",{}).get(c.get("selected",{}).get("model"))
        valid=(c.get("published_at_utc") and c.get("generated_at_utc") and c.get("source_forecast_at_utc")==x["forecast_at_utc"] and c.get("kickoff_utc")==x["kickoff_utc"] and max(timestamp(c[k]) for k in ("published_at_utc","generated_at_utc"))<timestamp(x["kickoff_utc"]))
        rows.append(dict(season=x["season"],week=x["week"],id=x["game_id"],line=x["dk_total"],regular=x["projected_total"],ml=ml if valid and finite(ml) else None,actual=r["home_score"]+r["away_score"]))
    return rows
def band(x): return "low" if x<=42 else "mid" if x<=47 else "high"
def correction(z,train,model,method):
    if method=="band":
        a=[q["actual"]-q[model] for q in train if band(q["line"])==band(z["line"])]
        return sum(a)/(len(a)+8)
    if method=="slope":
        a=[q["actual"]-q[model] for q in train]; intercept=sum(a)/(len(a)+12)
        x=[q["line"]-44.5 for q in train]
        slope=sum(v*(r-intercept) for v,r in zip(x,a))/(sum(v*v for v in x)+300)
        return intercept+slope*(z["line"]-44.5)
    if method=="market": return z["line"]-z[model]
    return 0
def hit(z,p): return int((p-z["line"])*(z["actual"]-z["line"])>0)
def metrics(rows,preds):
    zz=list(zip(rows,preds)); decis=[(z,p) for z,p in zz if z["actual"]!=z["line"]]
    errors=[p-z["actual"] for z,p in zz]
    return {"games":len(rows),"mae":round(st.mean(map(abs,errors)),3),"bias":round(st.mean(errors),3),"hits":sum(hit(z,p) for z,p in decis),"decisive_actuals":len(decis),"passes":sum(p==z["line"] for z,p in decis),"band_bias":{b:round(st.mean(p-z["actual"] for z,p in zz if band(z["line"])==b),3) for b in ("low","mid","high") if any(band(z["line"])==b for z,p in zz)}}
def ci(rows,preds,model):
    # Week-clustered paired bootstrap; with just a few weeks, descriptive only.
    groups={}
    for z,p in zip(rows,preds): groups.setdefault((z["season"],z["week"]),[]).append((abs(z[model]-z["actual"])-abs(p-z["actual"]),hit(z,p)-hit(z,z[model]),z["actual"]!=z["line"]))
    keys=list(groups); rng=random.Random(20261227); mae=[]; hits=[]
    for _ in range(4000):
        sample=[v for key in rng.choices(keys,k=len(keys)) for v in groups[key]]
        mae.append(st.mean(x[0] for x in sample)); n=sum(x[2] for x in sample)
        if n:hits.append(100*sum(x[1] for x in sample)/n)
    def q(a):return [round(sorted(a)[int((len(a)-1)*v)],3) for v in (.025,.975)]
    return {"weeks":len(keys),"mae_reduction_95pct":q(mae),"hit_rate_gain_pp_95pct":q(hits)}
def study(rows):
    result={}
    for model in ("regular","ml"):
        a=[z for z in rows if z[model] is not None]
        for start in (13,14):
            h=[z for z in a if z["season"]==2026 and z["week"]>=start]
            if not h:continue
            models={"baseline":metrics(h,[z[model] for z in h])}
            for method in ("band","slope","market"):
                for shrink in (.25,.5,.75,1.0):
                    p=[z[model]+shrink*max(-8,min(8,correction(z,[q for q in a if (q["season"],q["week"])<(z["season"],z["week"])],model,method))) for z in h]
                    models[f"{method}_{shrink:g}"]={**metrics(h,p),**ci(h,p,model)}
            result[f"{model}_weeks_{start}_onward"]=models
    return {"method":"Official locks with matching final rows, exact quote and forecast times, verified pre-kickoff ML lineage. All adjustments fit strictly on earlier weeks. Bands 42 and 47, fixed 8/12-game shrinkage, cap +/-8 before scaling. Selection on this archive is exploratory: thresholds motivated by the same games; no independent live performance established. Market shrink cannot flip sides unless equal, where no pick is counted.","total_matches":len(rows),"results":result}
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--locks",type=Path,default=Path("data/game-official-pregame-locks.json"));ap.add_argument("--finals",type=Path,default=Path("data/game-official-results.json"));ap.add_argument("--output",type=Path);args=ap.parse_args()
    out=json.dumps(study(load(args.locks,args.finals)),indent=2)+"\n"
    if args.output:args.output.write_text(out)
    else:print(out,end="")
