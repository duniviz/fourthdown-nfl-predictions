#!/usr/bin/env python3
"""Walk-forward NFL game Ridge training-horizon test, no production changes."""
from pathlib import Path
import argparse,csv,json,sys,math
from datetime import datetime
from zoneinfo import ZoneInfo
import hashlib
from collections import defaultdict
import numpy as np
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument('--repo',type=Path,required=True)
ap.add_argument('--games',type=Path,required=True)
ap.add_argument('--output',type=Path,required=True)
ap.add_argument('--as-of',default='2026-12-12')
args=ap.parse_args()
sys.path.insert(0,str(args.repo))
from scripts.freeze_game_ml_predictions import features, train
records=[]
with args.games.open() as f:
    for g in csv.DictReader(f):
        if g['game_type']!='REG' or g['gameday']>args.as_of or not g['home_score'] or not g['away_score']:continue
        g['season'],g['week']=int(g['season']),int(g['week'])
        g['home_score'],g['away_score']=float(g['home_score']),float(g['away_score'])
        if 1999<=g['season']<=2026: records.append(g)
assert len(records)==len(set(g['game_id'] for g in records))
records.sort(key=lambda r:(r['season'],r['week']))
assert set(r['season'] for r in records)==set(range(1999,2027))
H=defaultdict(list); rows=[]
for g in records:
    s,w,h,a,hs,aws=[g[k] for k in ('season','week','home_team','away_team','home_score','away_score')]
    x=features(H,s,w,h,a) # production prior-week feature builder filters current week itself
    if x is not None:
        rows.append(dict(g,features=x,margin=hs-aws,total=hs+aws))
    H[(s,h)].append((w,hs,aws)); H[(s,a)].append((w,aws,hs))
assert all(r['features'][-1]==r['week'] for r in rows)

def dt(s):
    return datetime.fromisoformat(s.replace('Z','+00:00'))
locks={}
for g in json.loads((args.repo/'data/game-official-pregame-locks.json').read_text())['records']:
    if g.get('source')!='DraftKings' or g.get('lock_status')!='official':continue
    try:
        q,f,c,tip=map(dt,(g['dk_at_utc'],g['forecast_at_utc'],g['captured_at_utc'],g['kickoff_utc']))
        if not max(q,f)<=c<tip:continue
    except (ValueError,KeyError,TypeError):continue
    if g['game_id'] in locks: raise ValueError('duplicate official game lock')
    lock={'teams':(g['home'],g['away']),'kickoff':tip}
    for m,k in [('margin','dk_home_spread'),('total','dk_total')]:
        try:
            quote,obs=map(dt,(g[k+'_updated_at_utc'],g[k+'_observed_at_utc']))
            line=float(g[k])
            if math.isfinite(line) and quote<=obs<=c<tip:lock[m]=line
        except (ValueError,KeyError,TypeError):continue
    locks[g['game_id']]=lock

def matching_lock(r,market):
    lock=locks.get(r['game_id'],{})
    if market not in lock or (r['home_team'],r['away_team'])!=lock['teams']:return False
    try:
        schedule_tip=datetime.strptime(f"{r['gameday']} {r['gametime']}",'%Y-%m-%d %H:%M').replace(tzinfo=ZoneInfo('America/New_York'))
    except (ValueError,KeyError,TypeError):
        return False
    return schedule_tip==lock['kickoff']

def metric(rs,p,market):
    p=np.array(p); actual=np.array([r[market] for r in rs])
    e=p-actual
    metrics={'n':len(rs),'mae':float(np.mean(abs(e))),'rmse':float(np.sqrt(np.mean(e*e))),'bias':float(e.mean())}
    def hits(f,a):
        return {'n':len(a),'hits':int((f*a>0).sum()),'misses':int(((a!=0)&(f*a<=0)).sum()),'pushes':int((a==0).sum())}
    if market=='margin':metrics['winner']=hits(p,actual)
    indices=[i for i,r in enumerate(rs) if matching_lock(r,market)]
    if indices:
        lines=np.array([locks[rs[i]['game_id']][market] for i in indices])*(1 if market=='margin' else -1)
        metrics['dk']=hits(p[indices]+lines,actual[indices]+lines)
    return metrics

windows=('5_prior','10_prior','2016+','2009+','1999+','1999+_halflife8')
pred=defaultdict(dict); training=defaultdict(list)
sample_usage=defaultdict(int); tested_seasons=range(2022,2027)
alignment=[]
for season in tested_seasons:
    for w in sorted({r['week'] for r in rows if r['season']==season}):
        test=[r for r in rows if (r['season'],r['week'])==(season,w)]
        if not test:continue
        target_day=min(r['gameday'] for r in test)
        # Don't treat a prior numbered week as known if an unusual reschedule
        # placed its games on or after the first target-day kickoff.
        suspicious=[r for r in records if r['season']==season and r['week']<w and r['gameday']>=target_day]
        if suspicious:
            alignment.append({'season':season,'week':w,'excluded_due_to_overlap':len(test)})
            continue
        assert all(r['gameday']>=target_day for r in test)
        for name,minyear in zip(windows,(season-5,season-10,2016,2009,1999,1999)):
            eligible=[r for r in rows if minyear<=r['season'] and (r['season'],r['week'])<(season,w)]
            training[(season,name)].append(len(eligible))
            sample_usage[(season,name)]+=len(test)
            x=np.array([r['features'] for r in eligible]);xt=np.array([r['features'] for r in test])
            sw=None
            if name=='1999+_halflife8':
                sw=np.array([2.**(-(season-1-r['season'])/8) for r in eligible]); sw/=sw.mean()
            for market in ('margin','total'):
                model=make_pipeline(StandardScaler(),Ridge(alpha=100))
                p=model.fit(x,[r[market] for r in eligible],standardscaler__sample_weight=sw,ridge__sample_weight=sw).predict(xt)
                if season==2026 and w==14 and name=='2016+':
                    # Independently exercise unmodified production training and
                    # verify every latest holdout prediction uses its exact model.
                    if market=='margin':
                        _,reference=train([r for r in records if r['season']>=2016],season,w)
                    k='game_margin_home' if market=='margin' else 'game_total'
                    np.testing.assert_allclose(p,reference[k]['ml_ridge'].predict(xt),atol=1.e-9,rtol=0)
                    alignment.append(dict(season=season,week=w,market=market,production_prediction_identical=True))
                for r,f in zip(test,p):pred[(name,market)][r['game_id']]=float(f)
    print('fit',season,flush=True)
allresults={}
for name in windows:
    allresults[name]={}
    for market in ('margin','total'):
        selected=[r for r in rows if r['game_id'] in pred[(name,market)]]
        p=[pred[(name,market)][r['game_id']] for r in selected]
        def subdivide(groups):
            out={}
            for k, rr in groups:
                if len(rr)<12: continue
                pp=[pred[(name,market)][r['game_id']] for r in rr]
                mm=metric(rr,pp,market)
                base=metric(rr,[pred[('2016+',market)][r['game_id']] for r in rr],market)
                mm['mae_delta_vs_2016']=mm['mae']-base['mae']; out[k]=mm
            return out
        mm=metric(selected,p,market)
        mm['mae_delta_vs_2016']=mm['mae']-metric(selected,[pred[('2016+',market)][r['game_id']] for r in selected],market)['mae']
        mm['by_season']=subdivide((str(y),[r for r in selected if r['season']==y]) for y in tested_seasons)
        mm['target_months_2026']=subdivide((k,[r for r in selected if r['gameday'].startswith(k)]) for k in ('2026-09','2026-10','2026-11','2026-12'))
        mm['training_counts_at_latest_holdout']={str(y):training[(y,name)][-1] for y in tested_seasons}
        allresults[name][market]=mm
assert all(r['margin']['n']==allresults['2016+']['margin']['n'] for r in allresults.values())
summary=dict(status='research_only',source=str(args.games.name),source_sha256=hashlib.sha256(args.games.read_bytes()).hexdigest(),lock_source_sha256=hashlib.sha256((args.repo/'data/game-official-pregame-locks.json').read_bytes()).hexdigest(),cutoff=args.as_of,finals_by_season={y:sum(r['season']==y for r in records) for y in range(1999,2027)},feature_games_by_season={y:sum(r['season']==y for r in rows) for y in range(1999,2027)},alignment=alignment,results=allresults,limitations=['Actual current game Ridge fit and features are tested, not the published Regular projection, selected ensemble or player props.','This is a replay, not a frozen live forecast. DraftKings values are only from matched strict archived lines.','2026 is partial as of Dec. 12.'])
args.output.write_text(json.dumps(summary,indent=2)+'\n')
for k,x in allresults.items():
 print(k,{m:(round(t['mae'],4),t.get('winner'),t.get('dk'),{y:round(v['mae_delta_vs_2016'],4) for y,v in t['by_season'].items()}) for m,t in x.items()},flush=True)
print('alignment',alignment)
