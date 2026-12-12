"""Replay the live FBS baseline and pace ML across available label histories."""
from datetime import datetime,timezone
from pathlib import Path
from collections import Counter
from unittest.mock import patch
import argparse
import gzip
import json
from college import project as f
from college import pace
NOW=datetime(2026,12,12,19,2,tzinfo=timezone.utc)
YEARS=range(2001,2027)
BLOCKS=range(2023,2027)

def load(cache):
    schedules={y:f.load_games((cache/f'sch{y}').read_text(),y) for y in YEARS}
    assert all(schedules.values())
    games=[g for gs in schedules.values() for g in gs]
    assert len(games)==len({g.id for g in games})
    with patch.object(f,'get',lambda url:(cache/f"adv{url.rsplit('_',1)[1][:-4]}").read_text()):
        advanced=f.load_advanced(range(2014,2027))
    assert len(advanced)>10000
    drives={}
    for y in range(2014,2027):
        gz=cache/f'drgz{y}'
        txt=gzip.decompress(gz.read_bytes()) if gz.exists() else (cache/f'dr{y}').read_bytes()
        verified=pace.parse_drives(txt.decode('utf-8-sig'),{g.id:{g.home_id,g.away_id} for g in schedules[y] if g.scores and g.time+f.FINAL_GUARD<=NOW})
        assert verified,y
        drives.update(verified)
    signals=pace.pace_by_game(games,drives,NOW,f.FINAL_GUARD)
    rows=[r for r in f.features(games,NOW,advanced) if r[0].scores and r[0].time+f.FINAL_GUARD<=NOW]
    p_rows={r[0].id:r for r in pace.extend(rows,signals)}
    return schedules,rows,p_rows,drives,signals

def past_rows(rows, cutoff, first=f.FIRST_SEASON, before_season=None):
    return [r for r in rows if r[0].scores is not None and r[0].time+f.FINAL_GUARD<=cutoff
            and first<=r[0].season and (before_season is None or r[0].season<before_season)]

def model_preds(train, tests, p_rows, pace_ok):
    nrows=[r for r in tests if r[0].id not in pace_ok]
    prows=[p_rows[r[0].id] for r in tests if r[0].id in pace_ok]
    pred={}
    for tran,te in [(train,nrows),([p_rows[r[0].id] for r in train],prows)]:
        pred.update((r[0].id,f.prediction(v)) for r,v in zip(te,f.predict(f.train(tran),te),strict=True))
    return pred

def assess(rows, candidate, base):
    c=Counter();m=[0.,0.];t=[0.,0.]
    for g,_,_ in rows:
        actual_m=g.scores[0]-g.scores[1]
        actual_t=sum(g.scores)
        ps=[p[g.id] for p in (base,candidate)]
        for i,p in enumerate(ps):
            m[i]+=abs(actual_m-p['home_margin'])
            t[i]+=abs(actual_t-p['total'])
        if not actual_m:
            c['tie_final']+=1;continue
        if not all(p['home_margin'] for p in ps):
            c['no_pick_base']+=not ps[0]['home_margin']
            c['no_pick_variant']+=not ps[1]['home_margin'];continue
        hits=[(p['home_margin']>0)==(actual_m>0) for p in ps]
        c['paired']+=1;c['base']+=hits[0];c['variant']+=hits[1]
        c['only_base']+=hits==[True,False];c['only_variant']+=hits==[False,True]
    return {'games':len(rows),'winner':dict(c),'mae_margin':[x/len(rows) for x in m],'mae_total':[x/len(rows) for x in t]}

def main(cache,output):
    schedules,rows,p_rows,drives,signals=load(cache)
    result={}
    for year in BLOCKS:
        tests=[r for r in rows if r[0].season==year]
        start=tests[0][0].time
        train=past_rows(rows,start,before_season=year)
        pace_ok={r[0].id for r in tests if pace.ineligible_reason(r[0],schedules[year],drives,signals,NOW,f.FINAL_GUARD) is None}
        baseline=model_preds(train,tests,p_rows,pace_ok)
        part={'all_history':{'training':len(train),**assess(tests,baseline,baseline)},'pace_count':len(pace_ok)}
        for label, first in [('2014_plus',2014),('last_10',year-10),('last_8',year-8),('last_5',year-5)]:
            pool=past_rows(rows,start,first=first,before_season=year)
            pred=model_preds(pool,tests,p_rows,pace_ok)
            part[label]={'training':len(pool),'first_season':first,**assess(tests,pred,baseline)}
        result[year]=part
        output.write_text(json.dumps(result,indent=2)+'\n')
        print(year,part,flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cache',type=Path,default=Path('cache'))
    p.add_argument('--output',type=Path,default=Path('fbs_history_results.json'))
    a=p.parse_args()
    main(a.cache,a.output)
