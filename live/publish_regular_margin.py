"""Apply the approved Regular NFL spread/margin weights after ML and prop generation."""
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path

from live.game_pregame_observations import dt
from live.pregame_capture_guard import LOCK_LEAD

VERSION="epa-margin-v2"
FINAL={"official","last_available","forecast_only"}


def final_ids(locks):
    return {str(r["game_id"]) for r in locks if r.get("game_id") and r.get("lock_status") in FINAL}


def calculate(g, delta):
    original=g["projected_margin_home"]
    total=g["projected_total"]
    if not all(type(v) in (int,float) and math.isfinite(v) for v in (original,total,delta)) or total<=0:
        return None
    margin=round(max(-total,min(total,original+delta)),2)
    return {
        "projected_margin_home":margin,
        "projected_home_score":round((total+margin)/2,1),
        "projected_away_score":round((total-margin)/2,1),
        "predicted_winner":g["home"] if margin>0 else g["away"],
        "regular_margin_weighting":{"version":VERSION,"prior_margin":original,
                                    "applied_delta":round(margin-original,2)}
    }


def apply(data, history, locks, now, enabled=True):
    """Only future unlocked Regular margins change; prior archives never change."""
    final=final_ids(locks)
    current={}
    published=dt(data.get("generated_at_utc"))
    if not published or published>now:
        raise ValueError("Regular margin requires a current pregame forecast")
    count=0
    for g in data["games"]:
        delta=g.pop("_regular_epa_margin_delta",None)
        gid=str(g["game_id"])
        kickoff=dt(g.get("kickoff_utc"))
        margin_active=(g.get("game_ml_shadow",{}).get("markets",{}).get("game_margin_home",{})
                       .get("active") is True)
        if not enabled or delta is None or gid in final or not kickoff or kickoff-LOCK_LEAD<=now or margin_active:
            continue
        update=calculate(g,delta)
        if update is None:
            continue
        g.update(update)
        current[gid]=delta
        count+=1
    for g in history["games"]:
        # Archive only newly generated rows for this publish; already saved
        # generations, including first versions from earlier in a week, stay intact.
        if dt(g.get("published_at_utc"))!=published:
            continue
        g.pop("_regular_epa_margin_delta",None)
        delta=current.get(str(g["game_id"]))
        if delta is not None and dt(g.get("kickoff_utc")) and dt(g["kickoff_utc"])>now:
            update=calculate(g,delta)
            if update:
                g.update(update)
    return count


def main():
    live,history,locks=(Path("data")/f for f in
                        ("live-v2.json","v2-history.json","game-official-pregame-locks.json"))
    now=datetime.now(timezone.utc)
    data=json.loads(live.read_text())
    history_data=json.loads(history.read_text())
    lock_data=json.loads(locks.read_text())["records"]
    enabled=os.environ.get("FOURTHDOWN_REGULAR_MARGIN_WEIGHTING","")!="off"
    count=apply(data,history_data,lock_data,now,enabled)
    for path,value in ((live,data),(history,history_data)):
        pending=path.with_suffix(".regular-margin.tmp")
        pending.write_text(json.dumps(value,indent=2,allow_nan=False)+"\n")
        pending.replace(path)
    print(f"{VERSION}: applied to {count} unlocked NFL Regular margins; totals untouched")


if __name__=="__main__":
    main()
