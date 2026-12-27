"""Research-only NFL totals experiment using prior-week game/team QBR and xpass."""
import argparse,json,math,hashlib
from collections import defaultdict
from pathlib import Path
from datetime import datetime,timezone,timedelta
import numpy as np
import pandas as pd
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error
from threadpoolctl import threadpool_limits

BASE_NAMES=['points_for','points_against','epa','success','plays','pass_rate','pass_epa','rush_epa','def_epa','def_pass_epa','def_rush_epa','redzone','cpoe']
XPASS_NAMES=['expected_pass_rate','pass_oe','expected_dropbacks','neutral_expected_pass_rate','neutral_pass_oe','def_expected_pass_rate','def_pass_oe','def_expected_dropbacks','def_neutral_expected_pass_rate','def_neutral_pass_oe']
QBR_NAMES=['qbr_total','qbr_raw','pts_added_per_play','qb_plays','opp_qbr_total','opp_qbr_raw','opp_pts_added_per_play','opp_qb_plays','qualifier_dominance']
TEAMS={'LAR':'LA','JAC':'JAX','WSH':'WAS','OAK':'LV','LV':'LV','SD':'SD','STL':'STL'}
def team(v):return TEAMS.get(str(v),str(v))
def iso(v):return datetime.fromisoformat(v.replace('Z','+00:00'))
def finite(v):return pd.notna(v) and np.isfinite(float(v))

def setup(pbpdir,qbrpath,first_season=2018,last_season=2026):
    sched=pd.read_parquet(pbpdir/'schedule.parquet')
    sched=sched[sched.game_type.eq('REG') & sched.season.between(first_season,last_season) & sched.home_score.notna() & sched.away_score.notna()].copy()
    sched.home_team=sched.home_team.map(team);sched.away_team=sched.away_team.map(team);schedule=sched.set_index('game_id').to_dict('index')
    q=pd.read_parquet(qbrpath);q=q[q.season.between(first_season,last_season)&q.season_type.eq('Regular')].copy()
    # exact stable IDs and qualification; never impute unqualified rows as zeros
    q['team_abb']=q.team_abb.map(team);q['opp_abb']=q.opp_abb.map(team)
    counts=defaultdict(int);qbr_by_game={};features={};source_counts={}
    for yr in range(first_season,last_season+1):
        cols=['game_id','week','season_type','posteam','defteam','play_type','epa','success','cpoe','yardline_100','qb_dropback','passer_player_id','rusher_player_id','xpass','pass_oe','down','wp','total_home_score','total_away_score']
        raw=pd.read_parquet(pbpdir/f'pbp-{yr}.parquet',columns=cols)
        raw.posteam=raw.posteam.map(team);raw.defteam=raw.defteam.map(team)
        complete=[]
        for gid,g in raw.groupby('game_id'):
            s=schedule.get(gid)
            if not s:continue
            # exact completed score identity, not merely a PBP game ID or same-week label
            if (g.total_home_score.max(),g.total_away_score.max())!=(s['home_score'],s['away_score']):continue
            if not {s['home_team'],s['away_team']}.issubset(set(g.posteam)):continue
            complete.append(gid)
        df=raw[raw.game_id.isin(complete)&raw.play_type.isin(['pass','run'])&raw.epa.notna()].copy()
        df=df[df.posteam.isin(set(sched.home_team))&df.defteam.isin(set(sched.home_team))]
        df['pass_flag']=df.play_type.eq('pass').astype(float)
        df['red']=df.yardline_100.le(20).astype(float)
        df['pass_epa']=df.epa.where(df.play_type.eq('pass'));df['rush_epa']=df.epa.where(df.play_type.eq('run'))
        # xpass is probability of dropback; pass_oe = 100*(observed pass - expected).
        valid=df.xpass.between(0,1)&df.qb_dropback.isin([0,1])&df.pass_oe.between(-100,100)
        df['xp']=df.xpass.where(valid);df['oe']=df.pass_oe.where(valid)
        neutral=valid&df.down.isin([1,2])&df.wp.between(.20,.80)
        df['nxp']=df.xpass.where(neutral);df['noe']=df.pass_oe.where(neutral)
        metrics=dict(epa=('epa','mean'),success=('success','mean'),plays=('epa','size'),pass_rate=('pass_flag','mean'),pass_epa=('pass_epa','mean'),rush_epa=('rush_epa','mean'),redzone=('red','mean'),cpoe=('cpoe','mean'),expected_pass_rate=('xp','mean'),pass_oe=('oe','mean'),expected_dropbacks=('xp','sum'),neutral_expected_pass_rate=('nxp','mean'),neutral_pass_oe=('noe','mean'),xpass_n=('xp','count'),neutral_xpass_n=('nxp','count'))
        off=df.groupby(['game_id','posteam']).agg(**metrics);deff=df.groupby(['game_id','defteam']).agg(**metrics).add_prefix('def_')
        off.index=off.index.set_names(['game_id','team']);deff.index=deff.index.set_names(['game_id','team']);agg=off.join(deff,how='inner')
        for (gid,t),r in agg.iterrows():
            s=schedule[gid]; h=t==s['home_team']; opp=s['away_team'] if h else s['home_team']
            if t not in (s['home_team'],s['away_team']):continue
            row=r.to_dict();row.update(points_for=s['home_score'] if h else s['away_score'],points_against=s['away_score'] if h else s['home_score'])
            # treat sparse XPass as missing instead of misleading zero expected attempts.
            for prefix in ('','def_'):
                if row[prefix+'xpass_n']<20:
                    for name in XPASS_NAMES[:5]:row[prefix+name]=None
                elif row[prefix+'neutral_xpass_n']<10:
                    for name in XPASS_NAMES[3:5]:row[prefix+name]=None
            features[(gid,t)]=row
        # Map QB stable GSIS ID to the precise team and game in PBP.
        identity=set()
        for col in ['passer_player_id','rusher_player_id']:
            identity.update(tuple(r) for r in df[['game_id','posteam',col]].dropna().drop_duplicates().itertuples(index=False,name=None))
        selected=q[q.season.eq(yr)]
        qual=selected[selected.qualified.eq(True)]
        qcounts={'raw':int(len(selected)),'qualified':int(len(qual)),'nonqualified':int(len(selected)-len(qual)),'matched':0,'reason_mismatch':0}
        by=defaultdict(list);seen=set()
        for r in qual.to_dict('records'):
            gid=r['nflverse_game_id'];t=r['team_abb'];gsis=r['gsis_id'];s=schedule.get(gid)
            if not s or (gid,t,gsis) not in identity or (gid,gsis) in seen: qcounts['reason_mismatch']+=1;continue
            if int(r['week_num'])!=int(s['week']) or t not in (s['home_team'],s['away_team']) or r['opp_abb']!=(s['away_team'] if t==s['home_team'] else s['home_team']):qcounts['reason_mismatch']+=1;continue
            if not finite(r['qb_plays']) or float(r['qb_plays'])<10 or not all(finite(r[k]) for k in ['qbr_total','qbr_raw','pts_added']):qcounts['reason_mismatch']+=1;continue
            # ESPN game ID must match schedule when present.
            if pd.notna(s.get('espn')) and str(s['espn']).split('.')[0]!=str(r['game_id']).split('.')[0]:qcounts['reason_mismatch']+=1;continue
            seen.add((gid,gsis));by[(gid,t)].append(r);qcounts['matched']+=1
        for (gid,t),rr in by.items():
            qb_plays=sum(r['qb_plays'] for r in rr)
            qbr_by_game[(gid,t)]={'qbr_total':sum(r['qbr_total']*r['qb_plays'] for r in rr)/qb_plays,
             'qbr_raw':sum(r['qbr_raw']*r['qb_plays'] for r in rr)/qb_plays,
             'pts_added_per_play':sum(r['pts_added'] for r in rr)/qb_plays,
             'qb_plays':qb_plays,'qualifier_dominance':max(r['qb_plays'] for r in rr)/qb_plays}
        counts[yr]=qcounts
        source_counts[yr]={'schedule_completed':sum(s['season']==yr for s in schedule.values()),'score_reconciled_pbp_games':len(complete),'eligible_pass_run_plays':int(len(df)),'xpass_eligible_plays':int(valid.sum()),'pass_oe_consistent_sample':float(np.mean(abs(df.loc[valid,'pass_oe']-(df.loc[valid,'qb_dropback']-df.loc[valid,'xpass'])*100)<.01)) if valid.any() else None}
    for (gid,t),r in features.items():
        s=schedule[gid];o=s['away_team'] if t==s['home_team'] else s['home_team']
        r.update(qbr_by_game.get((gid,t),{}))
        r.update({'opp_'+k:v for k,v in qbr_by_game.get((gid,o),{}).items() if k!='qualifier_dominance'})
    return sched,features,dict(counts),source_counts

def rows_from(sched,features):
    # Freeze entire prior-week histories before adding that week's results.
    history=defaultdict(list);out=[]
    for (yr,week),games in sched.groupby(['season','week'],sort=True):
        for s in games.itertuples(index=False):
            if min(len(history[(yr,s.home_team)]),len(history[(yr,s.away_team)]))<3:continue
            parts={}
            for side,t in [('home',s.home_team),('away',s.away_team)]:
                prior=history[(yr,t)][-5:]
                for group,keys in [('base',BASE_NAMES),('xpass',XPASS_NAMES),('qbr',QBR_NAMES)]:
                    vals=[];valid=True
                    for k in keys:
                        a=[r.get(k) for r in prior if finite(r.get(k))]
                        # base and new groups require at least three completed prior games for each feature.
                        if len(a)<3:valid=False;break
                        vals.append(float(np.mean(a)))
                    if valid:parts[side+'_'+group]=vals
            if not all(f'{side}_{group}' in parts for side in ('home','away') for group in ('base','xpass','qbr')):continue
            base=[float(week),*parts['home_base'],*parts['away_base']]
            out.append({'game_id':s.game_id,'season':int(yr),'week':int(week),'home':s.home_team,'away':s.away_team,
              'kickoff':pd.Timestamp(s.gameday+' '+(s.gametime or '00:00'),tz='America/New_York').tz_convert('UTC').isoformat(),
              'actual_home':float(s.home_score),'actual_away':float(s.away_score),'actual_total':float(s.home_score+s.away_score),
              'market':float(s.total_line) if finite(s.total_line) else None,'base':base,
              'xpass':base+parts['home_xpass']+parts['away_xpass'],'qbr':base+parts['home_qbr']+parts['away_qbr'],
              'combined':base+parts['home_xpass']+parts['away_xpass']+parts['home_qbr']+parts['away_qbr']})
        for s in games.itertuples(index=False):
            for t in (s.home_team,s.away_team):
                if (s.game_id,t) in features:history[(yr,t)].append(features[(s.game_id,t)])
    return out

def model_predict(train,test):
    p={}
    for key in ['base','xpass','qbr','combined']:
        x=np.array([r[key] for r in train]);xt=np.array([r[key] for r in test]);y=np.array([r['actual_total'] for r in train])
        ridge=make_pipeline(StandardScaler(),Ridge(alpha=100)).fit(x,y).predict(xt)
        boosted=HistGradientBoostingRegressor(max_iter=100,max_leaf_nodes=9,min_samples_leaf=20,l2_regularization=20,random_state=42).fit(x,y).predict(xt)
        p['ridge_'+key]=ridge
        p['blend_'+key]=.55*ridge+.45*boosted
    return p

def metric(pred,actual,lines):
    p=np.asarray(pred);a=np.asarray(actual);l=np.asarray(lines,float)
    m=np.isfinite(l)&(a!=l)
    direction=np.sign(p-l);act=np.sign(a-l)
    both=m&(direction!=0)
    return {'games':int(len(a)),'mae':float(np.mean(abs(p-a))),'bias':float(np.mean(p-a)),
     'ou_decisions':int(both.sum()),'ou_hits':int(np.sum(both&(direction==act))),
     'market_push':int((np.isfinite(l)&(a==l)).sum()),'no_pick':int((m&(direction==0)).sum())}
def paired(p,q,a,l):
    p,q,a,l=map(np.asarray,(p,q,a,l));m=np.isfinite(l)&(a!=l)&(p!=l)&(q!=l)
    return {'same_decisive_markets':int(m.sum()),'base_hits':int((m&(np.sign(p-l)==np.sign(a-l))).sum()),
     'new_hits':int((m&(np.sign(q-l)==np.sign(a-l))).sum()),'base_only':int((m&(np.sign(p-l)==np.sign(a-l))&(np.sign(q-l)!=np.sign(a-l))).sum()),'new_only':int((m&(np.sign(p-l)!=np.sign(a-l))&(np.sign(q-l)==np.sign(a-l))).sum())}

def exact_archived(rows,locks,finals):
    fina={r['game_id']:r for r in finals};out=[]
    for r in locks:
        if r.get('source')!='DraftKings' or r.get('lock_status')!='official':continue
        gid=r['game_id'];f=fina.get(gid);s=rows.get(gid)
        if not f or not s:continue
        try:
            k,c,fc,o,q=map(iso,[r['kickoff_utc'],r['captured_at_utc'],r['forecast_at_utc'],r['dk_total_observed_at_utc'],r['dk_total_updated_at_utc']])
            if not q<=o<=c<k or not fc<=c or not timedelta(minutes=10)<=k-c<=timedelta(minutes=65) or o-q>timedelta(hours=2):continue
            if iso(s['kickoff'])!=k or team(r['home'])!=s['home'] or team(r['away'])!=s['away']:continue
            if any(f.get(x)!=r.get(x) for x in ('kickoff_utc','lock_status','dk_total','forecast_at_utc','dk_at_utc','season','week')):continue
            if (f['home_score'],f['away_score'])!=(s['actual_home'],s['actual_away']):continue
            if not finite(r['dk_total']) or not finite(r['projected_total']):continue
            ml=None
            e=r.get('game_ml_card_evidence',{}).get('game_total',{})
            try:
                if e.get('game_id')==gid and iso(e['kickoff_utc'])==k and iso(e['source_forecast_at_utc'])==fc and fc<=iso(e['generated_at_utc'])<=iso(e['published_at_utc'])<=c:
                    sel=e.get('selected',{}).get('model');v=e.get('predictions',{}).get(sel)
                    if finite(v):ml=float(v)
            except (ValueError,KeyError,TypeError,AttributeError):
                pass
            out.append({'game_id':gid,'line':float(r['dk_total']),'actual':s['actual_total'],'regular':float(r['projected_total']),'ml':ml})
        except (ValueError,KeyError,TypeError,AttributeError):continue
    return out

def main():
    p=argparse.ArgumentParser();p.add_argument('--pbpdir',type=Path,required=True);p.add_argument('--qbr',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--predictions',type=Path);a=p.parse_args()
    sched,features,qbr_counts,pbp_counts=setup(a.pbpdir,a.qbr)
    rows=rows_from(sched,features)
    print('eligible',pd.Series([r['season'] for r in rows]).value_counts().sort_index().to_dict(),flush=True)
    print('QBR coverage',qbr_counts,flush=True)
    predictions={};reports={}
    # choose feature addition on 2022/23 only, report all untouched 2024–26 comparisons.
    with threadpool_limits(limits=2):
        for yr in range(2022,2027):
            train=[r for r in rows if r['season']<yr];test=[r for r in rows if r['season']==yr]
            p=model_predict(train,test)
            report={}
            for name,pred in p.items():
                a0=[r['actual_total'] for r in test];lines=[r['market'] for r in test]
                base=p[name.split('_')[0]+'_base']
                report[name]={**metric(pred,a0,lines),**paired(base,pred,a0,np.asarray(lines,float))}
            reports[str(yr)]={'train':len(train),'test':len(test),'models':report}
            for i,r in enumerate(test):predictions[r['game_id']]={k:float(v[i]) for k,v in p.items()}
            print(yr,json.dumps(reports[str(yr)]),flush=True)
    # Each model family independently chooses its predeclared best incremental group on tune only.
    selected={}
    for family in ('ridge','blend'):
        choices=[family+'_'+k for k in ('base','xpass','qbr','combined')]
        def tune(k):
            r=[reports[str(y)]['models'][k] for y in (2022,2023)]
            return sum(x['games']*x['mae'] for x in r)/sum(x['games'] for x in r)
        selected[family]=min(choices,key=tune)
    locked=json.load(open(a.pbpdir/'game-official-pregame-locks.json'))['records'];finals=json.load(open(a.pbpdir/'game-official-results.json'))['rows']
    archive=exact_archived({r['game_id']:r for r in rows},locked,finals)
    ar={}
    for family in ('ridge','blend'):
        for group in ('xpass','qbr','combined'):
            k=family+'_'+group;base=family+'_base';vs=[q for q in archive if q['game_id'] in predictions]
            ar[k]={}
            for name in ['regular','ml']:
                v=[r for r in vs if r[name] is not None]
                if not v:continue
                actual=[r['actual'] for r in v];lines=[r['line'] for r in v];b=[r[name] for r in v]
                new=[r[name]+predictions[r['game_id']][k]-predictions[r['game_id']][base] for r in v]
                ar[k][name]={'base':metric(b,actual,lines),'challenger':metric(new,actual,lines),**paired(b,new,actual,lines)}
            ar[k]['direct_rich_model']={'base':metric([predictions[r['game_id']][base] for r in vs],[r['actual'] for r in vs],[r['line'] for r in vs]),'challenger':metric([predictions[r['game_id']][k] for r in vs],[r['actual'] for r in vs],[r['line'] for r in vs])} if vs else {}
    if a.predictions:
        a.predictions.write_text(json.dumps({'method':'strict prior-season fitted reconstructed predictions; no frozen challenger data',
            'rows':[{k:r[k] for k in ('game_id','season','week','home','away','kickoff','actual_total','market') } | {'predictions':predictions[r['game_id']]} for r in rows if r['game_id'] in predictions],
            'archive':archive},separators=(',',':'))+'\n')
    result={'method':'Strict season-forward model fits; all features built from completed score-reconciled prior weeks, recent 5 games with >=3 finite rows per metric. No target QB identity or target xpass. Same paired sample for all variants. Schedule lines are market reference only; exact DK archive replay applies candidate delta to genuinely frozen score centers, not frozen challenger predictions.','qbr_counts':qbr_counts,'pbp_counts':pbp_counts,'eligible_rows':len(rows),'tune_selected':selected,'holdout':reports,'archived_quote_replay':ar,'archive_rows':len(archive),'input_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [a.qbr,*a.pbpdir.glob('pbp-*.parquet'),a.pbpdir/'schedule.parquet',a.pbpdir/'game-official-pregame-locks.json',a.pbpdir/'game-official-results.json']}}
    a.output.write_text(json.dumps(result,indent=2)+'\n');print('selected',selected,'archive',len(archive),json.dumps(ar),flush=True)
if __name__=='__main__':main()
