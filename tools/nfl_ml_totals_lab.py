"""Research-only prospective NFL total challengers; no odds requests or live edits."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
import argparse, hashlib, json, math, subprocess
from live.game_pregame_observations import dt
from live.game_simulation_receipts import selected
from live.publish_regular_ppp import unshift
from live.pregame_capture_guard import QUOTE_MAX_AGE, LOCK_LEAD, LOCK_TOLERANCE

START=datetime(2026,12,30,18,tzinfo=timezone.utc)
PATH=Path("lab/data/nfl-ml-totals-learning.json")
VERSION="nfl-ml-totals-learning-v1"
METHODS=("base","points_per_play","learned_miss","direct_ou","advanced_scoring","combined_scoring","advanced_ou","recent_combined","recent_bias","recent_advanced_ou")
def num(x):return type(x) in (int,float) and math.isfinite(x)
def read(path,default):return json.loads(path.read_text()) if path.exists() else default
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def clock():return datetime.now(timezone.utc)
def index(rows):
    groups=defaultdict(list)
    for r in rows:
        if isinstance(r,dict) and r.get("game_id"):groups[r["game_id"]].append(r)
    return {k:v[0] for k,v in groups.items() if len(v)==1}
def cutoff(r):
    return (r.get("season"),r.get("week"))
def verified_lock(r):
    """Only the immutable selected ML card and verified exact DK timestamp; never fallback to a shadow model."""
    if r.get("source") not in ("DraftKings","ParlayAPI") or r.get("lock_status")!="official":return None
    if not all(type(v) is int for v in cutoff(r)):return None
    kick,fore,capture,obs,quote=(dt(r.get(k)) for k in ("kickoff_utc","forecast_at_utc","captured_at_utc","dk_total_observed_at_utc","dk_total_updated_at_utc"))
    if not all((kick,fore,capture,obs,quote)) or not (kick-LOCK_LEAD-timedelta(minutes=90)<=fore<=capture<kick
        and kick-LOCK_LEAD-LOCK_TOLERANCE<=capture<=kick-LOCK_LEAD+LOCK_TOLERANCE
        and kick-QUOTE_MAX_AGE<=obs<=capture and quote<=obs and obs-quote<=timedelta(hours=2)):return None
    line=r.get("dk_total")
    if not num(line) or not 0<line<100:return None
    card=selected(r,fore,kick,capture).get("game_total")
    if not card or not 0<card["candidate"]<100:return None
    return card
def signature(r):
    # Include relevant evidence only; later ancillary simulation metadata cannot change the identity.
    fields=("game_id","season","week","home","away","kickoff_utc","forecast_at_utc","captured_at_utc",
            "dk_total","dk_total_updated_at_utc","dk_total_observed_at_utc","source","lock_status")
    return digest({**{k:r.get(k) for k in fields},"model":(r.get("game_ml_card_evidence") or {}).get("game_total")})
def final_total(r,final):
    if not final or final.get("lock_status")!="official":return None
    for k in ("game_id","season","week","home","away","kickoff_utc","forecast_at_utc","dk_at_utc","dk_total"):
        if final.get(k)!=r.get(k):return None
    h,a=final.get("home_score"),final.get("away_score")
    if not all(num(x) and 0<=x<=100 for x in (h,a)):return None
    return h+a
def prior_pairs(locks,finals,target,asof):
    idx=index(finals)
    pairs=[]
    for r in index(locks).values():
        if not all(type(x) is int for x in cutoff(r)) or cutoff(r)>=target:continue
        kick=dt(r.get("kickoff_utc"))
        if not kick or kick+timedelta(hours=8)>asof:continue
        card=verified_lock(r);actual=final_total(r,idx.get(r["game_id"]))
        if card and actual is not None:
            pairs.append((r["dk_total"],card.get("base_total",card["candidate"]),actual,r["game_id"]))
    return pairs
def band(line):return 0 if line<=42 else 1 if line<=47 else 2
def bounded(center,target,weight=.5):
    return round(center+round(max(-4.,min(4.,weight*(target-center))),2),2)
def miss_correction(pairs,line,ml):
    # Strong shrinkage; use only earlier exact ML misses in the same scoring band.
    residuals=[a-m for l,m,a,_ in pairs if band(l)==band(line)]
    if len(residuals)<8:return None
    adjustment=max(-4.,min(4.,sum(residuals)/(len(residuals)+20)))
    return round(ml+adjustment,2)
def classifier(pairs,line,ml):
    # Separate binary model for archived line, not a score error model.
    # Small sample: two fixed standardized features and heavy L2 penalty.
    rows=[(l,m,a) for l,m,a,_ in pairs if a!=l]
    y=[int(a>l) for l,m,a in rows]
    if len(y)<40 or min(sum(y),len(y)-sum(y))<10:return None
    from sklearn.linear_model import LogisticRegression
    model=LogisticRegression(C=.15,max_iter=1000,solver="lbfgs")
    model.fit([[(m-l)/10,(l-45)/10] for l,m,a in rows],y)
    return float(model.predict_proba([[(ml-line)/10,(line-45)/10]])[0,1])
def ppp(r):
    meta=r.get("regular_ppp_calibration")
    if not isinstance(meta,dict):return None
    try:
        unshift(r)  # verify exact proof, chronology, weights, and archived score.
        value=meta["input"]["candidate_total"]
        return value if num(value) and 0<value<100 else None
    except (ValueError,TypeError,KeyError):return None
def sim_probability(r,card):
    s=r.get("pregame_simulation") or {}
    q=(s.get("quotes") or {}).get("total") or {}
    counts=((s.get("models") or {}).get("ml") or {}).get("total") or {}
    inputs=(s.get("ml_inputs") or {}).get("game_total") or {}
    kick,capture,stamp=(dt(r.get(k)) for k in ("kickoff_utc","captured_at_utc","forecast_at_utc"))
    saved=dt(s.get("saved_at"))
    if (s.get("draws")!=10000 or not saved or not capture<=saved<kick or dt(s.get("forecast_at"))!=stamp
        or q.get("value")!=r["dk_total"] or dt(q.get("quoted"))!=dt(r["dk_total_updated_at_utc"])
        or dt(q.get("observed"))!=dt(r["dk_total_observed_at_utc"]) or inputs!=card):return None
    over,under,push=(counts.get(k) for k in ("over","under","push"))
    if any(type(x) is not int or x<0 for x in (over,under,push)) or over+under+push!=10000 or not over+under:return None
    return over/(over+under)
def freeze(records,locks,finals,prepared,now,commit):
    out=index(records)
    if len(out)!=len(records):raise ValueError("Duplicate existing receipt")
    for r in index(locks).values():
        gid=r["game_id"];kick=dt(r.get("kickoff_utc"))
        if gid in out or not kick or kick<START or not kick-timedelta(minutes=30)<=now<=kick-timedelta(minutes=5):continue
        card=verified_lock(r)
        if not card or dt(r["captured_at_utc"])>now:continue
        line=r["dk_total"];ml=round(card.get("base_total",card["candidate"]),2)
        pairs=prior_pairs(locks,finals,cutoff(r),now)
        value=ppp(r);miss=miss_correction(pairs,line,ml);prob=classifier(pairs,line,ml)
        from research.nfl_recent_total_bias import calculate
        bias=calculate([(gid,m,a) for l,m,a,gid in pairs],cutoff(r),ml)
        candidates={}
        if bias is not None:candidates["recent_bias"]={"total":bias}
        if value is not None:candidates["points_per_play"]={"total":bounded(ml,value)}
        if miss is not None:candidates["learned_miss"]={"total":miss}
        if prob is not None:candidates["direct_ou"]={"over_probability":round(prob,8)}
        # Advanced prior-week artifacts are independent of the locked DK quote.
        adv=prepared.get(gid)
        if isinstance(adv,dict) and adv.get("game_id")==gid and cutoff(adv)==cutoff(r) and dt(adv.get("kickoff_utc"))==kick and adv.get("home")==r.get("home") and adv.get("away")==r.get("away"):
            gen=dt(adv.get("generated_at_utc"))
            if gen and gen<=dt(r["forecast_at_utc"]) and (dt(adv.get("published_at_utc")) and gen<=dt(adv["published_at_utc"])<=dt(r["forecast_at_utc"])) and adv.get("trained_before")==list(cutoff(r)) and num(adv.get("training_games")) and adv["training_games"]>=200:
                prediction=adv.get("model_total")
                if num(prediction) and 0<prediction<100:
                    candidates["advanced_scoring"]={"total":bounded(ml,prediction)}
                    if value is not None:candidates["combined_scoring"]={"total":bounded(ml,(value+prediction)/2)}
                recent=adv.get("recent_model_total")
                if num(recent) and 0<recent<100 and value is not None:candidates["recent_combined"]={"total":bounded(ml,(value+recent)/2)}
                ri,rc=adv.get("recent_ou_intercept"),adv.get("recent_ou_line_coefficient")
                if num(ri) and num(rc):
                    z=max(-30,min(30,ri+rc*line));candidates["recent_advanced_ou"]={"over_probability":round(1/(1+math.exp(-z)),8)}
                intercept,coef=adv.get("ou_intercept"),adv.get("ou_line_coefficient")
                if num(intercept) and num(coef):
                    logit=max(-30,min(30,intercept+coef*line))
                    candidates["advanced_ou"]={"over_probability":round(1/(1+math.exp(-logit)),8)}
        if card["model"]=="combined_total_v1":
            # Compare against the original selected model, never apply the new overlay twice.
            method=(r.get("game_ml_card_evidence",{}).get("game_total",{}).get("combined_total_source",{}).get("method") or "combined_scoring")
            candidates[method]={"total":round(card["candidate"],2)}
        if not candidates:continue
        candidates["base"]={"total":ml}
        sp=sim_probability(r,card)
        out[gid]={"game_id":gid,"season":r["season"],"week":r["week"],"kickoff_utc":r["kickoff_utc"],
          "frozen_at":now.isoformat(),"source_commit":commit,"lock_sha256":signature(r),
          "line":line,"ml":ml,"live_selected_ml":round(card["candidate"],2),"live_selected_method":(method if card["model"]=="combined_total_v1" else None),"ml_model":card["model"],"ml_probability":sp,"prior_games":len(pairs),
          "prior_sha256":digest(sorted(pairs)),"advanced_sha256":digest(adv) if any(k.startswith("advanced") or k=="combined_scoring" for k in candidates) else None,
          "candidates":candidates}
    return sorted(out.values(),key=lambda r:(r["season"],r["week"],r["game_id"]))
def grade(records,locks,finals,now):
    l,f=index(locks),index(finals);out=[]
    for r in records:
        if "actual" in r:out.append(r);continue
        match=l.get(r["game_id"]);kick=dt(r["kickoff_utc"])
        if not match or signature(match)!=r["lock_sha256"] or now<kick+timedelta(hours=5):
            out.append(r);continue
        actual=final_total(match,f.get(r["game_id"]))
        out.append({**r,"actual":actual,"graded_at":now.isoformat()} if actual is not None else r)
    return out
def score_position(value,line,actual):
    if actual==line:return "push"
    if value==line:return "no_pick"
    return "hit" if (value-line)*(actual-line)>0 else "miss"
def loss(p,y):return -math.log(max(1e-8,min(1-1e-8,p if y else 1-p)))
def summary(records):
    result={}
    for method in METHODS:
        eligible=[r for r in records if method in r["candidates"]];graded=[r for r in eligible if "actual" in r]
        pushes=sum(r["actual"]==r["line"] for r in graded)
        dec=[r for r in graded if r["actual"]!=r["line"]];pairs=[];errors=[];prob=[]
        for r in dec:
            c=r["candidates"][method]
            old=score_position(r["ml"],r["line"],r["actual"])
            if "total" in c:
                new=score_position(c["total"],r["line"],r["actual"])
                errors.append((abs(r["ml"]-r["actual"]),abs(c["total"]-r["actual"])))
            else:
                p=c["over_probability"];new=score_position(p,.5,int(r["actual"]>r["line"]))
                if r.get("ml_probability") is not None:prob.append((r["ml_probability"],p,int(r["actual"]>r["line"])))
            pairs.append((old,new))
        matched=[(a,b) for a,b in pairs if a in ("hit","miss") and b in ("hit","miss")]
        def mean(v):return round(sum(v)/len(v),6) if v else None
        result[method]={"frozen":len(eligible),"graded":len(graded),"pending":len(eligible)-len(graded),"pushes":pushes,
            "paired_decisions":len(matched),"ml_hits":sum(a=="hit" for a,b in matched),"candidate_hits":sum(b=="hit" for a,b in matched),
            "ml_no_picks":sum(a=="no_pick" for a,b in pairs),"candidate_no_picks":sum(b=="no_pick" for a,b in pairs),
            "ml_mae":mean([a for a,b in errors]),"candidate_mae":mean([b for a,b in errors]),
            "paired_probabilities":len(prob),"ml_brier":mean([(a-y)**2 for a,b,y in prob]),"candidate_brier":mean([(b-y)**2 for a,b,y in prob]),
            "ml_log_loss":mean([loss(a,y) for a,b,y in prob]),"candidate_log_loss":mean([loss(b,y) for a,b,y in prob])}
    return result
def payload(rows,history=None):
    weeks=sorted({(r["season"],r["week"]) for r in rows})
    return {"version":VERSION,"research_only":True,"automatic_promotion":False,"production_changed":False,
         "historical_replay":history or {},"records":rows,"summary":summary(rows),
         "weekly":[{"season":s,"week":w,"summary":summary([r for r in rows if cutoff(r)==(s,w)])} for s,w in weeks]}
def main():
    p=argparse.ArgumentParser();p.add_argument("--before-publish",action="store_true");args=p.parse_args()
    prev=read(PATH,{"records":[]});rows=prev["records"]
    if args.before_publish:
        committed=json.loads(subprocess.check_output(["git","show",f"HEAD:{PATH}"],text=True))
        old=index(committed["records"]);now=clock()
        if len(old)!=len(committed["records"]) or len(index(rows))!=len(rows):raise ValueError("Duplicate research receipt")
        # Newly generated rows must actually be committed before kickoff.
        rows=[r for r in rows if r["game_id"] in old or now<=dt(r["kickoff_utc"])-timedelta(minutes=5)]
    else:
        locks=read(Path("data/game-official-pregame-locks.json"),{})["records"]
        finals=read(Path("data/game-official-results.json"),{})["rows"]
        prepared_path=Path("lab/data/nfl-ml-totals-prepared.json")
        prepared=index(read(prepared_path,{}).get("games",[]))
        if prepared:
            committed_at=dt(subprocess.check_output(["git","log","-1","--format=%cI","--",str(prepared_path)],text=True).strip())
            prepared={k:{**v,"published_at_utc":committed_at.isoformat()} for k,v in prepared.items()} if committed_at else {}
        commit=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
        now=clock();rows=grade(freeze(rows,locks,finals,prepared,now,commit),locks,finals,now)
    report=payload(rows,prev.get("historical_replay"))
    if len(index(rows))!=len(rows):raise ValueError("Duplicate research receipt")
    if report!=prev:PATH.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    print("Research only;",len(rows),"prospective records")
if __name__=="__main__":main()
