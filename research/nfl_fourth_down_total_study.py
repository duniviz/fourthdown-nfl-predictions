"""Research-only fourth-down propensity, conversion and totals study.
Usage: python research/nfl_fourth_down_total_study.py DATA_DIR [LOCK_FILE]
DATA_DIR contains nflverse schedule.parquet. Downloads public annual PBP parquet
files 2016–26 in memory. No writes. Requires pandas, pyarrow, numpy, scikit-learn.
No nfl4th predictions are claimed: this study independently estimates actual
decision propensity and conversion using prior-season situational models.
"""
import sys,json,io,urllib.request,concurrent.futures,math
from pathlib import Path
from collections import defaultdict
import pandas as pd,numpy as np
import pyarrow.parquet as pq
from sklearn.linear_model import LogisticRegression,Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
P=Path(sys.argv[1] if len(sys.argv)>1 else '/tmp/team-player-data')
LOCK=Path(sys.argv[2] if len(sys.argv)>2 else 'data/game-official-pregame-locks.json')
S=pd.read_parquet(P/'schedule.parquet')
S=S[(S.game_type=='REG')&(S.season>=2016)&S.home_score.notna()&S.away_score.notna()&(S.gameday<'2026-12-27')].copy()
S['kick']=pd.to_datetime(S.gameday.astype(str)+' '+S.gametime.astype(str),errors='coerce',format='mixed').dt.tz_localize('America/New_York',ambiguous='NaT',nonexistent='NaT').dt.tz_convert('UTC')
S=S.drop_duplicates('game_id',keep=False).set_index('game_id')
cols=['game_id','posteam','defteam','play_type','down','ydstogo','yardline_100','game_seconds_remaining','half_seconds_remaining','score_differential','qtr','fourth_down_converted','fourth_down_failed','epa','yards_gained','fixed_drive','fixed_drive_result','play_id']
def load(y):
    u=f'https://github.com/nflverse/nflverse-data/releases/download/pbp/play_by_play_{y}.parquet'
    for i in range(3):
        try:
            b=urllib.request.urlopen(u,timeout=60).read();d=pd.read_parquet(io.BytesIO(b),columns=cols);break
        except Exception:
            if i==2:raise
    d=d[d.game_id.isin(S.index)&d.posteam.notna()&d.defteam.notna()&(d.qtr<=4)&d.play_type.isin(['pass','run','punt','field_goal'])].copy()
    d['season']=y
    # Scrimmage and fourth-down choices; no nullified plays (play_type no_play excluded).
    scr=d[d.play_type.isin(['pass','run'])].copy()
    # Basic historical control: metrics from actual prior games, not target week.
    scr['success']=(scr.epa>0).astype(float);scr['redzone']=(scr.yardline_100<=20).astype(float)
    a=scr.groupby(['game_id','posteam']).agg(plays=('play_id','size'),epa=('epa','mean'),yp=('yards_gained','mean'),success=('success','mean'),redzone=('redzone','sum'),drives=('fixed_drive','nunique')).reset_index()
    f=d[(d.down==4)&d[['ydstogo','yardline_100','game_seconds_remaining','score_differential']].notna().all(axis=1)].copy()
    f['go']=f.play_type.isin(['run','pass']).astype(int)
    # conversion flags are sourced only, not inferred from missing values
    f['conv']=np.where(f.go.eq(1)&f.fourth_down_converted.eq(1),1,np.where(f.go.eq(1)&f.fourth_down_failed.eq(1),0,np.nan))
    print('loaded',y,len(d),len(f),flush=True)
    return a,f
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex: ds=list(ex.map(load,range(2016,2027)))
A=pd.concat([a for a,f in ds],ignore_index=True).set_index(['game_id','posteam'])
F=pd.concat([f for a,f in ds],ignore_index=True)
def features(f):
    yd=f.ydstogo.clip(0,30);yl=f.yardline_100.clip(0,100);gs=f.game_seconds_remaining.clip(0,3600);diff=f.score_differential.clip(-35,35);hs=f.half_seconds_remaining.clip(0,1800)
    return np.column_stack([yd,np.log1p(yd),yl,yl**2/100,gs/60,diff,hs/60,(gs<300)*diff,(gs<900)*diff,(yd<=1),((yl<=35)&(yl>=15)),(yl>=60),(gs<=180),(gs<=60),f.qtr])
F['expgo']=np.nan;F['expconv']=np.nan
for year in range(2017,2027):
    tr=F[(F.season<year)&(F.season>=year-5)];te=F[F.season==year]
    fit=lambda t,y:make_pipeline(StandardScaler(),LogisticRegression(C=.4,max_iter=1000)).fit(features(t),t[y])
    go=fit(tr,'go');conv=fit(tr[tr.conv.notna()],'conv')
    F.loc[te.index,'expgo']=go.predict_proba(features(te))[:,1]
    F.loc[te.index,'expconv']=conv.predict_proba(features(te))[:,1]
Q=F[F.expgo.notna()].copy()
Q['goresid']=Q.go-Q.expgo
Q['convresid']=Q.conv-Q.expconv
Q['attempt']=Q.conv.notna().astype(int)
Q['conv_counts']=Q.conv.fillna(0)
Q['go_epa']=np.where(Q.go==1,Q.epa,0)
# Unique prior drives with a successful fourth-down conversion; points proxy uses
# touchdown/field goal endpoint only, cannot be interpreted as causal added points.
R=Q[Q.conv.eq(1)].drop_duplicates(['game_id','posteam','fixed_drive']).copy()
R['drive_score']=R.fixed_drive_result.astype(str).str.lower().map(lambda x:7 if x=='touchdown' else (3 if x=='field goal' else 0))
DR=R.groupby(['game_id','posteam']).agg(converted_drives=('fixed_drive','size'),converted_drive_pts=('drive_score','sum'))
G=Q.groupby(['game_id','posteam']).agg(opps=('go','size'),go=('go','sum'),goresid=('goresid','sum'),attempt=('attempt','sum'),conv=('conv_counts','sum'),convresid=('convresid','sum'),epa=('go_epa','sum')).join(DR,how='left').fillna(0)
print('fourth downs',len(Q),'attempt outcomes',int(Q.attempt.sum()),'successful conversion drives',len(R),'endpoints',R.fixed_drive_result.value_counts().head(10).to_dict(),flush=True)
# Build features from only earlier completed weeks in same season.
rows=[]
for year in range(2017,2027):
    H=defaultdict(list);D=defaultdict(list)
    def avg(h):
        a=np.array(h,float);return .65*a[-4:].mean(0)+.35*a.mean(0)
    def fourth(h):
        a=np.array(h,float);v=.65*a[-4:].mean(0)+.35*a.mean(0)
        # shrunk actual vs expected rates, volume, success, points per game.
        n=min(len(h),8);a0=v[0];z=v[3]
        return np.array([a0,v[1],v[2]*n/(a0*n+16),v[4]*n/(z*n+12),v[5]*n/(z*n+12),v[6],v[7],v[8]])
    for week,games in S[S.season==year].groupby('week',sort=True):
        updates=[]
        for gid,g in games.iterrows():
            for home in [True,False]:
                t=g.home_team if home else g.away_team;o=g.away_team if home else g.home_team
                if (gid,t) not in A.index or (gid,o) not in A.index:continue
                # Zero actual fourth downs is distinct from missing game data. PBP team has been verified above.
                v=G.loc[(gid,t)].to_numpy(float) if (gid,t) in G.index else np.zeros(9)
                ov=G.loc[(gid,o)].to_numpy(float) if (gid,o) in G.index else np.zeros(9)
                p=float(g.home_score if home else g.away_score);op=float(g.away_score if home else g.home_score)
                a=np.r_[A.loc[(gid,t)].to_numpy(float),p];b=np.r_[A.loc[(gid,o)].to_numpy(float),op]
                updates.append((t,np.r_[a,v],np.r_[b,ov]))
                if min(len(H[t]),len(H[o]),len(D[t]),len(D[o]))<3:continue
                hs=[H[t],D[o],H[o],D[t]]
                ag=[avg(h)[:7] for h in hs]
                xs=[ag[0][-1],ag[1][-1],ag[2][-1],ag[3][-1],float(home)]
                rich=np.r_[xs,*ag]
                f=[fourth(np.array(h)[:,7:]) for h in hs]
                full=np.r_[rich,*f]
                rows.append(dict(season=year,week=int(week),gid=gid,home=home,y=p,x=xs,rich=rich,full=full,total=g.total_line,spread=g.spread_line))
        for t,a,b in updates:H[t].append(a);D[t].append(b)
T=pd.DataFrame(rows)
print('team sample',len(T),flush=True)
res=[]
for year in range(2023,2027):
    tr=T[T.season<year];te=T[T.season==year].copy()
    for col in ['x','rich','full']:
        X=lambda d:np.nan_to_num(np.stack(d[col]),nan=0,posinf=0,neginf=0)
        m=make_pipeline(StandardScaler(),Ridge(alpha=90)).fit(X(tr),tr.y)
        te[col+'_p']=m.predict(X(te))
    res.append(te)
M=pd.concat(res)
H=M[M.home].set_index('gid');A0=M[~M.home].set_index('gid');idx=H.index.intersection(A0.index);H=H.loc[idx];A0=A0.loc[idx]
J=pd.DataFrame(dict(season=H.season,week=H.week,actual=H.y+A0.y,total=H.total,margin=H.y-A0.y,spread=H.spread))
for k in ['x','rich','full']:J[k]=H[k+'_p']+A0[k+'_p']
J['market']=J.total
for w in [.25,.5,.75,1.]:J[str(w)]=J.rich+w*(J.full-J.rich)
def metrics(j,k,base='rich'):
    v=j[k];a=j.actual;q=j.total;s=np.sign(v-q);ac=np.sign(a-q);sb=np.sign(j[base]-q)
    ok=q.notna()&(ac!=0);valid=ok&(s!=0);pair=valid&(sb!=0)
    h=(s==ac);b=(sb==ac)
    return dict(n=len(j),mae=float(abs(v-a).mean()),hits=int((h&valid).sum()),decided=int(valid.sum()),eligible=int(ok.sum()),paired=int(pair.sum()),base_hits=int((b&pair).sum()),paired_hits=int((h&pair).sum()),loss_to_win=int((~b&h&pair).sum()),win_to_loss=int((b&~h&pair).sum()))
keys=['x','rich','full','0.25','0.5','0.75','1.0','market']
report={name:{k:metrics(j,k) for k in keys} for name,j in [('tune',J[J.season==2023]),('holdout',J[J.season>=2024])]+[(str(y),J[J.season==y]) for y in range(2024,2027)]}
# Frozen official score totals and original verified line timestamp, apply incremental total only.
def dt(x):
    try:return pd.Timestamp(x).tz_convert('UTC')
    except:return pd.NaT
canon=lambda t:{'JAC':'JAX','LAR':'LA','WSH':'WAS'}.get(t,t)
locked=[]
for r in json.load(open(LOCK))['records']:
    gid=r['game_id']
    if gid not in J.index or r['lock_status']!='official':continue
    g=S.loc[gid];fo=dt(r.get('forecast_at_utc'));cap=dt(r.get('captured_at_utc'));obs=dt(r.get('dk_total_observed_at_utc'));q=r.get('dk_total')
    if dt(r.get('kickoff_utc'))!=g.kick or not (fo<=cap<g.kick and obs<=cap) or not isinstance(q,(int,float)) or not math.isfinite(q):continue
    if canon(r['home'])!=canon(g.home_team) or canon(r['away'])!=canon(g.away_team):continue
    z=J.loc[gid].to_dict();z['gid']=gid;z['total']=q;z['regular']=r.get('projected_total')
    if not isinstance(z['regular'],(float,int)) or not math.isfinite(z['regular']):continue
    e=(r.get('game_ml_card_evidence',{}).get('game_total',{}) or {});m=(e.get('selected') or {}).get('model');v=(e.get('predictions') or {}).get(m)
    if (e.get('game_id')==gid and e.get('player_id')=='GAME' and e.get('market')=='game_total' and e.get('source_commit') and dt(e.get('kickoff_utc'))==g.kick and dt(e.get('source_forecast_at_utc'))==fo and fo<=dt(e.get('generated_at_utc'))<=dt(e.get('published_at_utc'))<=cap and isinstance(v,(int,float)) and math.isfinite(v)):z['ml']=v
    locked.append(z)
L=pd.DataFrame(locked)
report['locked']={}
for k in ['regular','ml']:
    l=L[L[k].notna()].copy()
    for w in [.25,.5,.75,1.]:l[str(w)]=l[k]+w*(l.full-l.rich)
    report['locked'][k]={m:metrics(l,m,k) for m in [k,'0.25','0.5','0.75','1.0']}
print('RESULT',json.dumps(report),flush=True)
