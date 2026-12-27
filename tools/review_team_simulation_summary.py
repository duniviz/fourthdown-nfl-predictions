"""Research-only paired comparison from frozen actual pregame draw summaries."""
from collections import defaultdict
from datetime import datetime,timezone,timedelta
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

def with_majority(s,model,market,prices=None):
    result=dict(s.get("score_draw_summaries",{}).get(model,{}))
    counts=s["models"][model]
    if market in counts:counts=counts[market]
    pos,neg=("over","under") if market=="total" else ("home","away")
    result["majority"]=sign(counts[pos]-counts[neg])
    # Derived directly from frozen raw tallies, not a rounded display percentage.
    result["raw_counts"]=(counts[pos],counts[neg],counts["push"])
    if prices and len(prices)==2 and all(number(v) and abs(v)>=100 for v in prices):
        result["prices"]=prices
    return result


def nfl(root):
    finals=unique(read(root/"data/game-official-results.json")["rows"])
    for gid,l in unique(read(root/"data/game-official-pregame-locks.json")["records"]).items():
        if l.get("lock_status")!="official":continue
        s=l.get("pregame_simulation",{})
        k,f,a,saved=map(dt,(l.get("kickoff_utc"),l.get("forecast_at_utc"),l.get("captured_at_utc"),s.get("saved_at")))
        sim=dt(s.get("regular_simulated_at"))
        if not all((k,f,a,saved,sim)) or not f<=sim<=saved<k or not f<=a<=saved or dt(s.get("forecast_at"))!=f or s.get("draws")!=10000:continue
        final=finals.get(gid)
        actual=None
        if final and all(final.get(field)==l.get(field) for field in ("home","away","kickoff_utc","forecast_at_utc")) and all(number(final.get(x)) and final[x]>=0 for x in ("home_score","away_score")):
            actual=(final["home_score"],final["away_score"])
        for market in MARKETS:
            ref=0
            if market!="winner":
                sim_market=sim
                if market=="total" and s.get("total_simulated_at"):
                    sim_market=dt(s["total_simulated_at"])
                    if not sim_market or not sim<=sim_market<=saved:continue
                field="home_spread" if market=="spread" else "total"
                q=s.get("quotes",{}).get(market,{})
                quoted,seen=dt(q.get("quoted")),dt(q.get("observed"))
                if not (l.get("source")=="DraftKings" and quoted and seen and quoted<=seen<=a and seen-quoted<=timedelta(hours=2) and seen<=sim_market and q.get("value")==l.get("dk_"+field) and dt(l.get("dk_"+field+"_updated_at_utc"))==quoted and dt(l.get("dk_"+field+"_observed_at_utc"))==seen and number(q.get("value"))):continue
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
            teams=r.get("teams")
            if not isinstance(teams,list) or len(teams)!=2 or not all(teams) or teams[0]==teams[1]:continue
            final=r.get("final")
            actual=tuple(final) if isinstance(final,list) and len(final)==2 and all(number(v) and v>=0 for v in final) else None
            for market,l in r.get("markets",{}).items():
                if market not in MARKETS:continue
                q=l.get("quote",{});s=l.get("simulation",{})
                f,a,t,quoted,seen=map(dt,(s.get("forecast_at"),l.get("captured"),s.get("simulated_at"),q.get("quoted"),q.get("observed")))
                if not all((k,f,a,t,quoted,seen)) or not f<=a<=t<k or not quoted<=seen<=a or seen-quoted>timedelta(hours=2) or s.get("draws")!=10000 or not q.get("event_id"):continue
                vals=q.get("values",[])
                if len(vals)!=(2 if market=="winner" else 1) or not all(map(number,vals)):continue
                if market=="winner" and not all(abs(v)>=100 for v in vals):continue
                if market=="total" and vals[0]<=0:continue
                ref=0 if market=="winner" else -vals[0] if market=="spread" else vals[0]
                for model in MODELS:
                    p=l.get("models",{}).get(model,[])
                    if not exact_counts(s,model,market) or len(p)!=2 or not all(map(number,p)):continue
                    m,t=p;yield path.stem+":"+gid,model,market,ref,((t+m)/2,(t-m)/2,m,t),with_majority(s,model,market,vals if market=="winner" else None),actual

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

# Report descriptive calibration only. This is not a fitted live probability
# calibration: outcome data used here must never alter saved picks or forecasts.
BINS=(50,55,60,65,70,75,80,90,100)
MIN_BIN=30

def archive_coverage(root,league):
    """Count distinct final/unfinished game records with at least one official lock."""
    if league is None:
        matches=[r for r in unique(read(root/"data/game-official-pregame-locks.json")["records"]).values() if r.get("lock_status")=="official"]
        return {"games":len(matches),"winner":len(matches),
                "spread":sum(number(r.get("dk_home_spread")) for r in matches),
                "total":sum(number(r.get("dk_total")) for r in matches)}
    matches=[r for p in sorted((root/"research/ncaa/live"/league).glob("*.json"))
             for r in read(p)["records"].values() if r.get("markets")]
    return {"games":len(matches),**{m:sum(m in r["markets"] for r in matches) for m in MARKETS}}

def price_break_even(price):
    return abs(price)/(abs(price)+100) if price<0 else 100/(100+price)

def wilson(hits,n):
    if not n:return None
    p=hits/n;z=1.96;den=1+z*z/n
    center=(p+z*z/(2*n))/den
    radius=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/den
    return [round(max(0,center-radius),4),round(min(1,center+radius),4)]

def summarize_bins(samples):
    """For the side with more non-push outcomes, compare claimed chance with hits."""
    out=[]
    for low,high in zip(BINS,BINS[1:]):
        group=[(p,y) for p,y in samples if low/100<=p and (p<high/100 or high==100 and p==1)]
        if not group:continue
        n=len(group);hits=sum(y for _,y in group)
        out.append({"range":[low,high],"n":n,"hits":hits,
                    "average_chance":round(sum(p for p,_ in group)/n,4),
                    "observed_rate":round(hits/n,4),"wilson_95":wilson(hits,n),
                    "small_sample":n<MIN_BIN})
    return out

def reliability(rows,coverage):
    """Compare frozen same-quote decisive outcomes; Brier includes coin flips,
    not actual pushes. Pick hit rates and prices exclude exact 50/50 no-picks.
    Prices are actual archived moneyline quotes (only where in receipt).
    """
    grouped=defaultdict(list)
    for row in rows:grouped[(row[1],row[2])].append(row)
    out=[]
    for market in MARKETS:
        for model in MODELS:
            group=grouped[(model,market)]
            samples=[];picks=[];priced=[];pending=push=no_pick=invalid=0
            for gid,_,_,ref,_,s,actual in group:
                if actual is None:
                    pending+=1;continue
                h,a=actual;actual_margin=h+a if market=="total" else h-a
                y=sign(actual_margin-ref)
                if not y:
                    push+=1;continue
                p,n,t=s["raw_counts"]
                if p+n==0:
                    invalid+=1;continue
                # Conditional on no simulated push, and compare only decisive actuals.
                prob=p/(p+n)
                samples.append((prob,int(y==1)))
                side=sign(p-n)
                if not side:
                    no_pick+=1;continue
                chance=max(prob,1-prob);hit=int(side==y)
                picks.append((chance,hit))
                if s.get("prices"):
                    priced.append((chance,hit,price_break_even(s["prices"][0 if side>0 else 1])))
            n=len(samples);np=len(picks);hits=sum(y for _,y in picks)
            price_n=len(priced)
            out.append({"market":market,"model":model,"games_with_lock":coverage["games"],
                        "market_locked":coverage[market],"exact_receipts":len(group),
                        "missing_exact_receipt":max(0,coverage[market]-len(group)),
                        "market_not_locked":max(0,coverage["games"]-coverage[market]),
                        "pending_or_unmatched_final":pending,"actual_push":push,"no_pick":no_pick,
                        "no_decisive_simulations":invalid,"brier_n":n,
                        "brier":round(sum((p-y)**2 for p,y in samples)/n,5) if n else None,
                        "decisive_picks":np,"hits":hits,"hit_rate":round(hits/np,4) if np else None,
                        "wilson_95":wilson(hits,np),"small_sample":np<MIN_BIN,
                        "bins":summarize_bins(picks),"priced_n":price_n,
                        "average_break_even":round(sum(b for _,_,b in priced)/price_n,4) if price_n else None,
                        "priced_observed_rate":round(sum(y for _,y,_ in priced)/price_n,4) if price_n else None})
    return out

def main(root=ROOT):
    data={"schema":1,"research_only":True,"generated_at":datetime.now(timezone.utc).isoformat(),"sports":{}}
    data["reliability"]={}
    for label,league,rows in (("NFL",None,nfl(root)),("NCAAF","college-football",college(root,"college-football")),("NCAAM","college-basketball",college(root,"college-basketball"))):
        rows=list(rows)
        data["sports"][label]=aggregate(rows)
        data["reliability"][label]=reliability(rows,archive_coverage(root,league))
    p=root/"lab/data/team-simulation-summary.json";p.write_text(json.dumps(data,indent=2)+"\n")
    print(json.dumps({k:sum(x["paired"] for x in v) for k,v in data["sports"].items()}))
if __name__=="__main__":main()
