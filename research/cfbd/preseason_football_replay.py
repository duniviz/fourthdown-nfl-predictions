"""Paired research-only CFBD roster priors. Run with repository on PYTHONPATH."""
import argparse,csv,json,hashlib,re
from collections import defaultdict,Counter
from datetime import datetime
from pathlib import Path
from college import project as p
from college.pace import parse_drives, pace_by_game, extend
import gzip
KEYS=("percentPPA","percentPassingPPA","percentRushingPPA")
def norm(x):
    return re.sub(r"[^a-z0-9]","",x.lower()) if isinstance(x,str) else ""
def identity(games):
    out=defaultdict(set)
    for g in games:
        for name,tid in ((g.home,g.home_id),(g.away,g.away_id)):
            out[g.season,norm(name)].add(tid.lstrip("0") or "0")
    return {k:next(iter(v)) for k,v in out.items() if k[1] and len(v)==1}
def index(rows,season,ids,fields):
    out={}; conflicts=set()
    for r in rows:
        if r.get("season",r.get("year")) not in (None,season,str(season)):continue
        tid=ids.get((season,norm(r.get("team"))))
        metric=tuple(p.number(r.get(k)) for k in fields)
        if not tid or any(x is None for x in metric) or (fields==("talent",) and metric[0]<=0):continue
        if tid in out and out[tid]!=metric:conflicts.add(tid)
        out[tid]=metric
    return {k:v for k,v in out.items() if k not in conflicts}
def stats(rows,ref,variant):
    c=Counter(); e=[0.]*4
    for (g,_,_),a,b in zip(rows,ref,variant,strict=True):
        m,t=g.scores[0]-g.scores[1],sum(g.scores)
        c["games"]+=1
        if m and a[0] and b[0]:
            c["paired"]+=1;c["base_hits"]+=(m>0)==(a[0]>0);c["candidate_hits"]+=(m>0)==(b[0]>0)
        e=[i+j for i,j in zip(e,(abs(a[0]-m),abs(b[0]-m),abs(a[1]-t),abs(b[1]-t)),strict=True)]
    return dict(c,margin_mae=[round(x/len(rows),4) for x in e[:2]],total_mae=[round(x/len(rows),4) for x in e[2:]])
def run(d,now):
    digest={}
    def read(name,optional=False):
        path=d/name
        if optional and not path.exists():return ""
        b=path.read_bytes();digest[name]=hashlib.sha256(b).hexdigest()
        return b.decode("utf-8-sig")
    games=[g for y in range(2019,2027) for g in p.load_games(read(f"{y}.csv"),y)]
    assert len(games)==len({g.id for g in games})
    ids=identity(games); ret={}; talent={}; advanced={}
    for y in range(2020,2027):
        ret[y]=index(json.loads(read(f"returning{y}.json")),y,ids,KEYS)
        talent[y]=index(json.loads(read(f"talent{y}.json")),y,ids,("talent",))
        assert min(len(ret[y]),len(talent[y]))>75,(y,len(ret[y]),len(talent[y]))
        for r in csv.DictReader(read(f"adv{y}.csv").splitlines()):
            advanced[(r["game_id"],r["team_id"])]={
                k:p.number(r.get(c)) for k,c in (("off_epa","off_epa"),("def_epa","def_epa"),
                ("off_success","off_success_rate"),("def_success","def_success_rate"),
                ("pass_epa","off_pass_epa"),("rush_epa","off_rush_epa"))}
    by_season={y:{g.id:{g.home_id,g.away_id} for g in games if g.season==y} for y in range(2020,2027)}
    observed={}
    for y, games_map in by_season.items():
        path=d/f"dr{y}"
        blob=path.read_bytes()
        digest[path.name]=hashlib.sha256(blob).hexdigest()
        if blob.startswith(b"\x1f\x8b"): blob=gzip.decompress(blob)
        rows=parse_drives(blob.decode("utf-8-sig"),games_map)
        if len(rows)<100: raise RuntimeError(f"Insufficient drive history for {y}: {len(rows)}")
        observed.update(rows)
    pace=pace_by_game(games,observed,now,p.FINAL_GUARD)
    candidates=[]
    for g,x,r in extend(list(p.features(games,now,advanced)),pace):
        if not g.scores or g.time+p.FINAL_GUARD>now or g.season<2020:continue
        home=(g.home_id.lstrip("0") or "0"); away=(g.away_id.lstrip("0") or "0")
        if any(k not in ret[g.season] or k not in talent[g.season] for k in (home,away)):continue
        retx=ret[g.season][home]+ret[g.season][away]
        talx=talent[g.season][home]+talent[g.season][away]
        candidates.append(((g,x,r),retx,talx))
    results={}
    for y in (2023,2024,2025,2026):
        test=[v for v in candidates if v[0][0].season==y]
        if not test:continue
        cutoff=min(v[0][0].time for v in test)
        train=[v for v in candidates if v[0][0].season<y and v[0][0].time+p.FINAL_GUARD<=cutoff]
        def vector(block,family):
            return [(g,[*x,*(r if "returning" in family else ()),*(t if "talent" in family else ())],z) for (g,x,z),r,t in block]
        rows=vector(test,"")
        forecasts={family:p.predict(p.train(vector(train,family)),vector(test,family))
              for family in ("","returning","talent","returning+talent")}
        def early(g):return g.stage=="regular" and str(g.week).strip().isdigit() and 0<=int(g.week)<=4
        results[y]={"training":len(train),"eligible":len(rows),"all_complete":sum(g.season==y and g.scores is not None and g.time+p.FINAL_GUARD<=now for g in games)}
        for name,subset in (("weeks_0_to_4",lambda g:early(g)),("later",lambda g:not early(g))):
            which=[i for i,row in enumerate(rows) if subset(row[0])]
            results[y][name]={family:stats([rows[i] for i in which],[forecasts[""][i] for i in which],
                     [fc[i] for i in which]) for family,fc in forecasts.items() if family and which}
        print(y,results[y],flush=True)
    return {"cutoff":now.isoformat(),"inputs_sha256":digest,"using":"production-style EPA, efficiency, drive pace and 55/45 blend; offline replay, no DK or original forecast claims","results":results}
if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--inputs",type=Path,required=True)
    a.add_argument("--output",type=Path,required=True)
    a.add_argument("--as-of",default="2026-12-14T21:00:00+00:00")
    args=a.parse_args()
    args.output.write_text(json.dumps(run(args.inputs,datetime.fromisoformat(args.as_of)),indent=2)+"\n")
