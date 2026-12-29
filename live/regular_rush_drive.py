"""Approved bounded Regular rushing-yard overlay, prior-week NFLverse PBP only."""
import hashlib,json,math,os,tempfile,urllib.request
from datetime import datetime,timedelta,timezone
from pathlib import Path
from live.team_score_context import stamp,team,game_time
from live.pregame_capture_guard import LOCK_LEAD
from live.publish_regular_margin import final_ids

VERSION='rushing-drive-context-v1'
WEIGHTS=Path(__file__).with_name('regular_rush_drive_weights.json')
PBP='https://github.com/nflverse/nflverse-data/releases/download/pbp/play_by_play_{year}.parquet'
SCHEDULE='https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv'

def load_weights(path=WEIGHTS):
    raw=path.read_bytes();w=json.loads(raw)
    if w.get('version')!=VERSION or w.get('training_through')!=2023 or w.get('selection_season')!=2024 or w.get('blend')!=.5 or w.get('cap')!=6.:raise ValueError('Unexpected rushing artifact version')
    c=w.get('features',[])
    if len(c)!=82 or len(set(c))!=82 or any(len(w[k])!=82 for k in ('mean','scale','coef')) or not all(math.isfinite(x) for k in ('mean','scale','coef') for x in w[k]) or any(x<=0 for x in w['scale']):raise ValueError('Invalid rushing weights')
    if not math.isfinite(w['intercept']):raise ValueError('Invalid rushing intercept')
    return w,hashlib.sha256(raw).hexdigest()

def delta(w,vector,prior):
    if len(vector)!=len(w['features']) or not all(math.isfinite(x) for x in vector) or not math.isfinite(prior):return None
    residual=w['intercept']+sum(c*(x-m)/s for c,x,m,s in zip(w['coef'],vector,w['mean'],w['scale']))
    # Exact holdout transform: nonnegative standalone, selected 50% blend,
    # capped at six yards before applying to the current Regular estimate.
    return max(-6.,min(6.,.5*(max(0.,prior+residual)-prior)))

def eligible(feed,forecast,locks,now):
    from collections import Counter
    season,week=forecast.get('season'),forecast.get('week')
    fs,ps=stamp(forecast.get('generated_at_utc')),stamp(feed.get('generated_at_utc'))
    if (feed.get('season'),feed.get('week'))!=(season,week) or not isinstance(season,int) or season<2026 or not isinstance(week,int) or not 1<=week<=18 or not fs or not ps or not fs<=ps<=now or now-ps>timedelta(hours=2):
        return {},{}
    closed=final_ids(locks)
    games={g['game_id']:g for g in forecast.get('games',[]) if g.get('game_id') and g.get('game_id') not in closed and stamp(g.get('kickoff_utc')) and now<stamp(g['kickoff_utc'])-LOCK_LEAD and (g.get('season'),g.get('week'))==(season,week)}
    rows={}
    counts=Counter((r.get('game_id'),r.get('player_id')) for r in feed.get('players',[]) if r.get('stat_key')=='rushing_yards')
    for r in feed.get('players',[]):
        key=(r.get('game_id'),r.get('player_id'));g=games.get(key[0])
        if (counts[key]!=1 or not g or not key[1] or r.get('stat_key')!='rushing_yards' or r.get('availability_status') in ('out','inactive','ir') or r.get('regular_rush_drive_context') or (r.get('player_ml_shadow') or {}).get('active') is True):continue
        if {team(r.get('team')),team(r.get('opponent'))}!={team(g.get('home')),team(g.get('away'))}:continue
        if type(r.get('projection')) not in (float,int) or not math.isfinite(r['projection']) or r['projection']<0:continue
        rows[key]=r
    return games,rows

def verified_profiles(t,p,schedules,games,rows,forecast,now,w):
    import numpy as np,pandas as pd
    from tools.nfl_drive_feature_grid import features,BASE,GROUPS,PB,PG
    season,week=forecast['season'],forecast['week']
    completed={}
    expected={}
    targets={}
    for s in schedules:
        try:
            gid=str(s['game_id']);yr=int(s['season']);wk=int(s['week']);kick=game_time(s)
            h,a=team(s['home_team']),team(s['away_team'])
            if s.get('game_type')!='REG' or not kick:continue
            if yr==season and wk==week:targets[gid]=(h,a,kick)
            if (yr,wk)>=(season,week):continue
            for tm in (h,a):expected.setdefault(tm,[]).append((yr,wk,kick,gid))
            if kick+timedelta(hours=6)>now:continue
            hs,aws=float(s['home_score']),float(s['away_score'])
            if not all(math.isfinite(v) for v in (hs,aws)):continue
            completed[gid]=(h,a,hs,aws)
        except (KeyError,TypeError,ValueError):continue
    # Full schedule reconciliation of every admitted historical game, not target data.
    valid=set()
    for gid,g in t.groupby('game_id'):
        c=completed.get(gid)
        if c and len(g)==2 and set(g.posteam.map(team))==set(c[:2]) and (float(g.hs.iloc[0]),float(g.aws.iloc[0]))==c[2:]:valid.add(gid)
    t=t[t.game_id.isin(valid)].copy();p=p[p.game_id.isin(valid)].copy()
    # Do not predict from missing recent team games, or use a forecast identity
    # that disagrees with the public regular-season schedule.
    approved={};sources={}
    for gid,g in games.items():
        h,a=team(g.get('home')),team(g.get('away'));kick=stamp(g['kickoff_utc'])
        if targets.get(gid)!=(h,a,kick):continue
        last={tm:[r[3] for r in sorted(expected.get(tm,[]))[-3:]] for tm in (h,a)}
        if any(len(v)!=3 or any(k not in valid for k in v) for v in last.values()):continue
        approved[gid]=g;sources[gid]=last
    if not approved:return {}
    f=BASE+sum(GROUPS.values(),[])
    tnew=[];pnew=[]
    for gid,g in approved.items():
        for h,a,home in [(team(g['home']),team(g['away']),1.),(team(g['away']),team(g['home']),0.)]:
            tnew.append(dict(game_id=gid,year=season,week=week,posteam=h,opp=a,homeflag=home,**{c:np.nan for c in f}))
    for (gid,pid),r in rows.items():
        if gid not in approved:continue
        pnew.append(dict(game_id=gid,year=season,week=week,posteam=team(r['team']),pid=pid,role='rush',**{c:np.nan for c in PB+sum(PG.values(),[])}))
    if not pnew:return {}
    t=pd.concat([t,pd.DataFrame(tnew)],ignore_index=True);p=pd.concat([p,pd.DataFrame(pnew)],ignore_index=True)
    _,frame=features(t,p);frame=frame[(frame.year==season)&(frame.week==week)&frame.role.eq('rush')]
    result={}
    for r in frame.itertuples(index=False):
        d=r._asdict();key=(d['game_id'],d['pid'])
        if key not in rows or d['posteam']!=team(rows[key]['team']):continue
        prior=d['player_yards']
        # Training imputed unavailable contextual values as zero. Runtime
        # requires finite recent features and a complete matched player history.
        vec=[float(d[c]) for c in w['features']]
        amount=delta(w,vec,float(prior))
        if amount is None:continue
        result[key]={'delta':amount,'prior_yards':float(prior),'features':vec,'last_three_team_games':sources[key[0]]}
    return result

def apply(feed,forecast,locks,profiles,weights,digest,now):
    games,rows=eligible(feed,forecast,locks,now)
    count=0
    for key,r in rows.items():
        proof=profiles.get(key)
        if not proof or proof.get('delta')!=delta(weights,proof.get('features',[]),proof.get('prior_yards',float('nan'))):continue
        base=r['projection'];candidate=round(max(0.,base+proof['delta']),1)
        if candidate>250 or abs(candidate-base)>6.01 or candidate==base:continue
        r['projection']=candidate
        r['regular_rush_drive_context']={'version':VERSION,'weights_sha256':digest,'game_id':key[0],'player_id':key[1],'kickoff_utc':games[key[0]]['kickoff_utc'],'source_forecast_at_utc':feed['generated_at_utc'],'checked_at_utc':now.isoformat(),'base_projection':base,'adjusted_projection':candidate,**proof}
        count+=1
    return count

def download(url,path):
    with urllib.request.urlopen(url,timeout=25) as r:
        path.write_bytes(r.read())

def main():
    if os.getenv('FOURTHDOWN_REGULAR_RUSH_DRIVE')=='off':return
    import pandas as pd
    from live.validate_props import validate
    from tools.nfl_drive_feature_grid import prepare
    p=Path('data/player-research.json');feed=json.loads(p.read_text())
    forecast=json.loads(Path('data/live-v2.json').read_text())
    locks=json.loads(Path('data/game-official-pregame-locks.json').read_text())['records']
    now=datetime.now(timezone.utc);games,rows=eligible(feed,forecast,locks,now)
    if not rows:print('Regular rushing drive context: no eligible unlocked rows');return
    try:
        w,digest=load_weights()
        with tempfile.TemporaryDirectory() as folder:
            data=Path(folder)
            from concurrent.futures import ThreadPoolExecutor
            years=range(2021,forecast['season']+1)
            with ThreadPoolExecutor(max_workers=4) as executor:
                list(executor.map(lambda y:download(PBP.format(year=y),data/f'{y}.parquet'),years))
            download(SCHEDULE,data/'schedule.csv')
            schedules=pd.read_csv(data/'schedule.csv',low_memory=False).to_dict('records')
            t,pl,_=prepare(data,through=forecast['season'],cutoff_week=forecast['week'])
            profiles=verified_profiles(t,pl,schedules,games,rows,forecast,datetime.now(timezone.utc),w)
        now=datetime.now(timezone.utc)
        n=apply(feed,forecast,locks,profiles,w,digest,now)
        if n:
            validate(feed['players'])
            tmp=p.with_suffix('.rush.tmp');tmp.write_text(json.dumps(feed,indent=2)+'\n');tmp.replace(p)
        print(f'Regular rushing drive context: adjusted {n} eligible rows')
    except Exception as exc:
        print(f'::warning::Regular rushing context unavailable ({type(exc).__name__}); retaining existing forecasts')
if __name__=='__main__':main()
