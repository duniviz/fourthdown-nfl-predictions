"""Validate official, timestamped DraftKings market receipts."""
from datetime import datetime
import json,math


def stamp(s):
    return datetime.fromisoformat(s.replace("Z","+00:00"))

def verified(path):
    result={}
    for r in json.loads(path.read_text())["records"]:
        if r.get("source")!="DraftKings" or r.get("lock_status")!="official":
            continue
        try:
            k,c,f=map(stamp,(r["kickoff_utc"],r["captured_at_utc"],r["forecast_at_utc"]))
            if not f<=c<k:
                continue
        except (KeyError,TypeError,ValueError,AttributeError):
            continue
        lines={}
        for i,field in enumerate(("home_spread","total")):
            try:
                q,o=map(stamp,(r["dk_"+field+"_updated_at_utc"],r["dk_"+field+"_observed_at_utc"]))
                line=float(r["dk_"+field])
                if q<=o<=c and math.isfinite(line):
                    lines[i]=line if i==0 else -line
            except (KeyError,TypeError,ValueError,AttributeError):
                continue
        result[r["game_id"]]=(k,r["home"],r["away"],lines)
    return result
