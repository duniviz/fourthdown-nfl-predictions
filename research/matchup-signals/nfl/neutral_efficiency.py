#!/usr/bin/env python3
"""FourthDown paired prior-week neutral-efficiency ablation (research only)."""
import argparse,collections,csv,hashlib,json,math
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--games',type=Path,required=True)
p.add_argument('--pbp',type=Path,required=True)
p.add_argument('--baseline-features',type=Path,required=True)
p.add_argument('--locks',type=Path,required=True)
p.add_argument('--output',type=Path,required=True)
p.add_argument('--as-of',default='2026-12-12')
args=p.parse_args()

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def ts(x):
    return datetime.fromisoformat(x.replace('Z','+00:00'))

games=[]
with args.games.open() as f:
    for g in csv.DictReader(f):
        yr=int(g['season'])
        if not (2016<=yr<=2026 and g['game_type']=='REG' and g['gameday']<=args.as_of and g['away_score'] and g['home_score']):continue
        games.append(dict(g,season=yr,week=int(g['week']),margin=float(g['home_score'])-float(g['away_score']),total=float(g['home_score'])+float(g['away_score'])))
games.sort(key=lambda g:(g['season'],g['week'],g['game_id']))
assert len(games)==len({g['game_id'] for g in games})
base={x['game_id']:x for x in json.loads(args.baseline_features.read_text())['data']}
lock_by_id={}
for g in json.loads(args.locks.read_text())['records']:
    if g.get('source')!='DraftKings' or g.get('lock_status')!='official':continue
    try:
        tip=ts(g['kickoff_utc']); capture=ts(g['captured_at_utc'])
        if not max(ts(g['forecast_at_utc']),ts(g['dk_at_utc'])) <= capture < tip:continue
    except (ValueError,KeyError,TypeError):continue
    if g['game_id'] in lock_by_id:raise ValueError('duplicate qualified lock')
    r={'kickoff':tip,'teams':(g['home'],g['away'])}
    for market,k in [('margin','dk_home_spread'),('total','dk_total')]:
        try:
            line=float(g[k]); q,obs=ts(g[k+'_updated_at_utc']),ts(g[k+'_observed_at_utc'])
            if math.isfinite(line) and q<=obs<=capture:r[market]=line
        except (ValueError,KeyError,TypeError):continue
    lock_by_id[g['game_id']]=r

def locked(row,market):
    x=lock_by_id.get(row['game_id'],{})
    if market not in x or x['teams']!=(row['home_team'],row['away_team']):return
    try:
        kickoff=datetime.strptime(f"{row['gameday']} {row['gametime']}",'%Y-%m-%d %H:%M').replace(tzinfo=ZoneInfo('America/New_York'))
    except ValueError:
        return
    if x['kickoff']==kickoff:return x[market]

def neutral_metrics(season,matchups):
    """Only early-down, first-three-quarter plays with score within seven at the snap."""
    source=args.pbp/f'{season}.parquet'
    frame=(pl.scan_parquet(source)
        .filter(pl.col('season_type').eq('REG')
            & pl.col('play_type').is_in(['run','pass'])
            & pl.col('down').is_between(1,2)
            & pl.col('qtr').is_between(1,3)
            & pl.col('score_differential').abs().le(7)
            & pl.col('epa').is_finite())
        .select('game_id','play_id','posteam','defteam','play_type','epa').collect())
    if season<2020:
        aliases={'LV':'OAK',**({'LAC':'SD'} if season==2016 else {})}
        frame=frame.with_columns(pl.col(c).replace(aliases).alias(c) for c in ('posteam','defteam'))
    frame=frame.join(pl.DataFrame(matchups).select('game_id','home_team','away_team'),on='game_id',how='inner').filter(
        ((pl.col('posteam')==pl.col('home_team'))&(pl.col('defteam')==pl.col('away_team')))
        | ((pl.col('posteam')==pl.col('away_team'))&(pl.col('defteam')==pl.col('home_team'))))
    # Duplicate or ambiguous play receipts are removed, rather than counted twice.
    frame=frame.filter(~pl.struct('game_id','play_id').is_duplicated() & pl.col('play_id').is_not_null())
    off=frame.group_by('game_id','posteam').agg(pl.len().alias('off_n'),pl.col('epa').sum().alias('off_e'),pl.col('play_type').eq('pass').sum().alias('off_pass'))
    deff=frame.group_by('game_id','defteam').agg(pl.len().alias('def_n'),pl.col('epa').sum().alias('def_e'))
    sums=off.join(deff,left_on=['game_id','posteam'],right_on=['game_id','defteam'],how='inner')
    return { (x['game_id'],x['posteam']):[x[k] for k in ('off_n','off_e','off_pass','def_n','def_e')] for x in sums.to_dicts()},len(frame)

coverage={}; samples=[]
for yr in sorted({g['season'] for g in games}):
    gg=[g for g in games if g['season']==yr]
    metrics,count=neutral_metrics(yr,gg)
    hist=collections.defaultdict(list); n=0; weeks=sorted({g['week'] for g in gg})
    for week in weeks:
        target=[g for g in gg if g['week']==week]
        cutoff=min(g['gameday'] for g in target)
        for g in target:
            if g['game_id'] not in base:continue
            r=base[g['game_id']]
            assert (r['season'],r['week'],r['margin'],r['total'])==(g['season'],g['week'],g['margin'],g['total'])
            vec=[]
            for t in (g['home_team'],g['away_team']):
                prev=[(h,q) for h,q in hist[t] if h['gameday']<cutoff][-5:]
                if len(prev)<3:break
                on,oe,op,dn,de=np.sum([q for h,q in prev],axis=0)
                if on<50 or dn<50:break
                vec.extend([oe/on,de/dn,op/on])
            if len(vec)==6:
                samples.append(dict(g,neutral=vec,extended=r['extended'],score=r['base']))
                n+=1
        for g in target:
            for t in (g['home_team'],g['away_team']):
                v=metrics.get((g['game_id'],t))
                if v is not None:hist[t].append((g,v))
    coverage[str(yr)]=dict(finals=len(gg),qualified_neutral_plays=count,paired_games=n)
rows=collections.defaultdict(dict)
for season in range(2022,2027):
    for week in sorted({r['week'] for r in samples if r['season']==season}):
        test=[r for r in samples if (r['season'],r['week'])==(season,week)]
        first=min(r['gameday'] for r in test)
        if any(g['season']==season and g['week']<week and g['gameday']>=first for g in games):continue
        train=[r for r in samples if (r['season'],r['week'])<(season,week)]
        assert not any(r['season']==season and r['week']>=week for r in train)
        for comparator in ('score','extended'):
            for market in ('margin','total'):
                y=np.array([r[market] for r in train])
                p=[]
                for added in (False,True):
                    def vector(r):return r[comparator]+(r['neutral'] if added else [])
                    p.append(make_pipeline(StandardScaler(),Ridge(alpha=100)).fit(np.array([vector(r) for r in train]),y).predict(np.array([vector(r) for r in test])))
                for g,b,c in zip(test,*p):rows[comparator,market][g['game_id']]=(g,float(b),float(c))

def hit(p,a):return [int((p*a>0).sum()),int(((a!=0)&(p*a<=0)).sum()),int((a==0).sum())]
def summarize(rowgroup,market,bootstrap=False):
    aa=np.array([g[market] for g,b,c in rowgroup]);bb=np.array([b for g,b,c in rowgroup]);cc=np.array([c for g,b,c in rowgroup]);dd=abs(cc-aa)-abs(bb-aa)
    out=dict(n=len(aa),baseline_mae=round(float(abs(bb-aa).mean()),5),candidate_mae=round(float(abs(cc-aa).mean()),5),
             mae_delta=round(float(dd.mean()),5),baseline_rmse=round(float(np.sqrt(((bb-aa)**2).mean())),5),
             candidate_rmse=round(float(np.sqrt(((cc-aa)**2).mean())),5))
    if bootstrap:
        blocks=collections.defaultdict(list)
        for row,d in zip(rowgroup,dd):blocks[(row[0]['season'],row[0]['week'])].append(d)
        sums=np.array([sum(v) for v in blocks.values()]); ns=np.array([len(v) for v in blocks.values()])
        idx=np.random.default_rng(842).integers(0,len(sums),size=(5000,len(sums)))
        bs=sums[idx].sum(axis=1)/ns[idx].sum(axis=1)
        out['weekly_cluster_bootstrap_mae_delta_95']=[round(float(x),5) for x in np.percentile(bs,[2.5,97.5])]
    if market=='margin':out['winners']=[hit(bb,aa),hit(cc,aa)]
    pairs=[(i,k) for i,(g,b,c) in enumerate(rowgroup) if (k:=locked(g,market)) is not None]
    if pairs:
        inds=np.array([i for i,k in pairs]); ll=np.array([k for i,k in pairs])*(1 if market=='margin' else -1)
        out['official_DraftKings']={'n':len(inds),'baseline':hit(bb[inds]+ll,aa[inds]+ll),'candidate':hit(cc[inds]+ll,aa[inds]+ll)}
    return out
report={}
for (base_name,m), group in rows.items():
    data=list(group.values())
    season={str(y):summarize([t for t in data if t[0]['season']==y],m) for y in range(2022,2027)}
    report.setdefault(base_name,{})[m]=dict(pooled=summarize(data,m,True),by_season=season)
payload={
    'status':'research_only','production_changed':False,'as_of':args.as_of,
    'candidate':'Recent neutral early-down offense and defense EPA/play, and offensive pass rate (quarters 1–3, downs 1–2, within seven points at snap; three to five earlier completed team games and at least 50 eligible plays per side).',
    'baseline':'Score-only features equivalent to deployed Ridge score feature fields (reordered), and independent existing all-situation EPA/success/pass-rate research baseline. Compare fixed Ridge on same matched games; no production state changed.',
    'draftkings':'Only official exact DraftKings locks with matching teams, kickoff and per-market timestamps; hit/miss/push; not profit or frozen model comparison.',
    'input_sha256':{k:digest(path) for k,path in [('nflverse_games',args.games),('matched_existing_features',args.baseline_features),('official_dk_locks',args.locks)]},
    'coverage':coverage,'results':report}
args.output.write_text(json.dumps(payload,indent=2)+'\n')
print(json.dumps({k:{m:v['pooled'] for m,v in z.items()} for k,z in report.items()},indent=2))
