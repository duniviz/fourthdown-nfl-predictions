
"""Read-only chronological FBS feature-family replay. No odds are used.

Run from repo root: python -m tools.fbs_rich_replay --input-dir PATH --holdout 2025 --holdout 2026.
Files: schYEAR.csv, advYEAR.csv, drYEAR.csv, optional fpiYEAR.csv (also accepted without .csv).
Or use --fetch for the documented public SportsDataverse feeds; nothing is cached or published.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from unittest.mock import patch
from college import project as f, pace
from tools.fbs_rich_features import FPI_URL, RICH, FPI_KEYS, parse_rich, parse_fpi, append_features, fpi_game

def sources(years, directory=None):
    urls={"sch":f.SCHEDULE,"adv":f.ADVANCED_URL,"dr":pace.URL,"fpi":FPI_URL}
    jobs=[(k,y) for y in years for k in urls if k!="fpi" or y>=2023]
    def one(job):
        k,y=job
        if directory is not None:
            for path in (directory/f"{k}{y}.csv",directory/f"{k}{y}"):
                if path.is_file():
                    return job,path.read_text(encoding="utf-8-sig")
            if k=="fpi":
                return job,""
            raise ValueError(f"Missing required input: {k}{y}")
        for attempt in range(2):
            try:
                return job,f.get(urls[k].format(season=y))
            except (OSError,ValueError):
                if attempt==1:
                    if k=="fpi":
                        return job,""
                    raise
    with ThreadPoolExecutor(max_workers=6) as ex:
        inputs=dict(ex.map(one,jobs))
    if any(not raw for (k,y),raw in inputs.items() if k!="fpi"):
        raise ValueError("Required source missing")
    return inputs

def score(test,values,common=None):
    predicted=list(map(f.prediction,values))
    if len(predicted)!=len(test) or not test:
        raise ValueError("No predictions or unmatched rows")
    paired=[(p,g.scores[0]-g.scores[1],sum(g.scores)) for p,(g,_,_) in zip(predicted,test,strict=True)]
    result={"games":len(paired),"winner_hits":0,"winner_decisions":0,
            "margin_mae":0.,"total_mae":0.,"margin_within7":0,"total_within10":0,
            "winner_no_picks":0,"winner_ties":0}
    if common is None:
        common=[True]*len(paired)
    for idx,(p,m,t) in enumerate(paired):
        mm,tt=p["home_margin"],p["total"]
        result["winner_hits"]+=bool(common[idx] and m and mm and (m>0)==(mm>0))
        result["winner_decisions"]+=bool(common[idx] and m and mm)
        result["winner_no_picks"]+=bool(m and not mm)
        result["winner_ties"]+=not bool(m)
        result["margin_mae"]+=abs(mm-m)
        result["total_mae"]+=abs(tt-t)
        result["margin_within7"]+=abs(mm-m)<=7
        result["total_within10"]+=abs(tt-t)<=10
    for k in ("margin_mae","total_mae"):
        result[k]=round(result[k]/len(paired),3)
    return result

def run(inputs,first,holdouts,now):
    years=range(first,max(holdouts)+1)
    byyear={y:f.load_games(inputs["sch",y],y) for y in years}
    if not all(byyear.values()):
        raise ValueError("Empty season schedule")
    games=sum(byyear.values(),[])
    if len(set(g.id for g in games))!=len(games):
        raise ValueError("Duplicate game IDs")
    # Keep the incumbent feature construction identical to project.load_advanced.
    # This monkeypatch is scoped to this process only; no external writes.
    with patch.object(f,"get",lambda url:inputs["adv",int(url.rsplit("_",1)[1][:-4])]):
        adv=f.load_advanced(years)
    rich={};drives={};editions={}
    for y in years:
        rich.update(parse_rich(inputs["adv",y],byyear[y]))
        verified={g.id:{g.home_id,g.away_id} for g in byyear[y] if g.scores and g.time+f.FINAL_GUARD<=now}
        dr=pace.parse_drives(inputs["dr",y],verified)
        if not dr:
            raise ValueError(f"No valid drive data: {y}")
        drives.update(dr)
        editions[y]=parse_fpi(inputs.get(("fpi",y),""),y)
    pg=pace.pace_by_game(games,drives,now,f.FINAL_GUARD)
    rows=pace.extend([r for r in f.features(games,now,adv) if r[0].scores and r[0].time+f.FINAL_GUARD<=now],pg)
    def has_rich(g):
        return all(any(x is not None for x in rich.get((g.id,t),())) for t in (g.home_id,g.away_id))
    result={"study":"fbs-rich-shadow-replay-v1","generated_at":now.isoformat(),
            "markets":"winner and score error only; no historical lines used",
            "sources":{f"{k}{y}":hashlib.sha256(v.encode()).hexdigest() for (k,y),v in inputs.items() if v},
            "rich_columns_per_team":len(RICH),"fpi_columns_per_team":len(FPI_KEYS),
            "fpi_editions":{y:len(e) for y,e in editions.items()},"holdouts":{}}
    for y in holdouts:
        train=[r for r in rows if r[0].season<y]
        test=[r for r in rows if r[0].season==y and has_rich(r[0]) and
              pace.ineligible_reason(r[0],byyear[y],drives,pg,now,f.FINAL_GUARD) is None]
        if not test or len(train)<200:
            raise ValueError(f"Insufficient matched training/test data for {y}")
        preds={"baseline":f.predict(f.train(train),test)}
        fpi_train=sum(bool(fpi_game(g,editions[g.season],now)) for g,_,_ in train)
        subset=[i for i,(g,_,_) in enumerate(test) if fpi_game(g,editions[g.season],now)]
        candidates=[("rich",False)]
        if fpi_train>=200 and subset:
            candidates.append(("rich_fpi",True))
        for label,use_fpi in candidates:
            aug_train=list(append_features(train,rich,editions,now,use_fpi))
            aug_test=list(append_features(test,rich,editions,now,use_fpi))
            preds[label]=f.predict(f.train(aug_train),aug_test)
        common=[all(f.prediction(ps[i])["home_margin"]!=0 for ps in preds.values()) for i in range(len(test))]
        result["holdouts"][y]={"training_games":len(train),"matched":len(test),
             "fpi_training_games":fpi_train,
             "fpi_status":"tested" if "rich_fpi" in preds else "unavailable: insufficient dated training or test coverage",
             "all":{k:score(test,ps,common) for k,ps in preds.items()},
             "fpi_matched":len(subset),
             "fpi_subset":{k:score([test[i] for i in subset],[ps[i] for i in subset],[common[i] for i in subset]) for k,ps in preds.items()} if subset else {}}
    return result

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    modes=p.add_mutually_exclusive_group(required=True)
    modes.add_argument("--input-dir",type=Path)
    modes.add_argument("--fetch",action="store_true")
    p.add_argument("--first",type=int,default=2014)
    p.add_argument("--holdout",type=int,action="append",required=True)
    args=p.parse_args(argv)
    if not 2014<=args.first<min(args.holdout)<=max(args.holdout)<=datetime.now(timezone.utc).year:
        p.error("invalid chronological seasons")
    print(json.dumps(run(sources(range(args.first,max(args.holdout)+1),args.input_dir),
                    args.first,args.holdout,datetime.now(timezone.utc)),indent=2))

if __name__=="__main__":
    main()
