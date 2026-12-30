"""User-approved capped combined NFL ML score-center overlay, never a market-line input.

Raw rotating algorithm values stay unchanged. The selected card carries a separate
combined candidate with exact independent prior-only inputs, retained in snapshots.
"""
from collections import defaultdict
from datetime import timedelta
from pathlib import Path
import hashlib, json, math, os, subprocess, re
from datetime import datetime
def stamp(value):
    try:
        d=datetime.fromisoformat(str(value).replace("Z","+00:00"));return d if d.tzinfo else None
    except (TypeError,ValueError):return None

MODEL="combined_total_v1"
REASON="approved_combined_total"
BASE_MODELS={"current","ridge","random_forest","gradient_boosting","xgboost"}
METHODS={"base","points_per_play","advanced_scoring","combined_scoring","recent_combined","recent_bias"}
def num(x):return type(x) in (int,float) and math.isfinite(x)
def enabled():return os.getenv("FOURTHDOWN_ML_COMBINED_TOTAL")!="off"
def corrected(raw,ppp,advanced):
    base=round(raw,2)
    delta=round(max(-4.,min(4.,.5*((ppp+advanced)/2-base))),2)
    return round(base+delta,2)
def value_for(method,raw,ppp,advanced,recent=None,recent_pairs=(),target=None):
    if method=="base":return raw
    if method=="points_per_play":return corrected(raw,ppp,ppp)
    if method=="advanced_scoring":return corrected(raw,advanced,advanced)
    if method=="combined_scoring":return corrected(raw,ppp,advanced)
    if method=="recent_combined" and num(recent):return corrected(raw,ppp,recent)
    if method=="recent_bias":
        from research.nfl_recent_total_bias import calculate
        return calculate(recent_pairs,target,raw)
    return None
def load_method(live):
    try:
        p=json.loads(Path("lab/data/nfl-ml-totals-policy.json").read_text())
        if p.get("version")!="nfl-total-guarded-promotion-v1" or p.get("method") not in METHODS:return "combined_scoring"
        if not isinstance(p.get("effective_week"),list) or tuple(p["effective_week"])>(live["season"],live["week"]):return "combined_scoring"
        when=stamp(p.get("evaluated_at"));fore=stamp(live.get("generated_at_utc"))
        if not when or not fore or when>fore:return "combined_scoring"
        return p["method"]
    except (OSError,ValueError,KeyError,TypeError):return "combined_scoring"
def valid_selection(row):
    try:
        from live.publish_regular_ppp import proof_valid
        proof=row["combined_total_source"];g=proof["game"];p=proof["ppp_input"];adv=proof["advanced"]
        sel=row["selected"];prior=proof["prior_model"];raw=row["predictions"][prior]
        chosen=row["predictions"][MODEL]
        fore,batch,kick,gen,pub=(stamp(x) for x in (row["source_forecast_at_utc"],row["generated_at_utc"],row["kickoff_utc"],adv["generated_at_utc"],adv["published_at_utc"]))
        if (row["player_id"]!="GAME" or row["market"]!="game_total" or sel["model"]!=MODEL or sel["reason"]!=REASON
            or prior not in BASE_MODELS or not all(num(x) for x in (raw,chosen,adv["model_total"],p["candidate_total"]))
            or raw!=proof["raw_value"] or not 0<raw<100 or not 0<adv["model_total"]<100 or not 0<p["candidate_total"]<100
            or chosen!=value_for(proof.get("method","combined_scoring"),raw,p["candidate_total"],adv["model_total"],adv.get("recent_model_total"),proof.get("recent_pairs",[]),(g["season"],g["week"]))
            or not all((fore,batch,kick,gen,pub)) or not gen<=pub<=fore<=batch<=kick-timedelta(minutes=30)
            or not isinstance(adv["training_games"],int) or adv["training_games"]<200 or sel["samples"]!=adv["training_games"]
            or not 1<=g["week"]<=18 or adv["trained_before"]!=[g["season"],g["week"]]
            or row["game_id"]!=g["game_id"] or stamp(g["kickoff_utc"])!=kick
            or any(adv[k]!=g[k] for k in ("game_id","home","away","season","week","kickoff_utc"))
            or not re.fullmatch(r"[0-9a-f]{40}",str(adv["artifact_commit"])) or not re.fullmatch(r"[0-9a-f]{64}",str(adv["artifact_sha256"]))):
            return False
        return proof_valid(g,p,fore,batch,check_gate=False)
    except (KeyError,TypeError,ValueError,AttributeError):return False
def load_advanced(path=Path("lab/data/nfl-ml-totals-prepared.json")):
    try:
        raw=path.read_bytes();data=json.loads(raw)
        if data.get("version")!="nfl-advanced-totals-v1" or data.get("research_only") is not True:return {}
        commit=subprocess.check_output(["git","log","-1","--format=%H","--",str(path)],text=True).strip()
        published=subprocess.check_output(["git","show","-s","--format=%cI",commit],text=True).strip()
        if not stamp(published) or len(commit)!=40:return {}
        groups=defaultdict(list)
        for r in data["games"]:
            # Probability coefficients stay in the Lab. Only independent scoring
            # evidence is included in the live card.
            fields=("game_id","home","away","season","week","kickoff_utc","generated_at_utc","trained_before","training_games","model_total","source")
            groups[r["game_id"]].append({**{k:r[k] for k in fields},"recent_model_total":r.get("recent_model_total"),"artifact_commit":commit,"artifact_sha256":hashlib.sha256(raw).hexdigest(),"published_at_utc":published})
        return {k:v[0] for k,v in groups.items() if len(v)==1}
    except (OSError,KeyError,TypeError,ValueError,subprocess.SubprocessError):return {}
def apply(candidates,live,advanced,locks,now,method=None,finals=()):
    if not enabled() or not advanced or not isinstance(locks,list):return candidates
    from live.publish_regular_margin import final_ids
    from live.publish_regular_ppp import proof_valid
    stamp_at=stamp(live.get("generated_at_utc"))
    if not stamp_at or not stamp_at<=now or now-stamp_at>timedelta(minutes=45):return candidates
    method=method or load_method(live)
    if method not in METHODS:return candidates
    recent_pairs=[]
    if method=="recent_bias":
        from tools.nfl_ml_totals_lab import prior_pairs
        recent_pairs=[(gid,m,a) for l,m,a,gid in prior_pairs(locks,finals,(live["season"],live["week"]),now)]
        recent_pairs=[x for x in recent_pairs if 0<=((live["season"]-int(x[0].split("_")[0]))*18+live["week"]-int(x[0].split("_")[1])-1)<6]
    blocked=final_ids(locks);games=defaultdict(list);groups=defaultdict(list)
    for g in live.get("games",[]):games[g.get("game_id")].append(g)
    for r in candidates:
        if r.get("player_id")=="GAME":groups[(r.get("game_id"),r.get("market"))].append(r)
    out=[]
    for r in candidates:
        gid=r.get("game_id");adv=advanced.get(gid)
        if (r.get("player_id")!="GAME" or r.get("market")!="game_total" or not adv or gid in blocked
            or len(games[gid])!=1 or len(groups[gid,"game_total"])!=1 or len(groups[gid,"game_margin_home"])!=1):
            out.append(r);continue
        g=games[gid][0];kick=stamp(g.get("kickoff_utc"));p=g.get("regular_ppp_input")
        marginrow=groups[gid,"game_margin_home"][0];marginmodel=(marginrow.get("selected") or {}).get("model","current")
        margin=marginrow.get("predictions",{}).get(marginmodel)
        prior=(r.get("selected") or {}).get("model","current")
        raw=(r.get("predictions") or {}).get(prior)
        if (not kick or now>kick-timedelta(minutes=30) or prior not in BASE_MODELS or MODEL in r.get("predictions",{})
            or stamp(r.get("source_forecast_at_utc"))!=stamp_at or stamp(r.get("kickoff_utc"))!=kick
            or not num(raw) or not num(margin) or not num(adv.get("model_total")) or type(adv.get("training_games")) is not int or not proof_valid(g,p,stamp_at,now)):
            out.append(r);continue
        value=value_for(method,raw,p["candidate_total"],adv["model_total"],adv.get("recent_model_total"),recent_pairs,(g["season"],g["week"]))
        if not num(value) or value<=abs(margin) or value<=0:
            out.append(r);continue
        sel=r.get("selected") or {}
        updated={**r,"predictions":{**r["predictions"],MODEL:value},"prior_selected":r.get("selected"),
            "selected":{"model":MODEL,"reason":REASON,"samples":adv["training_games"],"season":sel.get("season"),"week":sel.get("week")},
            "combined_total_source":{"game":{k:g[k] for k in ("game_id","home","away","season","week","kickoff_utc")},
                 "raw_value":raw,"prior_model":prior,"method":method,"recent_pairs":recent_pairs,"ppp_input":p,"advanced":adv}}
        out.append(updated if valid_selection(updated) else r)
    return out
