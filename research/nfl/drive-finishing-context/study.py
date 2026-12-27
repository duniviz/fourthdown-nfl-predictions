"""Research-only prior-week NFL drive finishing and field-position residual overlay."""
import argparse,json
from collections import defaultdict
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
ROOT=Path(__file__).parent
REPO=Path(__file__).resolve().parents[3]
COLS=['game_id','play_id','posteam','fixed_drive','fixed_drive_result','drive_inside20','yardline_100','game_seconds_remaining','qtr','score_differential','play_type','epa','yards_gained','interception','fumble_lost']
BASE=['points','plays','epa','yp','success','turnovers']
EXTRA=['drives','startfield','td_per_drive','fg_per_drive','rz_rate','rz_td','plays_per_drive','neutral_clock','explosive']
N=len(BASE)+len(EXTRA)
P=np.array([22,64,0,5.5,.45,1.3,10.5,28,.22,.14,.31,.55,6.,25.,.08],float)
assert len(P)==N
ALPHA=100
WEIGHTS=(0,.25,.5,.75,1.)
def aggregate(p,game_ids):
    p=p[p.game_id.isin(game_ids)].drop_duplicates(['game_id','play_id']).sort_values(['game_id','play_id']).copy()
    p=p[p.posteam.notna() & p.play_type.isin(['pass','run','field_goal']) & p.fixed_drive.notna()]
    scr=p[p.play_type.isin(['pass','run'])].copy()
    scr['success']=np.where(scr.epa.notna(),scr.epa>0,np.nan)
    scr['explosive']=np.where(scr.yards_gained.notna(), np.where(scr.play_type=='pass',scr.yards_gained>=20,scr.yards_gained>=10), np.nan)
    scr['turnover']=scr.interception.fillna(0)+scr.fumble_lost.fillna(0)
    group=['game_id','posteam']
    scr_group=scr.groupby(group)
    plays=scr_group.agg(plays=('play_id','size'),epa=('epa','mean'),yp=('yards_gained','mean'),success=('success','mean'),turnovers=('turnover','sum'),explosive=('explosive','mean'))
    drives=p.groupby(group+['fixed_drive']).agg(startyard=('yardline_100','first'),result=('fixed_drive_result','first'),rz=('drive_inside20','max'),plays=('play_id','size')).reset_index()
    drives['startfield']=100-drives.startyard
    drives['td']=(drives.result=='Touchdown').astype(float)
    drives['fg']=(drives.result=='Field goal').astype(float)
    drives['rztd']=np.where(drives.rz==1,drives.td,np.nan)
    drive=drives.groupby(group).agg(drives=('fixed_drive','size'),startfield=('startfield','mean'),td_per_drive=('td','mean'),fg_per_drive=('fg','mean'),rz_rate=('rz','mean'),rz_td=('rztd','mean'),plays_per_drive=('plays','mean'))
    # Time between meaningful offensive plays on same drive, in a close game.
    scr['elapsed']=scr.groupby(group+['fixed_drive']).game_seconds_remaining.diff()*-1
    neu=scr[(scr.qtr<=3)&(scr.score_differential.abs()<=8)&scr.elapsed.between(1,50)].groupby(group).elapsed.mean().rename('neutral_clock')
    return plays.join(drive).join(neu)
def build(s,ag):
    hist=defaultdict(list); league=[]; rows=[]
    for (season,week),games in s.groupby(['season','week'],sort=True):
        gmean=float(np.mean(league[-100:])) if len(league)>=30 else 44.
        oldmean=float(np.mean(league[-500:])) if len(league)>=100 else 44.
        prior=P.copy();prior[0]=gmean/2
        def state(team):
            recent=hist[team][-12:]
            if len(recent)<3:return None
            ww=np.array([2**(-(len(recent)-i-1)/5)*(.55 if y!=season else 1.) for i,(y,v) in enumerate(recent)])
            arr=np.array([v for _,v in recent])
            # Missing drive metric (eg zero RZ drives) shrinks to league, never treated as 0.
            good=np.isfinite(arr); adjusted=np.where(good,arr,0.)
            return (np.sum(adjusted*ww[:,None,None],axis=0)+4*prior)/(np.sum(good*ww[:,None,None],axis=0)+4)
        teams=set(games.home_team)|set(games.away_team)
        states={t:state(t) for t in teams}
        updates=[]
        for g in games.itertuples():
            H,A=states[g.home_team],states[g.away_team]
            # Only known schedule facts are used current-game; fixed domes only.
            common=[gmean,oldmean,week,int(g.div_game==1),int(g.roof=='dome')]
            if H is not None and A is not None:
                hf=np.r_[H[0,:len(BASE)],A[1,:len(BASE)],common,g.home_rest-g.away_rest,1.]
                af=np.r_[A[0,:len(BASE)],H[1,:len(BASE)],common,g.away_rest-g.home_rest,0.]
                hx=np.r_[hf,H[0,len(BASE):],A[1,len(BASE):]]
                ax=np.r_[af,A[0,len(BASE):],H[1,len(BASE):]]
                rows.append(dict(id=g.game_id,season=season,week=week,hs=g.home_score,avs=g.away_score,actual=g.total,line=g.total_line,
                                 hf=hf,af=af,hx=hx,ax=ax,base_epa=44+45*(H[0,2]+H[1,2]+A[0,2]+A[1,2])))
            try:
                h=ag.loc[(g.game_id,g.home_team)];a=ag.loc[(g.game_id,g.away_team)]
            except KeyError:continue
            if min(h.plays,a.plays)<30 or min(h.drives,a.drives)<4:continue
            def obs(rec,points):
                return np.r_[points,rec[BASE[1:]+EXTRA].to_numpy(dtype=float)]
            h,a=obs(h,g.home_score),obs(a,g.away_score)
            # Opponent-quality adjustment uses opponent estimates frozen before this game.
            # Keep volume/pace unadjusted: both are already matched in paired feature rows.
            adjust=np.array([1,0,1,1,1,1,0,1,1,1,1,1,0,0,1])
            def process(x,opp):
                if opp is None:return x
                return x-.5*(opp-prior)*adjust
            updates.extend([(g.home_team,(season,np.stack([process(h,A[1] if A is not None else None),process(a,A[0] if A is not None else None)]))),
                            (g.away_team,(season,np.stack([process(a,H[1] if H is not None else None),process(h,H[0] if H is not None else None)])))])
        for t,r in updates:hist[t].append(r)
        league.extend(games.total.tolist())
    return pd.DataFrame(rows)
def fit(f):
    for (s,w),test in f.groupby(['season','week'],sort=True):
        tr=f[(f.season<s)|((f.season==s)&(f.week<w))]
        if len(tr)<250:continue
        y=np.r_[tr.hs,tr.avs]
        for name,h,a,select in [('base','hf','af',None),('drive','hx','ax',None),('finish','hx','ax',list(range(19))+[19+i for i in [1,2,3,4,5,8,10,11,12,13,14,17]])]:
            x=np.vstack([tr[h].tolist(),tr[a].tolist()]).astype(float); ht=np.vstack(test[h].tolist());at=np.vstack(test[a].tolist())
            # Length of baseline = 2*6 + 5 common + rest + home = 19.
            if select is not None:x=x[:,select];ht=ht[:,select];at=at[:,select]
            m=make_pipeline(StandardScaler(),Ridge(alpha=ALPHA));m.fit(x,y)
            f.loc[test.index,name+'_h']=m.predict(ht);f.loc[test.index,name+'_a']=m.predict(at)
            f.loc[test.index,name]=f.loc[test.index,name+'_h']+f.loc[test.index,name+'_a']
    return f.dropna(subset=['base','drive','finish'])
def metric(p,a,line,h=None,aw=None,hs=None,avs=None):
    p,a,line=np.asarray(p),np.asarray(a),np.asarray(line)
    valid=np.isfinite(p)&np.isfinite(a)
    graded=valid&np.isfinite(line)&(a!=line)&(p!=line)
    hits=((p-line)*(a-line)>0)&graded
    out=dict(n=int(valid.sum()),mae=round(float(np.abs(p[valid]-a[valid]).mean()),4),bias=round(float((p[valid]-a[valid]).mean()),4),
             hits=int(hits.sum()),misses=int(graded.sum()-hits.sum()),pushes=int((valid&np.isfinite(line)&(a==line)).sum()),
             no_pick=int((valid&np.isfinite(line)&(a!=line)&(p==line)).sum()))
    if h is not None:out['score_mae']=round(float(np.mean(np.r_[np.abs(h-hs),np.abs(aw-avs)])),4)
    return out
def apply(df,name,weight):
    delta=weight*(df[name]-df.base)
    return metric(df.base+delta,df.actual,df.line,df.base_h+delta/2,df.base_a+delta/2,df.hs,df.avs)
def replay(f):
    tune=f[f.season.isin([2023,2024])]
    base=apply(tune,'base',0)
    grid=[]
    for name in ('finish','drive'):
        for w in WEIGHTS:
            r=apply(tune,name,w);grid.append(dict(model=name,weight=w,**r))
    # Selection exclusively on 2023-24; require at least baseline hit rate
    # and score MAE not worse, choose minimal total MAE then simpler variant.
    allowed=[r for r in grid if r['hits']>=base['hits'] and r['score_mae']<=base['score_mae'] and r['mae']<base['mae']]
    selected=min(allowed,key=lambda r:(r['mae'],-r['hits'],r['weight'],r['model'])) if allowed else dict(model='base',weight=0,**base)
    out=dict(tune_baseline=base,tune_grid=grid,selected=selected,holdout={})
    for y in (2025,2026):
        d=f[f.season==y]
        out['holdout'][str(y)]={'base':apply(d,'base',0),'selected':apply(d,selected['model'],selected['weight']),
            'finish_fixed_half':apply(d,'finish',.5),'drive_fixed_half':apply(d,'drive',.5),'epa_proxy':metric(d.base_epa,d.actual,d.line),'market_reference':metric(d.line,d.actual,d.line)}
    return out
def dt(x):
    try:
        t=pd.Timestamp(x)
        return t if t.tzinfo else None
    except Exception:return None
def official(f,selected):
    l=json.load(open(REPO/'data/game-official-pregame-locks.json'))['records']; r=json.load(open(REPO/'data/game-official-results.json'))['rows']
    finals=defaultdict(list);locks=defaultdict(list)
    for x in l:locks[x['game_id']].append(x)
    for x in r:finals[x['game_id']].append(x)
    records=[]
    for gid,ls in locks.items():
        if len(ls)!=1 or len(finals[gid])!=1:continue
        x,z=ls[0],finals[gid][0]
        if x.get('lock_status')!='official' or x.get('source')!='DraftKings' or z.get('lock_status')!='official':continue
        k,fo,cap,q,seen=[dt(x.get(key)) for key in ('kickoff_utc','forecast_at_utc','captured_at_utc','dk_total_updated_at_utc','dk_total_observed_at_utc')]
        if not all(t is not None and not pd.isna(t) for t in (k,fo,cap,q,seen)) or not (fo<=cap<k and q<=seen<=cap and seen-q<=pd.Timedelta(hours=2)):continue
        if any(x.get(key)!=z.get(key) for key in ('home','away','kickoff_utc','forecast_at_utc','dk_total','dk_at_utc')):continue
        if not all(isinstance(x.get(key),(int,float)) and np.isfinite(x[key]) for key in ('dk_total','projected_total','projected_margin_home')):continue
        if not all(isinstance(z.get(key),(int,float)) and np.isfinite(z[key]) and z[key]>=0 for key in ('home_score','away_score')):continue
        card=x.get('game_ml_card_evidence',{}).get('game_total',{}); m=card.get('selected',{}).get('model'); ml=card.get('predictions',{}).get(m)
        gen,pub=dt(card.get('generated_at_utc')),dt(card.get('published_at_utc'))
        if not(gen is not None and pub is not None and fo<=gen<=pub<=cap and card.get('game_id')==gid and card.get('market')=='game_total' and card.get('player_id')=='GAME' and card.get('source_commit') and dt(card.get('kickoff_utc'))==k and dt(card.get('source_forecast_at_utc'))==fo):ml=None
        records.append(dict(id=gid,regular=x['projected_total'],ml=ml,margin=x['projected_margin_home'],actual=z['home_score']+z['away_score'],line=x['dk_total'],hs=z['home_score'],avs=z['away_score']))
    if not records:return {}
    f2=pd.DataFrame(records).merge(f[['id','base','drive','finish']],on='id',how='inner')
    out={}
    for name in ('regular','ml'):
        d=f2.dropna(subset=[name]);out[name]={'base':metric(d[name],d.actual,d.line)}
        for label,kind,w in [('selected',selected['model'],selected['weight']),('finish_fixed_half','finish',.5),('drive_fixed_half','drive',.5)]:
            pred=d[name]+w*(d[kind]-d.base)
            # Equal scoring adjustments preserve signed margin, winner and ATS, before rounding.
            out[name][label]=metric(pred,d.actual,d.line)
    return out
def main():
    global ROOT,REPO
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir",type=Path,required=True)
    parser.add_argument("--repo",type=Path,default=REPO)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    ROOT,REPO=args.data_dir,args.repo
    s=pd.read_parquet(ROOT/'schedule.parquet');s=s[(s.season.between(2018,2026))&(s.game_type=='REG')&s.home_score.notna()&s.away_score.notna()].copy()
    all_ag=[]
    for y in range(2018,2027):
        p=pd.read_parquet(ROOT/f'pbp-{y}.parquet',columns=COLS)
        ag=aggregate(p,set(s[s.season==y].game_id));print(y,len(ag),flush=True);all_ag.append(ag)
    ag=pd.concat(all_ag);f=fit(build(s,ag));o=replay(f);o['official']=official(f,o['selected'])
    args.output.write_text(json.dumps(o,indent=2)+'\n')
    print(json.dumps({k:v for k,v in o.items() if k!='tune_grid'},indent=2),flush=True)
if __name__=='__main__':main()
