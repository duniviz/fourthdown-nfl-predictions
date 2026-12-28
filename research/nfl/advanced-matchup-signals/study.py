"""Research only: authorized free nflverse PFR/FTN/snap/ injury/schedule/PBP data.
No target-week play data, no game-day actual absence substitution."""
import argparse, hashlib, itertools,json,sys
from collections import defaultdict
from pathlib import Path
from datetime import timedelta
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge,LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'qb-power-competitive-efficiency'))
from study import load,features,norm,finite,metrics
sys.path.insert(0,str(ROOT/'matchup-feature-combination-sweep'))
from sweep import archived,criteria
OBJECTIVES=['winner_hits','brier','ats_hits','ou_hits','margin_mae','total_mae']
# Per-game metric entries contain numerator/denominator so sparse events are pooled.
GROUPS={'pressure':['press','sack_per_press','blitz','def_press','def_sack_per_press','def_blitz'],
        'scheme':['motion_rate','motion_epa','pa_rate','pa_epa','rpo_rate','rpo_epa',
                  'def_motion_rate','def_motion_epa','def_pa_rate','def_pa_epa','def_rpo_rate','def_rpo_epa'],
        'throw_quality':['bad_throw','drop','def_bad_throw','def_drop'],
        'turnover_quality':['intworthy','drop','catchable','def_intworthy','def_drop','def_catchable'],
        'kickoff_context':['kick_start','kick_return','kick_touchback','def_kick_start','def_kick_return','def_kick_touchback']}
MINS={'motion_epa':10,'pa_epa':10,'rpo_epa':5,'def_motion_epa':10,'def_pa_epa':10,'def_rpo_epa':5}
def ratio(n,d):return (float(n),float(d)) if finite(n) and finite(d) and d>0 else None
def sum_pair(pairs):
    a=[p for p in pairs if p is not None]
    return (sum(n for n,d in a),sum(d for n,d in a)) if a else None
def mean_ratio(pairs,min_n=1):
    a=sum_pair(pairs)
    return a[0]/a[1] if a and a[1]>=min_n else None
def add_opponent(d,meta):
    out={}
    for (gid,t),r in d.items():
        s=meta.get(gid)
        if not s or t not in (s['home_team'],s['away_team']):continue
        o=s['away_team'] if t==s['home_team'] else s['home_team']
        if (gid,o) not in d:continue
        out[gid,t]=r|{'def_'+k:v for k,v in d[gid,o].items()}
    return out

def input_stats(cache,sched,eligible):
    meta=sched.set_index('game_id').to_dict('index');allgroups=defaultdict(dict);coverage={}
    cols=['game_id','play_id','posteam','defteam','play_type','epa','qb_dropback','pass_attempt','qb_kneel','qb_spike','fixed_drive','drive_start_transition','yardline_100','kickoff_attempt','return_yards','touchback','return_team']
    for y in range(2018,2027):
        raw=pd.read_parquet(cache/f'pbp-{y}.parquet',columns=cols);raw.posteam=raw.posteam.map(norm);raw.defteam=raw.defteam.map(norm);raw.return_team=raw.return_team.map(norm)
        raw=raw[raw.game_id.isin(eligible)].copy()
        df=raw[raw.play_type.isin(['pass','run'])&raw.epa.notna()&raw.qb_kneel.ne(1)&raw.qb_spike.ne(1)]
        counts=df.groupby(['game_id','posteam']).agg(dropbacks=('qb_dropback','sum'),attempts=('pass_attempt','sum')).to_dict('index')
        pfr=pd.read_parquet(cache/f'pass-{y}.parquet');pfr.team=pfr.team.map(norm);pfr.opponent=pfr.opponent.map(norm)
        pressure={};quality={}
        for (gid,t),g in pfr[pfr.game_type.eq('REG')].groupby(['game_id','team']):
            c=counts.get((gid,t));s=meta.get(gid)
            if not c or not s or t not in (s['away_team'],s['home_team']):continue
            opp=s['away_team'] if t==s['home_team'] else s['home_team']
            if not g.opponent.eq(opp).all() or g.pfr_player_id.duplicated().any():continue
            db,att=c['dropbacks'],c['attempts']
            # PFR game-level offensive count, not defender sum (which can double-count).
            if db>=15 and g[['times_pressured','times_blitzed','times_sacked']].notna().all().all():
                press,blitz,sack=[g[k].sum() for k in ('times_pressured','times_blitzed','times_sacked')]
                if 0<=sack<=press<=db and 0<=blitz<=db:
                    pressure[gid,t]=dict(press=ratio(press,db),sack_per_press=(float(sack),float(press)),blitz=ratio(blitz,db))
            if att>=10 and g[['passing_bad_throws','passing_drops']].notna().all().all():
                bad,drop=g.passing_bad_throws.sum(),g.passing_drops.sum()
                if 0<=bad<=att and 0<=drop<=att:quality[gid,t]=dict(bad_throw=ratio(bad,att),drop=ratio(drop,att))
        allgroups['pressure'].update(add_opponent(pressure,meta));allgroups['throw_quality'].update(add_opponent(quality,meta))
        kick={}
        starts=df[df.drive_start_transition.eq('KICKOFF')].sort_values('play_id').drop_duplicates(['game_id','posteam','fixed_drive'],keep='first')
        first=starts.groupby(['game_id','posteam']).yardline_100.agg(['sum','count'])
        ret=raw[raw.kickoff_attempt.eq(1)&raw.return_team.notna()&raw.return_yards.notna()&raw.touchback.notna()].copy()
        # nflverse posteam/return_team on kickoff are receiving team; require agreement.
        ret=ret[ret.return_team.eq(ret.posteam)]
        for (gid,t),g in ret.groupby(['game_id','return_team']):
            if (gid,t) not in first.index:continue
            a=first.loc[(gid,t)];n=a['count'];rec=g.return_yards
            if n>=2 and len(g)>=2:kick[gid,t]=dict(kick_start=ratio(100*n-a['sum'],n),kick_return=ratio(rec.sum(),len(g)),kick_touchback=ratio(g.touchback.sum(),len(g)))
        allgroups['kickoff_context'].update(add_opponent(kick,meta))
        ftn_count=0;scheme={};turn={}
        if y>=2022:
            f=pd.read_parquet(cache/f'ftn-{y}.parquet')
            f=f.rename(columns={'nflverse_game_id':'game_id','nflverse_play_id':'play_id'})
            # Exclude ambiguous play keys, no fuzzy matching.
            f=f.drop_duplicates(['game_id','play_id'],keep=False)
            j=df.merge(f,on=['game_id','play_id'],how='inner',validate='one_to_one')
            ftn_count=len(j);tot=df.groupby(['game_id','posteam']).size().to_dict()
            for (gid,t),g in j.groupby(['game_id','posteam']):
                if len(g)<.75*tot[(gid,t)] or len(g)<30:continue
                passg=g[g.qb_dropback.eq(1)];throws=passg[passg.pass_attempt.eq(1)]
                z={}
                for label,column,base in [('motion','is_motion',g),('pa','is_play_action',passg),('rpo','is_rpo',g)]:
                    good=base[base[column].notna()];sel=good[good[column].eq(True)]
                    if len(good)<.8*len(base) or len(good)==0:break
                    z[label+'_rate']=ratio(len(sel),len(good));z[label+'_epa']=(float(sel.epa.sum()),float(len(sel)))
                if len(z)==6:scheme[gid,t]=z
                if len(throws)>=10 and throws[['is_interception_worthy','is_drop','is_catchable_ball']].notna().all().all():
                    turn[gid,t]={k:ratio(throws[c].eq(True).sum(),len(throws)) for k,c in [('intworthy','is_interception_worthy'),('drop','is_drop'),('catchable','is_catchable_ball')]}
            allgroups['scheme'].update(add_opponent(scheme,meta));allgroups['turnover_quality'].update(add_opponent(turn,meta))
        coverage[y]=dict(pressure_teams=len(pressure),throw_quality_teams=len(quality),kickoff_teams=len(kick),scheme_teams=len(scheme),turnover_teams=len(turn),ftn_matched_plays=ftn_count)
        print(y,coverage[y],flush=True)
    return allgroups,coverage

def prior_groups(sched,base,stats):
    by={r['game_id']:r for r in base};out=[]
    for season,gs in sched.groupby('season',sort=True):
        history={group:defaultdict(list) for group in GROUPS}
        for week,wg in gs.groupby('week',sort=True):
            for s in wg.itertuples():
                r=by.get(s.game_id)
                if not r:continue
                row=dict(r)
                for group,names in GROUPS.items():
                    v=[]
                    for t in (s.home_team,s.away_team):
                        recent=history[group][t][-6:]
                        if len(recent)<3:break
                        for key in names:
                            values=[x.get(key) for x in recent if x.get(key) is not None]
                            val=mean_ratio(values,MINS.get(key,1))
                            if len(values)<3 or val is None:break
                            v.append(val)
                    if len(v)==2*len(names):row[group]=v
                out.append(row)
            for s in wg.itertuples():
                for group in GROUPS:
                    for t in (s.home_team,s.away_team):
                        k=(s.game_id,t)
                        if k in stats[group]:history[group][t].append(stats[group][k])
    return out

def position(p):
    if p in ('T','OT','G','OG','C','OL','LT','RT','LG','RG'):return 'ol'
    if p in ('CB','S','FS','SS','DB','SAF'):return 'secondary'
    if p in ('DE','DT','NT','DL','EDGE','OLB','LB','ILB','MLB'):return 'front'
    return None

def injury_rows(cache,sched,base):
    """Reported statuses timestamped before game, weighted by previous six team games' snaps."""
    ids=pd.read_parquet(cache/'players.parquet',columns=['pfr_id','gsis_id']).dropna().drop_duplicates()
    pfr_to_gsis={k:v.iloc[0].gsis_id for k,v in ids.groupby('pfr_id') if len(v)==1}
    by={r['game_id']:r for r in base};out=[];counts={}
    for y,gs in sched.groupby('season',sort=True):
        snap=pd.read_parquet(cache/f'snap-{y}.parquet');snap.team=snap.team.map(norm);snap['gsis']=snap.pfr_player_id.map(pfr_to_gsis)
        inj=pd.read_parquet(cache/f'inj-{y}.parquet')
        if 'date_modified' not in inj or inj.date_modified.isna().all():counts[y]={'reason':'no source timestamps','games':0};continue
        inj.team=inj.team.map(norm);inj['ts']=pd.to_datetime(inj.date_modified,utc=True,errors='coerce')
        snap=snap[snap.game_type.eq('REG')&snap.gsis.notna()]
        si={}
        for (gid,t),g in snap.groupby(['game_id','team']):
            sp={}
            for pid,a in g.groupby('gsis'):
                if len(a)!=1:continue
                ar=a.iloc[0];pos=position(ar.position)
                if pos:sp[pid]=(pos,ar.offense_pct if pos=='ol' else ar.defense_pct)
            si[gid,t]=sp
        hist=defaultdict(list)
        ing={(w,t):g for (w,t),g in inj[inj.game_type.eq('REG')].groupby(['week','team'])}
        num=0
        for w,wg in gs.groupby('week',sort=True):
            for s in wg.itertuples():
                r=by.get(s.game_id)
                if not r:continue
                k=pd.Timestamp(r['kickoff']);parts=[]
                for t in [s.home_team,s.away_team]:
                    h=hist[t][-6:]
                    if len(h)<3:break
                    g=ing.get((w,t))
                    if g is None:break
                    g=g[(g.ts>=k-timedelta(days=8))&(g.ts<=k-timedelta(minutes=30))]
                    if g.empty:break
                    stats={key:[0.,0.,0.] for key in ('ol','secondary','front')}
                    for pid,p in g[g.gsis_id.notna()].groupby('gsis_id'):
                        latest=p[p.ts.eq(p.ts.max())];statuses=latest.report_status.dropna().unique()
                        if len(statuses)!=1 or statuses[0] not in ('Out','Doubtful'):continue
                        prior=[]
                        for df in h:
                            if pid in df:prior.append(df[pid])
                        if not prior:continue
                        modes={x[0] for x in prior}
                        if len(modes)!=1:continue
                        pos=prior[0][0];shares=[v for _,v in prior if finite(v) and 0<=v<=1]
                        if len(shares)<2:continue
                        share=sum(shares)/len(h) # missing earlier appearances count as no prior workload
                        if share<.35:continue
                        wt=1. if statuses[0]=='Out' else .75
                        stats[pos][0]+=wt*share;stats[pos][1]+=wt
                    for pos in stats:stats[pos][2]=max(0,stats[pos][1]-1)*stats[pos][0]
                    parts.extend([v for pos in ('ol','secondary','front') for v in stats[pos]])
                if len(parts)==18:out.append(dict(r,unit_injury=parts));num+=1
            for s in wg.itertuples():
                for t in (s.home_team,s.away_team):
                    if (s.game_id,t) in si:hist[t].append(si[s.game_id,t])
        counts[y]={'games':num,'timestamped_reports':int(inj.ts.notna().sum())}
    return out,counts

def fit(rows,groups,tyears,holdyears):
    # Paired across variants per experiment. Only prior-season fits.
    rows=[r for r in rows if all(g in r for g in groups)]
    combos=['base']+[ '+'.join(c) for n in range(1,len(groups)+1) for c in itertools.combinations(groups,n)]
    reports={};preds={}
    with threadpool_limits(limits=2):
        for y in [*tyears,*holdyears]:
            tr=[r for r in rows if r['season']<y];te=[r for r in rows if r['season']==y]
            if len(tr)<100 or len(te)<20:continue
            a=np.array([r['actual_margin'] for r in te]);b=np.array([r['actual_total'] for r in te]);sp=np.array([r['spread'] for r in te],float);tl=np.array([r['total_line'] for r in te],float)
            ta=np.array([r['actual_margin'] for r in tr]);tb=np.array([r['actual_total'] for r in tr])
            rr={};raw={};
            for v in combos:
                gs=[] if v=='base' else v.split('+')
                # Include rich prior historical scores+QB power+competitive features as baseline.
                get=lambda r:r['both']+[val for g in gs for val in r[g]]
                x=np.array([get(r) for r in tr]);xt=np.array([get(r) for r in te])
                if not np.isfinite(x).all() or not np.isfinite(xt).all():raise ValueError('nonfinite feature')
                p=make_pipeline(StandardScaler(),LogisticRegression(C=.05,max_iter=1000)).fit(x[ta!=0],ta[ta!=0]>0).predict_proba(xt)[:,1]
                m=make_pipeline(StandardScaler(),Ridge(alpha=100)).fit(x,ta).predict(xt)
                t=make_pipeline(StandardScaler(),Ridge(alpha=100)).fit(x,tb).predict(xt)
                raw[v]=np.array([p,m,t])
            for v,pr in raw.items():
                for w in ([1.] if v=='base' else [.25,.5,.75,1.]):
                    key=v if w==1 else f'{v}@{w:.2f}'
                    pp,mm,tt=raw['base']+w*(pr-raw['base'])
                    rr[key]=metrics(pp,mm,tt,a,b,sp,tl)
                    for i,r in enumerate(te):preds.setdefault(r['game_id'],{})[key]=dict(win=float(pp[i]),margin=float(mm[i]),total=float(tt[i]))
            reports[str(y)]=rr
    def agg(v,ys):
        r=[reports[str(y)][v] for y in ys if str(y) in reports]
        if not r:return {}
        a={k:sum(x[k] for x in r) for k in ['games','decisive','winner_hits','ats_n','ats_hits','ou_n','ou_hits']}
        for k,n in [('margin_mae','games'),('total_mae','games'),('brier','decisive')]:a[k]=sum(x[k]*x[n] for x in r)/a[n]
        return a
    keys=list(next(iter(reports.values()))) if reports else ['base']
    tune={v:agg(v,tyears) for v in keys}
    if not tune['base']:return {'eligible_rows':len(rows),'coverage':'insufficient tuning sample','reports':reports}
    selected={o:min(keys,key=lambda v:(criteria(o,tune[v]),v!='base',v)) for o in OBJECTIVES}
    return {'eligible_rows':len(rows),'variants':keys,'tune':tune,'selected':selected,'holdout':{v:agg(v,holdyears) for v in keys},'reports':reports,
        'official_archive_replay':archived(rows,preds,'base',selected,Path(__file__).resolve().parents[3])}

def compact_result(result):
    # Columnar representation preserves all candidates and all years without repeating field names.
    def table(d):
        cols=list(next(iter(d.values()))) if d else []
        return {'columns':cols,'rows':{key:[round(value[c],8) if isinstance(value[c],float) else value[c] for c in cols] for key,value in d.items()}}
    for test in result['tests'].values():
        for k in ('tune','holdout'):
            if k in test:test[k]=table(test[k])
        if 'reports' in test:test['reports']={y:table(rows) for y,rows in test['reports'].items()}
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument('--cache',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    feature_cache=a.cache/'advanced-features.json'
    source_hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [a.cache/'schedule.csv',*sorted(a.cache.glob('*.parquet'))]}
    cached=json.loads(feature_cache.read_text()) if feature_cache.exists() else {}
    if cached.get('source_hashes')==source_hashes:
        rows,inj,cov,ic=cached['rows'],cached['inj'],cached['coverage'],cached['injury_coverage']
    else:
        sched,obs,basecov=load(a.cache);base=features(sched,obs)
        eligible={s.game_id for s in sched.itertuples() if (s.game_id,s.home_team) in obs and (s.game_id,s.away_team) in obs}
        stats,cov=input_stats(a.cache,sched,eligible)
        rows=prior_groups(sched,base,stats);inj,ic=injury_rows(a.cache,sched,base)
        feature_cache.write_text(json.dumps(dict(rows=rows,inj=inj,coverage=cov,injury_coverage=ic,source_hashes=source_hashes)))
    tests={}
    for group in GROUPS:
        ts=[2023] if group in ('scheme','turnover_quality') else [2022,2023]
        tests[group]=fit(rows,[group],ts,[2024,2025,2026])
    tests['combined']=fit(rows,list(GROUPS),[2023],[2024,2025,2026])
    tests['unit_injury']=fit(inj,['unit_injury'],[2022],[2023,2024])
    result=dict(research_only=True,production_changed=False,method='Free nflverse prior-week PFR pressure/bad throws, FTN charting, kick-specific field position and dated injury reports weighted by previous snap shares. Rich base from prior QB/competitive study. Individual tests paired subset; combined all 32 subsets; selection only tuning season(s), later season test. No target QB or observed target week plays. Schedule lines references; archived replay uses qualified frozen exact records only.',coverage=cov,injury_coverage=ic,groups=GROUPS,tests=tests,
        source_hashes=source_hashes)
    a.output.write_text(json.dumps(compact_result(result),separators=(',',':'))+'\n');print(json.dumps({k:{n:v.get(n) for n in ['eligible_rows','selected','holdout','official_archive_replay']} for k,v in tests.items()},indent=2))
if __name__=='__main__':main()
