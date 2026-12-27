"""Prospective paired player point/median/mode research. No historical reconstruction."""
import json
from collections import defaultdict, Counter
from datetime import datetime, timezone
from pathlib import Path
from math import isfinite

MARKETS={"player_pass_yds":"passing_yards","player_rush_yds":"rushing_yards","player_rec_yds":"receiving_yards",
 "player_pass_attempts":"attempts","player_pass_completions":"completions","player_rush_attempts":"carries","player_receptions":"receptions"}
COUNTS={"attempts","completions","carries","receptions"}

def stamp(v):
    try:
        t=datetime.fromisoformat(str(v).replace("Z","+00:00"))
        return t if t.tzinfo else None
    except (ValueError, TypeError): return None

def number(v):
    if isinstance(v,bool): return None
    try:
        v=float(v)
        return v if isfinite(v) else None
    except (ValueError, TypeError): return None

def unique(rows,key):
    out={}
    for r in rows:
        k=key(r)
        if k in out and out[k]!=r: out[k]=None
        elif k not in out: out[k]=r
    return out

def evidence(rows,simulations,player_source,count_source,rotation,now,live=None):
    """Attach only pre-kickoff published, matching simulation inputs and exact DK quote."""
    def key(r):return (str(r.get("game_id")),str(r.get("player_id")),r.get("stat_key"))
    sims=unique(simulations.get("players",[]),key)
    players=unique(player_source.get("players",[]),key)
    cards=unique(rotation.get("candidates",[]),lambda r:(str(r.get("game_id")),str(r.get("player_id")),r.get("market")))
    sim_at=stamp(simulations.get("generated_at_utc"))
    player_at=stamp(player_source.get("generated_at_utc"))
    source_at=stamp(simulations.get("player_forecast_generated_at_utc"))
    for r in rows:
        # Keep existing proof unchanged for completed games.
        k=stamp(r.get("kickoff"))
        if not k or now>=k: continue
        old=r.pop("simulation_research_evidence",None)
        if old and all(old.get(x)==r.get(x) for x in ("captured_at","dk_captured_at","dk_provider_updated_at_utc","dk_line","projection","kickoff")):
            r["simulation_research_evidence"]=old
        s=MARKETS.get(r.get("market"))
        if s is None:continue
        forecast=stamp(r.get("captured_at")); saved=stamp(r.get("saved_at_utc")); quote=stamp(r.get("dk_captured_at")); provider=stamp(r.get("dk_provider_updated_at_utc"))
        if not all((forecast,saved,quote,provider,sim_at,player_at,source_at)) or not (
            provider<=quote<=saved<=now<k and forecast<=saved and source_at==player_at<=sim_at<=saved):
            continue
        ident=(str(r.get("game_id")),str(r.get("player_id")),s)
        sim=sims.get(ident); p=players.get(ident)
        point=number(r.get("projection")); line=number(r.get("dk_line"))
        if not sim or not p or point is None or line is None or line<=0 or sim.get("simulations")!=10000:continue
        if number(p.get("projection"))!=point or number(sim.get("mean_projection"))!=round(point,1):continue
        if s in COUNTS:
            if not r.get("count_source_sha256") or stamp(count_source.get("generated_at_utc"))!=forecast:continue
        elif forecast!=player_at:continue
        med=number(sim.get("median"))
        if med is None:continue
        models={"regular":{"point":point,"median":med}}
        if s in COUNTS and number(sim.get("mode")) is not None: models["regular"]["mode"]=number(sim["mode"])
        # The displayed ML candidate is selected by the current rotation when eligible.
        # A point match alone is insufficient: require same saved source, same candidate.
        c=cards.get((ident[0],ident[1],r["market"] if s in COUNTS else s))
        selected=(c or {}).get("selected") or {}
        ml=None if s in COUNTS else number((p.get("player_ml_shadow") or {}).get("candidate"))
        if c and rotation.get("research_only") is True and live and rotation.get("forecast_generated_at_utc")==live.get("generated_at_utc") and rotation.get("season")==live.get("season") and rotation.get("week")==live.get("week") and stamp(rotation.get("generated_at_utc")) is not None and stamp(rotation["generated_at_utc"])<=saved:
            rotation_source=rotation.get("count_generated_at_utc" if s in COUNTS else "player_generated_at_utc")
            selected_value=number((c.get("predictions") or {}).get(selected.get("model")))
            if stamp(rotation_source)==forecast and stamp(c.get("source_forecast_at_utc"))==forecast and stamp(c.get("kickoff_utc"))==k and selected_value is not None and selected.get("model") in {a+b for a in ("ridge","random_forest","gradient_boosting","xgboost") for b in ("","_recent","_form","_form_recent")} and isinstance(selected.get("samples"),int) and selected["samples"]>=10:
                ml=selected_value
        if ml is not None and sim.get("ml_simulations")==10000 and number(sim.get("ml_candidate_projection"))==round(ml,1) and number(sim.get("ml_median")) is not None:
            models["ml"]={"point":ml,"median":number(sim["ml_median"])}
            if s in COUNTS and number(sim.get("ml_mode")) is not None: models["ml"]["mode"]=number(sim["ml_mode"])
        r["simulation_research_evidence"]={**{x:r.get(x) for x in ("captured_at","dk_captured_at","dk_provider_updated_at_utc","dk_line","projection","kickoff")},
         "saved_at_utc":r["saved_at_utc"],"simulation_generated_at_utc":simulations["generated_at_utc"],"player_forecast_generated_at_utc":simulations["player_forecast_generated_at_utc"],"models":models,"draws":10000}
    return rows

def grade(rows,actuals,finals):
    actual=unique(actuals,lambda r:(str(r.get("game_id")),str(r.get("player_id")),r.get("stat_key")))
    final=unique(finals,lambda r:str(r.get("game_id")))
    groups=defaultdict(list); pending=0
    for r in rows:
        e=r.get("simulation_research_evidence")
        if not e:continue
        if not all(e.get(x)==r.get(x) for x in ("captured_at","dk_captured_at","dk_provider_updated_at_utc","dk_line","projection","kickoff")):continue
        kickoff=stamp(e.get("kickoff")); saved=stamp(e.get("saved_at_utc")); sim=stamp(e.get("simulation_generated_at_utc")); quote=stamp(e.get("dk_captured_at")); provider=stamp(e.get("dk_provider_updated_at_utc")); forecast=stamp(e.get("captured_at"))
        if not all((kickoff,saved,sim,quote,provider,forecast)) or not (provider<=quote<=saved<kickoff and forecast<=saved and sim<=saved) or e.get("draws")!=10000:continue
        f=final.get(str(r.get("game_id")))
        a=actual.get((str(r.get("game_id")),str(r.get("player_id")),MARKETS.get(r.get("market"))))
        y=number((a or {}).get("actual")); line=number(e.get("dk_line"))
        if not f or stamp(f.get("kickoff_utc"))!=kickoff or number(f.get("home_score")) is None or number(f.get("away_score")) is None or y is None or line is None:
            pending+=1; continue
        for model,values in e.get("models",{}).items():
            point=number(values.get("point"))
            for comparison in ("median","mode"):
                alternative=number(values.get(comparison))
                if point is None or alternative is None:continue
                groups[(model,comparison,MARKETS[r["market"]])].append((y,line,point,alternative))
    def metrics(ls,i):
        err=sum(abs(r[0]-r[i]) for r in ls)/len(ls)
        tallies=Counter("push" if r[0]==r[1] else "no_pick" if r[i]==r[1] else "hit" if (r[0]>r[1])==(r[i]>r[1]) else "miss" for r in ls)
        return {"mae":round(err,3),**{k:tallies[k] for k in ("hit","miss","push","no_pick")}}
    out=[]
    for (model,comparison,market),ls in sorted(groups.items()):
        disagree=[r for r in ls if (r[2]-r[1])*(r[3]-r[1])<0 and r[0]!=r[1]]
        out.append({"model":model,"comparison":comparison,"market":market,"paired":len(ls),"point":metrics(ls,2),comparison:metrics(ls,3),
          "disagree":{"paired":len(disagree),"point_hits":sum((r[0]>r[1])==(r[2]>r[1]) for r in disagree),"alternative_hits":sum((r[0]>r[1])==(r[3]>r[1]) for r in disagree)}})
    return {"generated_at_utc":datetime.now(timezone.utc).isoformat(),"research_only":True,"pending":pending,"groups":out,
      "note":"Same verified frozen quote and actual for both methods. ML coverage only when its displayed candidate matches the simulation. Mode uses unique exact integer mode; no continuous yardage mode. Touchdown/INT outcomes not yet in verified player grade source."}

def main():
    def read(p):return json.loads(Path(p).read_text())
    output=grade(read("data/pregame-snapshots.json")["records"],read("data/player-results.json")["rows"],read("data/game-official-results.json")["rows"])
    path=Path("lab/data/player-simulation-median-review.json");path.write_text(json.dumps(output,indent=2)+"\n")
    print(f"Paired groups: {len(output['groups'])}; pending {output['pending']}")

if __name__=="__main__":main()
