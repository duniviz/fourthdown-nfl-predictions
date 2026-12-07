"""Build paired college forecast error pools; no changes to published score picks."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone,timedelta
from pathlib import Path
import argparse
import json
from random import Random
from statistics import mean
from bisect import bisect_right
from unittest.mock import patch

from college import project as f, pace, simulate as sim
from college_basketball import project as b
from tools.ncaa_opponent_study import Inputs, load_mbb

SPORTS={"FBS":f,"NCAAM":b}


def load_fbs(inputs,last):
    def schedules(year):
        return f.load_games(inputs.fetch(f"schedule-{year}",f.SCHEDULE.format(season=year)),year)
    with ThreadPoolExecutor(8) as pool:
        games=[g for block in pool.map(schedules,range(f.FIRST_SEASON,last+1)) for g in block]
    old_get=f.get
    def metric(url):
        key=inputs.cache/url.split("/")[-1]
        if not key.exists():key.write_text(old_get(url))
        return key.read_text()
    with patch.object(f,"get",metric):
        advanced=f.load_advanced(range(2014,last+1))
    return games,advanced


def build_rows(league,cache,last):
    app=SPORTS[league]
    path=cache/league
    path.mkdir(parents=True,exist_ok=True)
    inputs=Inputs(path)
    # A stable audit cutoff directly after the validation season (the current FBS
    # season is incomplete; no future final is read if captured before kickoff).
    now=min(datetime.now(timezone.utc),datetime(last+1,5,1,tzinfo=timezone.utc))
    if league=="FBS":
        games,metrics=load_fbs(inputs,last)
        rows=[r for r in f.features(games,now,metrics) if r[0].scores is not None and r[0].time+f.FINAL_GUARD<=now]
        drives,available=pace.load_drives(games,now,f.FINAL_GUARD,last)
        signals=pace.pace_by_game(games,drives,now,f.FINAL_GUARD)
        eligible={g.id for g,_,_ in rows if g.season>=last-1 and
                  set(range(pace.PACE_START,g.season+1))<=available and
                  not pace.ineligible_reason(g,games,drives,signals,now,f.FINAL_GUARD)}
        augment={g.id:r for r in pace.extend(rows,signals) for g in r[:1]}
    else:
        games,metrics=load_mbb(inputs,last)
        rows=[r for r in b.feature_rows(games,now,metrics) if r[0].scores and r[0].date+b.GUARD<=now]
        eligible=set()
        augment={}
    def forecast(year):
        train=[r for r in rows if r[0].season<year]
        test=[r for r in rows if r[0].season==year]
        fits=((train,[r for r in test if r[0].id not in eligible]),
              ([augment[r[0].id] for r in train] if eligible else [],
               [augment[r[0].id] for r in test if r[0].id in eligible]))
        convert=f.prediction if league=="FBS" else b.scores
        result=[]
        for before,after in fits:
            if not after:continue
            train_time=max(getattr(r[0],"time",None) or r[0].date for r in before)
            test_time=min(getattr(r[0],"time",None) or r[0].date for r in after)
            if train_time>=test_time:raise ValueError("non-chronological seasons")
            pred=app.predict((f.train if league=="FBS" else b.fit)(before),after)
            for (g,_,reg),ml in zip(after,pred,strict=True):
                result.append((g,{"regular":convert(reg),"ml":convert(ml)}))
        return result
    return forecast(last-1),forecast(last),len(eligible)


def pools(forecasts):
    result={}
    for model in sim.MODELS:
        samples=[[] for _ in range(len(sim.CUTS)+1)]
        for g,p in forecasts:
            m,t=p[model]["home_margin"],p[model]["total"]
            h,a=g.scores
            samples[bisect_right(sim.CUTS,abs(m))].append(
                [round((h-a-m)*(-1 if m<0 else 1),2),round(h+a-t,2)])
        pooled=[v for group in samples for v in group]
        rng=Random(26)
        sample=lambda p:rng.sample(p,min(len(p),384))
        result[model]={"pooled":sample(pooled),"groups":[sample(p) if len(p)>=80 else [] for p in samples],
                       "counts":[len(p) for p in samples]}
    return result


def validate(league,cal,games):
    result={}
    for model in sim.MODELS:
        brier=[]; interval=[]; margin_interval=[]; bins=[[0,0.,0] for _ in range(5)]
        for g,p in games:
            m,t=p[model]["home_margin"],p[model]["total"]
            rng=Random(g.id)
            errors=sim.select_pool(cal,model,m)
            example=[sim.draw_scores(m,t,errors,league,rng) for _ in range(500)]
            prob=sum(h>a for h,a in example)/len(example)
            outcome=int(g.scores[0]>g.scores[1])
            brier.append((prob-outcome)**2)
            ts=sorted(h+a for h,a in example)
            ms=sorted(h-a for h,a in example)
            interval.append(ts[49]<=sum(g.scores)<=ts[449])
            margin_interval.append(ms[49]<=g.scores[0]-g.scores[1]<=ms[449])
            cell=bins[min(4,int(prob*5))]
            cell[0]+=1;cell[1]+=prob;cell[2]+=outcome
        result[model]={"games":len(games),"win_brier":round(mean(brier),4),
                       "total_80_interval_coverage":round(mean(interval),4),
                       "margin_80_interval_coverage":round(mean(margin_interval),4),
                       "win_probability_bins":[[n,round(pred/n,4),round(win/n,4)] if n else [0,None,None] for n,pred,win in bins]}
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("sport",choices=SPORTS)
    p.add_argument("--validation-season",type=int,default=2026)
    p.add_argument("--cache",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    calibration,holdout,pace_count=build_rows(a.sport,a.cache,a.validation_season)
    data={"error_season":a.validation_season-1,"error_games":len(calibration),
          "pace_rows_both_seasons":pace_count,"models":pools(calibration)}
    data["validation_season"]=a.validation_season
    data["validation"]=validate(a.sport,data,holdout)
    a.out.write_text(json.dumps(data,separators=(",",":"))+"\n")
    print(a.sport,data["validation"],flush=True)


if __name__=="__main__":
    main()
