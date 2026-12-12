"""Earlier-week NFL player yardage weight replay on the saved feature archive."""
import argparse
import csv
import gzip
import hashlib
import json
import math
from collections import Counter,defaultdict
from pathlib import Path

import numpy as np

from ml_metric_weights import predictor

FIELDS=("new","week","old","prior_games","recent_volume","recent_yards")
MARKETS=("passing_yards","receiving_yards","rushing_yards")


def designs():
    yield "current_core",np.array([1,1,0,0,0,0],dtype=float)
    yield "expanded_equal",np.ones(len(FIELDS))
    for i,field in enumerate(FIELDS):
        for scale in (0,.5,2):
            w=np.ones(len(FIELDS));w[i]=scale
            yield f"{field}:{scale:g}",w


def observations(source):
    counts=Counter();records=[]
    with gzip.open(source,"rt",newline="") as f:
        for r in csv.DictReader(f):
            try:
                y,w=int(r["season"]),int(r["week"])
                m=r["market"];a=float(r["actual"])
                xs=[float(r[k]) for k in FIELDS]
                p=r["player_id"]
            except (KeyError,ValueError,TypeError):continue
            if not p or m not in MARKETS or not all(math.isfinite(v) and v>=0 for v in [*xs,a]):
                continue
            identity=(y,w,p,m)
            counts[identity]+=1;records.append((identity,xs,a))
    return [r for r in records if counts[r[0]]==1]


def run(data):
    paths=list(designs())
    result={}
    for m in MARKETS:
        market=[r for r in data if r[0][3]==m]
        windows=defaultdict(list)
        for key,x,a in market:
            windows[key[:2]].append((x,a))
        out=defaultdict(list)
        for wk in sorted(w for w in windows if w[0]>=2019):
            # Conditioning and shrinkage are based only on earlier weeks.
            train=[(x,a) for k,x,a in market if k[:2]<wk]
            slab=windows[wk]
            if len(train)<100:continue
            test=np.asarray([x for x,a in slab]);actual=np.asarray([a for x,a in slab])
            base=test[:,0]
            for label,p in predictor(np.asarray([x for x,a in train]),np.asarray([a for x,a in train]),test,paths):
                clamp=np.clip(p,.75*base,1.25*base)
                out[label].append((wk,abs(clamp-actual)))
        def score(name,span):
            rows=[e for wk,e in out[name] if wk[0] in span]
            return {"n":sum(len(x) for x in rows),"mae":round(float(np.concatenate(rows).mean()),6)}
        dev={n:score(n,range(2019,2023)) for n,w in paths}
        winner=min(dev,key=lambda n:(dev[n]["mae"],n!="current_core",n))
        labels=list(dict.fromkeys(("current_core","expanded_equal",winner)))
        result[m]={"selected":winner,"development":dev,
                   "holdout":{n:score(n,range(2023,2027)) for n in labels},
                   "holdout_by_season":{y:{n:score(n,{y}) for n in labels} for y in range(2023,2027)}}
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive",type=Path,default=Path("data/ml-card-training.csv.gz"))
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    obj={"production_changed":False,"candidate_count":len(list(designs())),
         "development_years":[2019,2020,2021,2022],"holdout_years":[2023,2024,2025,2026],
         "archive_sha256":hashlib.sha256(a.archive.read_bytes()).hexdigest(),
         "metrics":FIELDS,"statement":"Replayed the portable Ridge formula and prior-only archive with the 25% candidate cap. Historical eligible yardage outcomes, no matched prop line or hit-rate claims. No own-team-volume or opponent-adjustment columns in the frozen archive.",
         "results":run(observations(a.archive))}
    a.output.write_text(json.dumps(obj,indent=2)+"\n")
    for m,o in obj["results"].items():print(m,o["selected"],o["holdout"],o["holdout_by_season"])


if __name__=="__main__":
    main()
