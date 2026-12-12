"""Build display-only NCAAM final-score frequencies from public compact archives."""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import io
import json
from pathlib import Path

from college_basketball import project as mbb


def frequencies(sources,first=2017,last=2026):
    matches={}; conflicts=set()
    for raw in sources:
        for r in csv.DictReader(io.StringIO(raw)):
            try:
                year,day,win,lose,hi,lo=(int(r[k]) for k in ("Season","DayNum","WTeamID","LTeamID","WScore","LScore"))
            except (ValueError,KeyError,TypeError):
                continue
            if not first<=year<=last or not 0<=day<=365 or min(win,lose)<=0 or win==lose or not 0<=lo<hi<=250:
                continue
            key=year,day,*sorted((win,lose))
            value=win,hi,lo
            if key in matches and matches[key]!=value:
                conflicts.add(key)
            matches[key]=value
    hist=Counter(); points=Counter(); pairs=Counter()
    for k,(win,hi,lo) in matches.items():
        if k not in conflicts:
            hist[k[0]]+=1; points.update((lo,hi)); pairs[lo,hi]+=1
    if not pairs:
        raise ValueError("No completed NCAAM scores in the selected range")
    return {"games":sum(pairs.values()),"season_games":dict(sorted(hist.items())),
            "points":dict(sorted(points.items())),"pairs":[[a,b,n] for (a,b),n in sorted(pairs.items())]}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--regular",type=Path)
    p.add_argument("--tournament",type=Path)
    p.add_argument("--first-season",type=int,default=2017)
    p.add_argument("--last-season",type=int,default=2026)
    p.add_argument("--output",type=Path,default=Path("data/college-basketball-scoreline-counts.json"))
    a=p.parse_args()
    files=[(a.regular,mbb.RESULTS_URL),(a.tournament,mbb.TOURNEY_URL)]
    raw=[(path.read_text() if path else mbb.get(url)).lstrip("\ufeff").replace("\r\n","\n") for path,url in files]
    data=frequencies(raw,a.first_season,a.last_season)
    data.update(first_season=a.first_season,last_season=a.last_season,
                sources=[{"url":url,"sha256_normalized_csv":sha256(body.encode()).hexdigest()}
                         for (_,url),body in zip(files,raw,strict=True)])
    a.output.write_text(json.dumps(data,separators=(",",":"))+"\n")


if __name__=="__main__":
    main()
