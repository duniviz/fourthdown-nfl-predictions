"""Research-only rolling-season challenger evaluation (no production changes)."""
import argparse
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean

import numpy as np
from catboost import CatBoostRegressor
from threadpoolctl import threadpool_limits
from xgboost import XGBRegressor
from college import project as f, pace
from tools.ncaa_opponent_study import Inputs, load_mbb
from college_basketball import project as b

MODELS=('Live ML','CatBoost','XGBoost')
FOLDS={'football':(2023,2024,2025,2026),'basketball':(2023,2024,2025,2026,2027)}

def new_model(name):
    if name=='CatBoost':
        return CatBoostRegressor(iterations=300, depth=5, learning_rate=.035,l2_leaf_reg=8,
                                 random_seed=26,thread_count=2,verbose=False,allow_writing_files=False)
    return XGBRegressor(n_estimators=300,max_depth=4,learning_rate=.035,min_child_weight=20,
                        reg_lambda=8,subsample=.9,colsample_bytree=.9,tree_method='hist',
                        objective='reg:squarederror',random_state=26,n_jobs=2,verbosity=0)

def blend_fit(name,train,test,half_life):
    x=np.asarray([r[1] for r in train])
    s=np.asarray([r[0].season for r in train])
    actual=np.asarray([r[0].scores for r in train])
    targets=(actual[:,0]-actual[:,1],actual.sum(axis=1))
    weights=2.**((s-s.max())/half_life)
    xt=np.asarray([r[1] for r in test])
    return np.asarray([new_model(name).fit(x,y,sample_weight=weights).predict(xt) for y in targets]).T

def grade(rows):
    result={}
    for model in MODELS:
        dif=[(r['models'][model][0]-r['actual'][0],r['models'][model][1]-r['actual'][1]) for r in rows]
        grades=[(np.sign(r['models'][model][0]),np.sign(r['actual'][0])) for r in rows]
        result[model]={
            'games':len(rows),'winner_hits':int(sum(x==y for x,y in grades if y)),
            'winner_no_picks':int(sum(not x for x,y in grades if y)),
            'winner_ties':int(sum(not y for x,y in grades)),
            'margin_mae':round(mean(abs(x) for x,y in dif),4),
            'total_mae':round(mean(abs(y) for x,y in dif),4),
        }
    return result


def paired_winners(rows):
    """Use the same non-tied, non-abstained games for all three candidates."""
    counts=Counter({model:0 for model in MODELS})
    for r in rows:
        actual=r['actual'][0]
        if not actual or any(not v[0] for v in r['models'].values()):
            continue
        counts['paired_games']+=1
        hits={name:(value[0]>0)==(actual>0) for name,value in r['models'].items()}
        for name,hit in hits.items():
            counts[name]+=hit
        for name in MODELS[1:]:
            counts[f'{name} only']+=hits[name] and not hits[MODELS[0]]
            counts[f'Live only vs {name}']+=hits[MODELS[0]] and not hits[name]
    return dict(counts)

def evaluate(sport,data):
    primary,pace_rows,eligible,meta=data
    by_id={} if pace_rows is None else {g.id:r for r in pace_rows for g in r[:1]}
    home=f if sport=='football' else b
    output={}
    all_games=[]
    for year in FOLDS[sport]:
        test=[r for r in primary if r[0].season==year]
        if not test: continue
        train=[r for r in primary if r[0].season<year]
        assert len(train)>200 and len(test)>0
        assert max((getattr(g,'time',None) or g.date) for g,_,_ in train) < min((getattr(g,'time',None) or g.date) for g,_,_ in test)
        groups=[(test,train)]
        if by_id:
            augmented=[by_id[r[0].id] for r in test if r[0].id in eligible]
            groups=[([r for r in test if r[0].id not in eligible],train)]
            if augmented:groups.append((augmented,[by_id[r[0].id] for r in train]))
        predictions=[]
        for test_rows,train_rows in groups:
            if not test_rows: continue
            with threadpool_limits(limits=2):
                live=home.predict((f.train if sport=='football' else b.fit)(train_rows),test_rows)
                challengers=[blend_fit(name,train_rows,test_rows,7) for name in MODELS[1:]]
            for row,baseline,cat,xgb in zip(test_rows,live,*challengers,strict=True):
                g=row[0]; h,a=g.scores; forecasts={}
                for name,raw in zip(MODELS,[baseline,cat,xgb],strict=True):
                    p=(f.prediction if sport=='football' else b.scores)(raw)
                    forecasts[name]=[float(p['home_margin']),float(p['total'])]
                dt=(getattr(g,'time',None) or g.date)
                predictions.append(dict(id=g.id,season=year,time=dt.isoformat(),home=g.home,away=g.away,
                                        neutral=g.neutral,final=[h,a],actual=[h-a,h+a],models=forecasts,
                                        pace=g.id in eligible))
        assert len(predictions)==len(test)==len({r['id'] for r in predictions})
        output[year]={'train_games':len(train),'pace_games':sum(r['pace'] for r in predictions),'metrics':grade(predictions),'paired_winners':paired_winners(predictions)}
        print(sport,year,json.dumps(output[year]),flush=True)
        all_games.extend(predictions)
    return {'metadata':meta,'folds':output,'aggregate':grade(all_games),'paired_winners':paired_winners(all_games),'games':all_games}


def feature_inputs(sport, cache, as_of):
    """Use published feature builders, never include a matchup's own final in its inputs."""
    cache.mkdir(parents=True, exist_ok=True)
    inputs=Inputs(cache, False)
    if sport=='football':
        last=max(FOLDS[sport])
        games,advanced=load_fbs_inputs(inputs,last)
        rows=[r for r in f.features(games,as_of,advanced) if r[0].scores is not None and r[0].time+f.FINAL_GUARD<=as_of]
        drives,seasons=pace.load_drives(games,as_of,f.FINAL_GUARD,last)
        signals=pace.pace_by_game(games,drives,as_of,f.FINAL_GUARD)
        special={g.id for g,_,_ in rows if g.season in FOLDS[sport] and
                 set(range(pace.PACE_START,g.season+1))<=seasons and
                 not pace.ineligible_reason(g,games,drives,signals,as_of,f.FINAL_GUARD)}
        data=(rows,pace.extend(rows,signals),special,{'drive_seasons':sorted(seasons),'advanced_rows':len(advanced)})
    else:
        games,advanced=load_mbb(inputs,2026)
        try:
            schedule=inputs.fetch('mbb-schedule-2027',b.SCHEDULE_URL.format(season=2027))
            box=inputs.fetch('mbb-box-2027',b.TEAM_BOX_URL.format(season=2027))
            games.extend(b.current_schedule(schedule,2027))
            advanced.update(b.current_box_advanced(box))
        except (OSError,ValueError) as exc:
            print(f'Current basketball source unavailable: {exc}')
        rows=[r for r in b.feature_rows(games,as_of,advanced) if r[0].scores and r[0].date+b.GUARD<=as_of]
        data=(rows,None,set(),{'advanced_rows':len(advanced)})
    data[-1]['archive_sha256']=inputs.digests
    return data


def load_fbs_inputs(inputs,last):
    # The shared loader replaces f.get during assembly. Pin the uncached
    # downloader to its original function so cache misses cannot call it recursively.
    with ThreadPoolExecutor(8) as pool:
        def schedule(year):
            return f.load_games(inputs.fetch(f'fbs-schedule-{year}',f.SCHEDULE.format(season=year)),year)
        games=[g for season in pool.map(schedule,range(f.FIRST_SEASON,last+1)) for g in season]
    from unittest.mock import patch
    raw_get=f.get
    class MetricInputs(Inputs):
        def read(self,key,url):
            path=self.cache/key
            if not path.exists():
                path.write_text(raw_get(url))
            return self.fetch(key,url)
    metrics=MetricInputs(inputs.cache)
    def read_metric(url):
        year=int(url.rsplit("_",1)[-1].split(".")[0])
        return metrics.read(f'fbs-metrics-{year}',url)
    with patch.object(f,"get",read_metric):
        advanced=f.load_advanced(range(2014,last+1))
    inputs.digests.update(metrics.digests)
    return games,advanced


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('sport',choices=FOLDS)
    p.add_argument('--cache',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--as-of',default='2026-12-07T04:20:00+00:00')
    a=p.parse_args()
    cutoff=datetime.fromisoformat(a.as_of).astimezone(timezone.utc)
    result=evaluate(a.sport,feature_inputs(a.sport,a.cache,cutoff))
    a.output.write_text(json.dumps(result,separators=(',',':'))+'\n')
    print(a.sport,'aggregate',json.dumps(result['aggregate']),flush=True)
