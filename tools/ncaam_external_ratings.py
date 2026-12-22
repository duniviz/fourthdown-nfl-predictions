"""Replay public pregame T-Rank snapshots on a matched NCAAM holdout."""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean
from urllib.request import urlopen
from zipfile import ZipFile

from college_basketball import project as mbb
from tools.ncaa_opponent_study import Inputs, combine, game_time, load_mbb, opponent_rows

ARCHIVE = "https://barttorvik.com/timemachine/bundles/{year}_team_results_daily.zip"
DAILY_MIRROR = "https://basketball-data.billmill.org/ncaam/raw/torvik/{year}/daily/{date}.csv.gz"
MAX_DAILY_BYTES = 512_000
T_RANK_ALIASES = {
    "connecticut": "connecticut", "uconn": "connecticut",
    "olemiss": "mississippi", "brighamyoung": "byu",
    "longbeachstate": "longbeachst", "pennsylvania": "penn",
    "louisianastate": "lsu", "southerncalifornia": "usc",
    "californiabaptist": "calbaptist", "missourikansascity": "umkc",
}
# Explicit ESPN "State" vs Torvik "St." identities verified against the
# dated 2026-12-21 ratings and current D-I schedule. Never globally expand
# "St": it also appears in Saint school names. Keys remain distinct, and
# read_rating_rows continues to reject conflicting duplicate daily ratings.
_TORVIK_STATE_PREFIXES = (
    "washington", "utah", "alabama", "easttennessee", "weber", "arkansas",
    "kansas", "northdakota", "georgia", "boise", "southdakota", "sandiego",
    "idaho", "morgan", "indiana", "murray", "coppin", "norfolk", "jacksonville",
    "alcorn", "delaware", "fresno", "missouri", "mississippivalley", "cleveland",
    "sacramento", "illinois", "penn", "northwestern", "oklahoma", "iowa",
    "jackson", "michigan", "wright", "morehead", "oregon", "ball",
    "southeastmissouri", "montana", "southcarolina", "florida", "ohio",
    "mississippi", "newmexico", "sanjose", "arizona", "wichita", "portland",
    "tarleton", "kennesaw", "colorado", "tennessee", "youngstown", "chicago",
)
T_RANK_ALIASES.update({prefix + "state": prefix + "st" for prefix in _TORVIK_STATE_PREFIXES})
# Other distinct names verified in the same ESPN and dated Torvik sources.
# Texas A&M Corpus Christi is truncated literally in the Torvik CSV.
T_RANK_ALIASES.update({
    "americanuniversity": "american", "appstate": "appalachianst",
    "calstatebakersfield": "calstbakersfield", "calstatefullerton": "calstfullerton",
    "calstatenorthridge": "calstnorthridge", "floridainternational": "fiu",
    "grambling": "gramblingst", "iuindianapolis": "iuindy", "kansascity": "umkc",
    "longislanduniversity": "liu", "loyolamaryland": "loyolamd",
    "nicholls": "nichollsst", "omaha": "nebraskaomaha", "queensuniversity": "queens",
    "selouisiana": "southeasternlouisiana", "samhouston": "samhoustonst",
    "seattleu": "seattle", "southcarolinaupstate": "uscupstate",
    "texasamcorpuschristi": "texasamcorpuschris", "ualbany": "albany",
    "uic": "illinoischicago", "ulmonroe": "louisianamonroe", "utmartin": "tennesseemartin",
    "lsuneworleans": "neworleans",
})
FIELDS = ("adjoe", "adjde", "adjt", "barthag")
START_SEASON = 2022
HOLDOUTS = (2025, 2026)
MAX_ARCHIVE_BYTES = 30_000_000


def name_key(name):
    key=mbb.canon(name)
    return T_RANK_ALIASES.get(key,key)


def read_rating_rows(rows, dates=None):
    """Read only dated, unambiguous identities and the four model inputs."""
    ratings, ambiguous = {}, set()
    for row in rows:
        date = row.get("date") or ""
        if dates is not None and date not in dates:
            continue
        team = name_key(row.get("team") or "")
        try:
            v = tuple(float(row[k]) for k in FIELDS)
        except (TypeError, ValueError, KeyError):
            continue
        off, defense, tempo, rating = v
        if (len(date) != 8 or not date.isdecimal() or not team or
            not (60 < off < 150 and 60 < defense < 150 and 45 < tempo < 105 and 0 <= rating <= 1)):
            continue
        key = (date, team)
        if key in ratings and ratings[key] != v:
            ambiguous.add(key)
        elif key not in ambiguous:
            ratings[key] = v
    for key in ambiguous:
        ratings.pop(key, None)
    return ratings


def read_bundle(raw, dates=None):
    """Only date, identity and four pregame fields; no ranks derived from finals."""
    with ZipFile(io.BytesIO(raw)) as z:
        files = [x for x in z.infolist() if x.filename.endswith("_team_results_daily.csv")]
        if len(files) != 1 or files[0].file_size > MAX_ARCHIVE_BYTES:
            raise ValueError("Unexpected T-Rank archive shape/size")
        with z.open(files[0]) as f:
            return read_rating_rows(csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")), dates)


def read_daily_mirror(raw, day):
    """Read the upstream CSV archived by Bill Mill, for exactly the requested date."""
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:
        decoded = f.read(MAX_DAILY_BYTES + 1)
    if len(decoded) > MAX_DAILY_BYTES:
        raise ValueError("T-Rank daily snapshot exceeds limit")
    return read_rating_rows(csv.DictReader(io.StringIO(decoded.decode("utf-8-sig"))), {day})


def snapshot_for(game, ratings):
    """Historical games often lack exact tipoff time: use the previous calendar day."""
    prior=(game_time(game).date()-timedelta(days=1)).strftime("%Y%m%d")
    h=ratings.get((prior,name_key(game.home)))
    a=ratings.get((prior,name_key(game.away)))
    return (h,a) if h and a and name_key(game.home)!=name_key(game.away) else None


def rating_projection(h,a,neutral):
    pace=(h[2]+a[2])/2
    hp=h[0]*a[1]/106 * pace/100
    ap=a[0]*h[1]/106 * pace/100
    return hp-ap+(0 if neutral else mbb.TRANK_HOME_EDGE),hp+ap


def evaluate(rows, values):
    results={}
    for name, predictions in values.items():
        decided=hit=0
        errors=[]
        for ((g,_,_),_,_),raw in zip(rows,predictions,strict=True):
            p=mbb.scores(raw)
            am=g.scores[0]-g.scores[1]
            at=sum(g.scores)
            pm=p["home_margin"]
            if pm!=0 and am!=0:
                decided+=1
                hit+=(pm>0)==(am>0)
            errors.append((abs(am-pm),abs(at-p["total"])))
        results[name]={"decided":decided,"winner_hits":hit,
                       "margin_mae":round(mean(x[0] for x in errors),3),
                       "total_mae":round(mean(x[1] for x in errors),3)}
    paired={}
    for base,candidate in (("adjusted_regular","adjusted_regular_with_trank"),
                           ("adjusted_ml","adjusted_ml_with_trank")):
        nv=nh=nc=0
        for ((g,_,_),_,_),a,b in zip(rows,values[base],values[candidate],strict=True):
            m=g.scores[0]-g.scores[1]
            a,b=(mbb.scores(p)["home_margin"] for p in (a,b))
            if m!=0 and a!=0 and b!=0:
                nv+=1
                nh+=(a>0)==(m>0)
                nc+=(b>0)==(m>0)
        paired[candidate]={"games":nv,"baseline_hits":nh,"challenger_hits":nc}
    return {"models":results,"paired_winner_picks":paired}


def run(games,metrics,archives,years,now):
    base=mbb.feature_rows(games,now,metrics)
    adjusted=opponent_rows(games,now,"basketball",metrics)
    info=[]
    for (g,x,regular),(g2,extra,estimate,weight) in zip(base,adjusted,strict=True):
        if g is not g2:raise ValueError("Unaligned inputs")
        if g.scores is None or g.date+mbb.GUARD>now:continue
        snapshot=snapshot_for(g,archives.get(g.season,{}))
        projection=rating_projection(*snapshot,g.neutral) if snapshot else None
        adj=combine(regular,estimate,weight)
        added=[*snapshot[0],*snapshot[1],*projection,1] if snapshot else [0.]*11
        info.append(((g,[*x,*extra],adj),(g,[*x,*extra,*added],adj),projection))
    report={}
    for y in years:
        training=[r for r in info if r[0][0].season<y]
        target=[r for r in info if r[0][0].season==y]
        testing=[r for r in target if r[2] is not None]
        if len(testing)<500:raise ValueError(f"Insufficient matched {y} games: {len(testing)}")
        train0,train1,_=map(list,zip(*training))
        test0,test1,tr=map(list,zip(*testing))
        reg=[r[2] for r in test0]
        v={"adjusted_regular":reg,"trank_standalone":tr,
           "adjusted_regular_with_trank":[combine(a,b,.35) for a,b in zip(reg,tr)],
           "adjusted_ml":mbb.predict(mbb.fit(train0),test0),
           "adjusted_ml_with_trank":mbb.predict(mbb.fit(train1),test1)}
        report[str(y)]={"matched":len(testing),"all_results":len(target),
                        "training_games":len(training),"training_games_with_trank":sum(r[2] is not None for r in training),
                        **evaluate(testing,v)}
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache",type=Path,default=Path("/tmp/trank-replay"))
    parser.add_argument("--offline",action="store_true")
    parser.add_argument("--output",type=Path,default=Path("/tmp/ncaam-trank-study.json"))
    args=parser.parse_args()
    args.cache.mkdir(parents=True,exist_ok=True)
    source=args.cache/"input";source.mkdir(exist_ok=True)
    inputs=Inputs(source,args.offline)
    games,metrics=load_mbb(inputs,max(HOLDOUTS))
    archives,hashes={},{}
    for year in range(START_SEASON,max(HOLDOUTS)+1):
        f=args.cache/f"{year}.zip"
        if not f.is_file() and not args.offline:
            with urlopen(ARCHIVE.format(year=year), timeout=30) as response:
                raw=response.read(MAX_ARCHIVE_BYTES+1)
            if len(raw)>MAX_ARCHIVE_BYTES:raise ValueError("Archive too large")
            # Validate before accepting the cached bytes.
            archives[year]=read_bundle(raw)
            f.write_bytes(raw)
        else:
            raw=f.read_bytes()
            archives[year]=read_bundle(raw)
        hashes[str(year)]=hashlib.sha256(raw).hexdigest()
    result={"schema_version":1,"source":"Bart Torvik historical T-Rank Time Machine",
            "cutoff":"previous calendar day","production_changes":False,
            "markets":"winner only; no qualified historical DraftKings lines",
            "basketball_archive_sha256":inputs.digests,"trank_archive_sha256":hashes,
            "holdouts":run(games,metrics,archives,HOLDOUTS,datetime.now(timezone.utc))}
    args.output.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print(json.dumps(result["holdouts"],indent=2))


if __name__=="__main__":main()
