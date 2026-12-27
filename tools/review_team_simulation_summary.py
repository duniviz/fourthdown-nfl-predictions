"""Research-only paired comparison from frozen actual pregame draw summaries."""
from collections import defaultdict
from datetime import datetime,timezone
from pathlib import Path
import json,math

ROOT=Path(__file__).resolve().parents[1]
MARKETS=("winner","spread","total")
MODELS=("regular","ml")

def dt(v):
    try:
        d=datetime.fromisoformat(str(v).replace("Z","+00:00"))
        return d if d.tzinfo else None
    except (TypeError,ValueError):return None

def number(v):return type(v) in (int,float) and math.isfinite(v)

def read(p):return json.loads(p.read_text())

def sign(v):return 1 if v>0 else -1 if v<0 else 0

def outcome(p,a,ref):
    if sign(a-ref)==0:return "push"
    if sign(p-ref)==0:return "no_pick"
    return "hit" if sign(p-ref)==sign(a-ref) else "miss"

def exact_counts(s,model,market):
    keys=("over","under","push") if market=="total" else ("home","away","push")
    r=s.get("models",{}).get(model,{})
    if market in r:r=r[market] # NFL receipt nests by model and market
    return all(type(r.get(k)) is int and r[k]>=0 for k in keys) and sum(r[k] for k in keys)==10000

def unique(rows):
    out=defaultdict(list)
    for r in rows:out[r.get("game_id")].append(r)
    return {k:v[0] for k,v in out.items() if k and len(v)==1}

def with_majority(s,model,market):
    result=dict(s.get("score_draw_summaries",{}).get(model,{}))
    counts=s["models"][model]
    if market in counts:counts=counts[market]
    pos,neg=("over","under") if market=="total" else ("home","away")
    result["majority"]=sign(counts[pos]-counts[neg])
    return result


def nfl(root):
    finals=unique(read(root/"data/game-official-results.json")["rows"])
    for gid,l in unique(read(root/"data/game-official-pregame-locks.json")["records"]).items():
        if l.get("lock_status")!="official":continue
        s=l.get("pregame_simulation",{})
        k,f,a,t=map(dt,(l.get("kickoff_utc"),l.get("forecast_at_utc"),l.get("captured_at_utc"),s.get("saved_at")))
        sim=dt(s.get("regular_simulated_at"))
        if not all((k,f,a,t,sim)) or not f<=sim<=t<k or not f<=a<=t or dt(s.get("forecast_at"))!=f or s.get("draws")!=10000:continue
        final=finals.get(gid)
        actual=None
        if final and all(final.get(field)==l.get(field) for field in ("home","away","kickoff_utc","forecast_at_utc")) and all(number(final.get(x)) for x in ("home_score","away_score")):
            actual=(final["home_score"],final["away_score"])
        for market in MARKETS:
            ref=0
            if market!="winner":
                field="home_spread" if market=="spread" else "total"
                q=s.get("quotes",{}).get(market,{})
                quoted,seen=dt(q.get("quoted")),dt(q.get("observed"))
                if not (l.get("source")=="DraftKings" and quoted and seen and quoted<=seen<=a and q.get("value")==l.get("dk_"+field) and dt(l.get("dk_"+field+"_updated_at_utc"))==quoted and dt(l.get("dk_"+field+"_observed_at_utc"))==seen and number(q.get("value"))):continue
                ref=-q["value"] if market=="spread" else q["value"]
            for model in MODELS:
                if not exact_counts(s,model,market):continue
                if model=="regular":
                    m,t,h,b=(l.get(x) for x in ("projected_margin_home","projected_total","projected_home_score","projected_away_score"))
                else:
                    inputs=s.get("ml_inputs",{})
                    m,t=(inputs.get(x,{}).get("candidate") for x in ("game_margin_home","game_total"))
                    if not (number(m) and number(t)):continue
                    h,b=(t+m)/2,(t-m)/2
                if not all(map(number,(m,t,h,b))):continue
                yield gid,model,market,ref,(h,b,m,t),with_majority(s,model,market),actual

def college(root,league):
    folder=root/"research/ncaa/live"/league
    for path in sorted(folder.glob("*.json")):
        for gid,r in read(path)["records"].items():
            k=dt(r.get("kickoff"))
            final=r.get("final")
            actual=tuple(final) if isinstance(final,list) and len(final)==2 and all(map(number,final)) else None
            for market,l in r.get("markets",{}).items():
                if market not in MARKETS:continue
                q=l.get("quote",{});s=l.get("simulation",{})
                f,a,t,quoted,seen=map(dt,(s.get("forecast_at"),l.get("captured"),s.get("simulated_at"),q.get("quoted"),q.get("observed")))
                if not all((k,f,a,t,quoted,seen)) or not f<=a<=t<k or not quoted<=seen<=a or s.get("draws")!=10000 or not q.get("event_id"):continue
                vals=q.get("values",[])
                if len(vals)!=(2 if market=="winner" else 1) or not all(map(number,vals)):continue
                ref=0 if market=="winner" else -vals[0] if market=="spread" else vals[0]
                for model in MODELS:
                    p=l.get("models",{}).get(model,[])
                    if not exact_counts(s,model,market) or len(p)!=2 or not all(map(number,p)):continue
                    m,t=p;yield path.stem+":"+gid,model,market,ref,((t+m)/2,(t-m)/2,m,t),with_majority(s,model,market),actual

def aggregate(rows):
    result=defaultdict(lambda:{"eligible":0,"pending":0,"missing":0,"paired":0,"projection_abs_error":0,"simulation_abs_error":0,"projection":defaultdict(int),"simulation":defaultdict(int)})
    for gid,model,market,ref,p,s,actual in rows:
        # Historical majority test uses counts directly, never infers a numeric median.
        b=result[(model,market,"majority")]
        b["eligible"]+=1
        m=s.get("majority")
        if m not in (-1,0,1):b["missing"]+=1
        elif actual is None:b["pending"]+=1
        else:
            h,a=actual;target=h+a if market=="total" else h-a;orig=p[3] if market=="total" else p[2]
            b["paired"]+=1
            op=outcome(orig,target,ref);mp=outcome(ref+m,target,ref)
            b["projection"][op]+=1;b["simulation"][mp]+=1
            if sign(orig-ref)!=m:
                b["disagreements"]=b.get("disagreements",0)+1
                for typ,grade in (("projection",op),("simulation",mp)):
                    key="disagreement_"+typ+"_"+grade;b[key]=b.get(key,0)+1
        for method in ("median","mode"):
            bucket=result[(model,market,method)];bucket["eligible"]+=1
            dim="total" if market=="total" else "margin"
            v=s.get(method,{}).get(dim)
            if not number(v):bucket["missing"]+=1;continue
            if actual is None:bucket["pending"]+=1;continue
            h,a=actual;target=h+a if dim=="total" else h-a;orig=p[3] if dim=="total" else p[2]
            bucket["paired"]+=1;bucket["projection_abs_error"]+=abs(orig-target);bucket["simulation_abs_error"]+=abs(v-target)
            bucket["projection"][outcome(orig,target,ref)]+=1;bucket["simulation"][outcome(v,target,ref)]+=1
        if market=="winner":
            for method in ("median","mode","score_pair_mode"):
                bucket=result[(model,"team_scores",method)];bucket["eligible"]+=1
                m=s.get(method,{})
                vals=m if method=="score_pair_mode" else [m.get("home"),m.get("away")]
                if not isinstance(vals,(list,tuple)) or len(vals)!=2 or not all(map(number,vals)):bucket["missing"]+=1;continue
                if actual is None:bucket["pending"]+=1;continue
                bucket["paired"]+=1;bucket["projection_abs_error"]+=sum(abs(x-y) for x,y in zip(p[:2],actual))/2;bucket["simulation_abs_error"]+=sum(abs(x-y) for x,y in zip(vals,actual))/2
    out=[]
    for (model,market,method),b in sorted(result.items()):
        n=b.pop("paired");record={"model":model,"market":market,"method":method,**b,"paired":n}
        for typ in ("projection","simulation"):
            error=record.pop(typ+"_abs_error")
            record[typ+"_mae"]=round(error/n,3) if n and method!="majority" else None
            if market!="team_scores":
                picks=b[typ];decided=picks["hit"]+picks["miss"];record[typ+"_hit_rate"]=round(100*picks["hit"]/decided,2) if decided else None
        out.append(record)
    return out

def main(root=ROOT):
    data={"schema":1,"research_only":True,"generated_at":datetime.now(timezone.utc).isoformat(),"sports":{}}
    for label,rows in (("NFL",nfl(root)),("NCAAF",college(root,"college-football")),("NCAAM",college(root,"college-basketball"))):
        data["sports"][label]=aggregate(rows)
    p=root/"lab/data/team-simulation-summary.json";p.write_text(json.dumps(data,indent=2)+"\n")
    print(json.dumps({k:sum(x["paired"] for x in v) for k,v in data["sports"].items()}))
if __name__=="__main__":main()
