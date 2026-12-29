"""Freeze one official game forecast and DK quote from pre-kickoff observations.

An official pair needs a forecast from at most 90 minutes before the
30-minute cutoff and a fresh verified quote. Otherwise the active window saves an early
checkpoint and replaces it, once, with the freshest pre-kickoff quote at
about T-30 (last_available). Games outside that window, and every lock whose
kickoff has already passed, are left unchanged.
"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from live.game_pregame_observations import committed_game_cards, dt
from live.game_simulation_receipts import preserve as save_simulations
from tools.weekly_card_comparison import published_game_cards
from live.pregame_capture_guard import ACTIVE_WINDOW, LOCK_LEAD, LOCK_TOLERANCE, QUOTE_MAX_AGE

ROOT=Path("data")
SOURCE=ROOT/"game-pregame-observations.json"
OUT=ROOT/"game-official-pregame-locks.json"
FINAL_STATUSES=("official","last_available","forecast_only")

def select(records, existing, now):
    locked={str(r["game_id"]):r for r in existing if isinstance(r,dict) and r.get("game_id")}
    grouped={}
    for row in records:
        if not isinstance(row,dict) or not row.get("game_id"):
            continue
        kickoff=dt(row.get("kickoff_utc"))
        forecast=dt(row.get("forecast_at_utc"))
        quote=dt(row.get("dk_at_utc"))
        captured=dt(row.get("captured_at_utc"))
        if not kickoff or not forecast or not quote or not captured or not (kickoff-LOCK_LEAD<=now<kickoff):
            continue
        cutoff=kickoff-LOCK_LEAD
        earliest=cutoff-timedelta(minutes=90)
        # At the T-30 trigger, use the freshest observation captured by
        # this run. A delayed runner can still lock a newer snapshot any time
        # before kickoff; never include a post-kick observation.
        if not (earliest<=forecast<=captured<=now and _fresh(quote,kickoff) and quote<=captured):
            continue
        if row.get("projected_margin_home") is None or row.get("projected_total") is None:
            continue
        if row.get("dk_home_spread") is None and row.get("dk_total") is None:
            continue
        key=str(row["game_id"])
        if key in locked:
            continue
        rank=(min(forecast,quote),max(forecast,quote),len(row.get('game_ml_card_evidence') or {}))
        if key not in grouped or rank>grouped[key][0]:
            grouped[key]=(rank,row)
    for key,(_,row) in grouped.items():
        kickoff=dt(row["kickoff_utc"])
        cutoff=kickoff-LOCK_LEAD
        status="last_available" if now>cutoff+LOCK_TOLERANCE else "official"
        locked[key]={**row,"lock_cutoff_utc":cutoff.isoformat(),"lock_status":status}
    return sorted(locked.values(),key=lambda x:(str(x.get("kickoff_utc")),str(x.get("game_id"))))

def _quote_at(row):
    return dt(row.get("dk_at_utc")) if isinstance(row,dict) else None

def _fresh(quote_at, kickoff):
    return bool(quote_at and kickoff-QUOTE_MAX_AGE <= quote_at < kickoff)

def _best_quote(observations, gid, kickoff, cutoff, now):
    eligible=[]
    for row in observations:
        if not isinstance(row,dict) or row.get("game_id")!=gid or dt(row.get("kickoff_utc"))!=kickoff:
            continue
        captured=dt(row.get("captured_at_utc"))
        quote=_quote_at(row)
        if not captured or not quote or not quote<=captured<=now<kickoff:
            continue
        eligible.append(row)
    if not eligible:
        return None
    pre=[row for row in eligible if dt(row["captured_at_utc"])<=cutoff and _fresh(_quote_at(row),kickoff)]
    pool=pre or (eligible if now+LOCK_TOLERANCE>=cutoff else [])
    return max(pool, key=_quote_at)

def freeze(live, observations, old, now, card_batches=()):
    indexed={r["game_id"]:r for r in old if isinstance(r,dict) and r.get("game_id")}
    final=[r for r in old if isinstance(r,dict) and r.get("lock_status")!="early_pregame"]
    for row in select(observations, final, now):
        indexed[row["game_id"]]=row
    stamp=dt(live.get("generated_at_utc"))
    for g in live.get("games",[]):
        gid=g.get("game_id")
        kickoff=dt(g.get("kickoff_utc"))
        if not gid or not stamp or not kickoff or not stamp<=now<kickoff:
            continue
        old_row=indexed.get(gid)
        previous=dt(old_row.get("kickoff_utc")) if isinstance(old_row,dict) else None
        kickoff_changed=bool(previous and previous!=kickoff)
        if kickoff_changed:
            # A moved kickoff can be replaced only while the previous kickoff
            # is still in the future. After that, keep the historical lock.
            if now>=previous:
                continue
            old_row=None
        if not (timedelta(0)<kickoff-now<=ACTIVE_WINDOW or kickoff_changed):
            continue
        if not all(isinstance(g.get(k),(int,float)) and not isinstance(g[k],bool)
                   for k in ("projected_total","projected_margin_home")):
            continue
        cutoff=kickoff-LOCK_LEAD
        best=_best_quote(observations, gid, kickoff, cutoff, now)
        chosen=best
        quote=_quote_at(best)
        old_quote=_quote_at(old_row)
        if old_row and old_quote and old_quote<kickoff and (not quote or old_quote>=quote):
            chosen=old_row
            quote=old_quote
        if old_row and old_row.get("lock_status") in FINAL_STATUSES and not kickoff_changed:
            # A fresh final lock stays put. A stale one can still take a newer
            # pre-kickoff quote. Completed games never reach this loop.
            if _fresh(old_quote, kickoff) or not (quote and (old_quote is None or quote>old_quote)):
                continue
        at_lock=now+LOCK_TOLERANCE>=cutoff
        forecast_fresh=kickoff-(LOCK_LEAD+timedelta(minutes=90))<=stamp<kickoff
        quote_fresh=_fresh(quote, kickoff)
        if not at_lock or not forecast_fresh:
            status="early_pregame"
        elif quote_fresh:
            status="last_available" if now>cutoff+LOCK_TOLERANCE else "official"
        else:
            # Preserve the pregame forecast when DK is unavailable, while
            # leaving missing spread/total fields empty for honest grading.
            status="forecast_only"
        row={k:g.get(k) for k in ("game_id","season","week","home","away","predicted_winner","projected_home_score",
             "projected_away_score","projected_margin_home","projected_total")}
        row.update(kickoff_utc=kickoff.isoformat(),forecast_at_utc=stamp.isoformat(),dk_total=None,dk_home_spread=None,dk_at_utc=None)
        if isinstance(g.get("game_ml_shadow"),dict):
            row["game_ml_shadow"]=g["game_ml_shadow"]
        if isinstance(g.get("regular_margin_weighting"),dict):
            row["regular_margin_weighting"]=g["regular_margin_weighting"]
        if isinstance(g.get("regular_total_calibration"),dict):
            row["regular_total_calibration"]=g["regular_total_calibration"]
        if isinstance(g.get("regular_qbr_calibration"),dict):
            row["regular_qbr_calibration"]=g["regular_qbr_calibration"]
        if isinstance(g.get("regular_ppp_calibration"),dict):
            row["regular_ppp_calibration"]=g["regular_ppp_calibration"]
        cards=published_game_cards(g,stamp,now,kickoff,card_batches)
        if cards:
            row["game_ml_card_evidence"]=cards
        if quote_fresh and chosen:
            row.update({k:chosen.get(k) for k in ("dk_total","dk_home_spread","dk_at_utc",
                        "dk_total_observed_at_utc","dk_home_spread_observed_at_utc") if k in chosen})
        row.update(lock_status=status,lock_cutoff_utc=cutoff.isoformat(),captured_at_utc=now.isoformat(),
                   source="published pregame forecast and available verified DK observations")
        if not old_row or any(old_row.get(k)!=v for k,v in row.items() if k!="captured_at_utc"):
            indexed[gid]=row
    return list(indexed.values())

def main(card_batches=None, game_ids=None):
    now=datetime.now(timezone.utc)
    observations=json.loads(SOURCE.read_text()).get("records",[])
    old=json.loads(OUT.read_text()).get("records",[]) if OUT.exists() else []
    live=json.loads((ROOT/"live-v2.json").read_text())
    if game_ids is not None:
        # Targeted automated capture is restricted to not-yet-final game IDs.
        # Keep all existing locks in the output; never reconsider their rows.
        live={**live,"games":[g for g in live.get("games",[]) if str(g.get("game_id")) in game_ids]}
        observations=[r for r in observations if str(r.get("game_id")) in game_ids]
    records=freeze(live, observations, old, now,
                   committed_game_cards() if card_batches is None else card_batches)
    try:
        simulation_feed=json.loads((ROOT/"simulations.json").read_text())
        save_simulations(records,old,simulation_feed,lambda:datetime.now(timezone.utc))
    except (OSError,ValueError,TypeError,KeyError) as exc:
        print(f"NFL simulation receipts unavailable: {type(exc).__name__}")
    records.sort(key=lambda r:(str(r.get("kickoff_utc")),str(r.get("game_id"))))
    OUT.write_text(json.dumps({"schema_version":1,"records":records},indent=2)+"\n")
    print(f"Official game locks: {len(records)} total; {len(records)-len(old)} new")

if __name__=="__main__":
    main()

