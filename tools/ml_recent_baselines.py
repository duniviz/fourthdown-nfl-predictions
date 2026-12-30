"""Recent same-line NFL ML algorithm selection, never reconstruct missing forecasts."""
from collections import defaultdict
from datetime import timedelta
from pathlib import Path
import json,re,math
from tools.weekly_card_comparison import (stamp,number,unique_map,batch_value,count_pair,count_lock_key,MARKETS,BATCH_MARKETS,pick_result)
from tools.nfl_ml_totals_lab import verified_lock, final_total
BASE=("current","ridge","random_forest","gradient_boosting","xgboost")
COUNT=("player_pass_completions","player_rush_attempts","player_receptions")
YARDS=("passing_yards","rushing_yards","receiving_yards")
VERSION="verified-season-baseline-v1"
SEED={"game_margin_home":("current",50,24,9.950944,.476572),"game_total":("gradient_boosting",51,23,11.445033,.443269),
      "player_pass_completions":("ridge",107,54,5.663190,.514595),"player_rush_attempts":("gradient_boosting",169,87,4.918488,.523493)}
def read(root,name,key):
    try:return json.loads((root/name).read_text())[key]
    except (OSError,ValueError,KeyError,TypeError):return []
def wk(gid):
    try:return tuple(map(int,gid.split("_")[:2]))
    except (ValueError,AttributeError):return None
def commit_proof(b):
    return re.fullmatch(r"[0-9a-f]{40}",str(b.get("source_commit") or "")) is not None and stamp(b.get("published_at_utc")) is not None
def cohort(root,target,now):
    rows=defaultdict(list)
    locks=unique_map(read(root,"game-official-pregame-locks.json","records"),lambda r:r.get("game_id"))
    finals=unique_map(read(root,"game-official-results.json","rows"),lambda r:r.get("game_id"))
    def eligible(gid,kick):
        t=wk(gid)
        return t and t[0]==target[0] and 0<target[1]-t[1]<=6 and kick and kick+timedelta(hours=8)<=now
    for gid,lock in locks.items():
        kick,cap,fore=(stamp(lock.get(k)) for k in ("kickoff_utc","captured_at_utc","forecast_at_utc"))
        if not eligible(gid,kick) or not verified_lock(lock):continue
        f=finals.get(gid);a=final_total(lock,f)
        if a is None:continue
        for market,actual,line in [("game_total",a,number(lock.get("dk_total"))),("game_margin_home",number(f["home_score"])-number(f["away_score"]),number(lock.get("dk_home_spread")))]:
            if line is None or (pick_result(market,0,actual,line)=="push"):continue
            if market=="game_margin_home":
                q,o=stamp(lock.get("dk_home_spread_updated_at_utc")),stamp(lock.get("dk_home_spread_observed_at_utc"))
                if not q or not o or not q<=o<=cap or o-q>timedelta(hours=2) or f.get("dk_home_spread")!=line:continue
            b=lock.get("game_ml_card_evidence",{}).get(market) or {}
            p=b.get("predictions") or {};chosen=(b.get("selected") or {}).get("model")
            if not commit_proof(b) or batch_value(b,None,fore,cap,kick) is None or not all(number(p.get(k)) is not None for k in BASE):continue
            rows[market].append((wk(gid)[1],actual,line,{k:number(p[k]) for k in BASE},number(p.get(chosen))))
    snapshots=unique_map(read(root,"pregame-snapshots.json","records"),lambda r:(r.get("game_id"),r.get("player_id"),r.get("market")))
    acts=unique_map([r for r in read(root,"player-results.json","rows") if not r.get("dnp") and r.get("played") is not False],lambda r:(r.get("game_id"),r.get("player_id"),r.get("stat_key")))
    recoveries=unique_map(read(root,"count-prop-lineage-recovered.json","records"),lambda r:count_lock_key(r.get("lock") or {}))
    batches=defaultdict(list)
    for file in ("ml-card-batch-history.json","ml-card-batch-recovered.json","ml-card-batch-recovered-week12.json","ml-card-batches.json"):
        for b in read(root,file,"rows"):
            if commit_proof(b):batches[(b.get("game_id"),b.get("player_id"),b.get("market"))].append(b)
    for (gid,pid,m),s in snapshots.items():
        kick,fore,saved,obs=(stamp(s.get(k)) for k in ("kickoff","captured_at","saved_at_utc","dk_captured_at"))
        if not pid or not eligible(gid,kick) or not all((fore,saved,obs)) or not fore<=saved<kick or not obs<=saved:continue
        provider=stamp(s.get("dk_provider_updated_at_utc"))
        if provider and not provider<=obs:continue
        stat=MARKETS.get(m);row=acts.get((gid,pid,stat));line=number(s.get("dk_line"))
        if not row or line is None or line!=number(row.get("dk_line")) or row.get("team")!=s.get("team") or row.get("player")!=s.get("player"):continue
        actual=number(row.get("actual"));reg=number(s.get("projection"));actual_reg=number(row.get("projection"))
        if actual is None or actual==line or reg is None or actual_reg is None or abs(reg-actual_reg)>.11:continue
        market=BATCH_MARKETS.get(stat,stat)
        if market not in COUNT+YARDS:continue
        b=None
        if market in COUNT:
            proof=s.get("count_ml_card_evidence")
            if s.get("count_source_sha256") and count_pair(s,proof):b=proof
            rec=recoveries.get(count_lock_key(s))
            if not b and rec and count_pair({**s,"count_source_sha256":rec.get("count_source_sha256")},rec.get("batch")):b=rec["batch"]
            if not b and not s.get("count_source_sha256"):
                # Legacy exact source-generation match with real publication time,
                # never rely on a timestamp alone or a postgame recovered estimate.
                matches=[c for c in batches.get((gid,pid,market),[]) if stamp(c.get("source_forecast_at_utc"))==fore and stamp(c.get("kickoff_utc"))==kick and batch_value(c,None,fore,saved,kick)]
                if matches:
                    newest=max(stamp(c["generated_at_utc"]) for c in matches)
                    matches=[c for c in matches if stamp(c["generated_at_utc"])==newest]
                    if len({json.dumps([c["predictions"],c.get("selected")],sort_keys=True) for c in matches})==1:b=matches[0]
        else:
            from tools.yard_prop_lineage import yard_pair
            proof=s.get("yard_ml_card_evidence")
            if yard_pair(s,proof):b=proof
        if not b:continue
        p=b.get("predictions") or {};chosen=(b.get("selected") or {}).get("model")
        if market in COUNT:names=BASE[1:]
        else:
            names=BASE+tuple(n+x for x in ("_recent","_form","_form_recent") for n in BASE[1:]) if b.get("model_version")=="same-refresh-v2" else BASE
        if not all(number(p.get(k)) is not None for k in names) or number(p.get(chosen)) is None:continue
        rows[market].append((wk(gid)[1],actual,line,{k:number(p[k]) for k in names},number(p[chosen])))
    return rows
def choose(rows,market,target,incumbent):
    # Require common exact variant cohort; mixed schemas are not comparable.
    min_games=24 if market.startswith("game_") else 50
    min_weeks=2 if market.startswith("game_") else 3
    if len(rows)<min_games or len({r[0] for r in rows})<min_weeks:return None
    common=set.intersection(*(set(r[3]) for r in rows))
    if not common:return None
    decay=.9 if market.startswith("game_") else .85
    def metrics(name):
        n=hits=0;weighted=error=0.;weekly=defaultdict(lambda:[0,0])
        for week,a,line,p,old in rows:
            v=p[name] if name!="selected" else old
            if v is None:continue
            w=decay**(target[1]-week-1);n+=1;weighted+=w
            hit=pick_result(market,v,a,line)=="hit"
            hits+=hit;error+=w*abs(v-a);weekly[week][0]+=hit;weekly[week][1]+=1
        return dict(n=n,hits=hits,weighted_hit_rate=(sum((decay**(target[1]-week-1))*(pick_result(market,(p[name] if name!="selected" else old),a,line)=="hit") for week,a,line,p,old in rows if (p[name] if name!="selected" else old) is not None)/weighted if weighted else 0),mae=error/weighted if weighted else float("inf"),weeks=dict(weekly))
    scores={k:metrics(k) for k in common};scores["selected"]=metrics("selected")
    current=incumbent if incumbent in common else "selected"
    if market=="game_margin_home":best=min(common,key=lambda k:(scores[k]["mae"],-scores[k]["weighted_hit_rate"],k!=current,k))
    else:best=max(common,key=lambda k:(scores[k]["weighted_hit_rate"],-scores[k]["mae"],k==current,k))
    comparison=scores[current];test=scores[best]
    if best==current:return best,test
    # The raw margin baseline is primarily an error/winner model; line-based
    # markets use weighted hit rate with same-cohort weekly checks.
    if market=="game_margin_home":
        return (best,test) if test["mae"]<comparison["mae"] and test["hits"]>=comparison["hits"]-1 else None
    last=sorted(test["weeks"])[-3:]
    improvements=sum(test["weeks"][w][0]>=comparison["weeks"].get(w,[0])[0] for w in last)
    if (test["hits"]>=comparison["hits"]+2 and test["weighted_hit_rate"]>comparison["weighted_hit_rate"] and improvements>=2):
        return best,test
    return None
def override(decisions,target,rotation,root,now,markets=None):
    out=dict(decisions);market_set=set(markets or ("game_margin_home","game_total",*COUNT,*YARDS))
    prior=rotation.get("decisions",{})
    existing=rotation.get("season")==target[0] and rotation.get("week")==target[1]
    # Keep a weekly decision stable during that slate; no partial-week cherry picking.
    for m in market_set:
        if existing and (prior.get(m) or {}).get("selection_reason")==VERSION:out[m]=prior[m]
    if target==(2026,17):
        for m,(model,n,hits,mae,weighted) in SEED.items():
            if m in market_set:
                out[m]={"model":model,"samples":n,"season":2026,"week":16,"mae":round(mae,3),"hits":hits,"weighted_hit_rate":weighted,"comparison_range":"weeks 13–16","selection_reason":VERSION}
        return out
    cohorts=cohort(root,target,now)
    for m in market_set:
        if existing and (out.get(m) or {}).get("selection_reason")==VERSION:continue
        if not cohorts[m]:
            if (prior.get(m) or {}).get("selection_reason")==VERSION:
                out[m]=prior[m]
            continue
        old=(prior.get(m) or out.get(m) or {}).get("model")
        chosen=choose(cohorts[m],m,target,old)
        if chosen:
            model,stats=chosen
            out[m]={"model":model,"samples":stats["n"],"season":target[0],"week":target[1]-1,"mae":round(stats["mae"],3),
                    "hits":stats["hits"],"weighted_hit_rate":round(stats["weighted_hit_rate"],6),"comparison_range":f"weeks {min(stats['weeks'])}–{max(stats['weeks'])}","selection_reason":VERSION}
        elif (prior.get(m) or {}).get("selection_reason")==VERSION:
            out[m]=prior[m]
    return out
