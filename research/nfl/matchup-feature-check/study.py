import os
from pathlib import Path
import pandas as pd, numpy as np, json
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge
from scipy.stats import binomtest
D=Path(os.environ["NFL_MATCHUP_INPUT_DIR"])
years=range(2022,2027)
S=pd.read_csv(D/'games.csv',low_memory=False)
S=S[S.season.isin(years)&S.game_type.eq('REG')].dropna(subset=['home_score','away_score','gametime']).copy()
S['tip']=pd.to_datetime(S.gameday+' '+S.gametime).dt.tz_localize('America/New_York',ambiguous='raise').dt.tz_convert('UTC')
meta=S.set_index('game_id')
T={}
OL={}
for y in years:
 p=pd.read_csv(D/f'pbp{y}.gz',usecols=['game_id','posteam','defteam','qb_dropback','sack','play_type','epa','success'],low_memory=False)
 p=p[p.game_id.isin(meta.index)&p.posteam.notna()&p.defteam.notna()]
 for (gid,off),g in p.groupby(['game_id','posteam']):
  v=g[g.play_type.isin(['run','pass']) & g.epa.notna()]
  d=g[g.qb_dropback.eq(1)&g.sack.notna()]
  if len(d)<10 or len(v)<25: continue
  T[(gid,off)]=np.array([len(v),v.epa.mean(),v.success.mean(),len(d),d.sack.mean(),d.epa.mean(),g.defteam.iloc[0]],dtype=object)
 q=pd.read_csv(D/f'snaps{y}.csv',usecols=['game_id','pfr_player_id','position','team','offense_snaps','offense_pct'])
 q=q[q.position.isin(['T','G','C','OL','LT','LG','RG','RT','OT','OG']) & q.offense_pct.gt(0) & q.game_id.isin(meta.index)]
 for k,g in q.groupby(['game_id','team']):
  u=g.drop_duplicates('pfr_player_id',keep=False)
  if not 4.65<=u.offense_pct.sum()<=5.5: continue
  OL[k]={r.pfr_player_id:r.offense_pct for r in u.itertuples()}
H={}
for r in S.itertuples():
 for team,opp,pf,pa in [(r.home_team,r.away_team,r.home_score,r.away_score),(r.away_team,r.home_team,r.away_score,r.home_score)]:
  atk=T.get((r.game_id,team)); defs=T.get((r.game_id,opp)); ol=OL.get((r.game_id,team))
  if atk is None or defs is None: continue
  H.setdefault((r.season,team),[]).append((r.week,r.tip,r.game_id,np.array([pf,pa,*atk[:6],*defs[:6]],dtype=float),ol))
def features(r,t):
 h=sorted((v for v in H[(r.season,t)] if v[0]<r.week and v[1]+pd.Timedelta(hours=36)<r.tip), key=lambda v:v[1])[-6:]
 if len(h)<4 or any(v[4] is None for v in h):return
 latest=h[-1][4]; prev=h[:-1]
 players={p for v in prev for p in v[4]}
 prior={p:np.average([v[4].get(p,0) for v in prev],weights=np.arange(1,len(prev)+1)) for p in players}
 top=sorted(prior,key=lambda p:(-prior[p],p))[:5]
 missing=sum(max(0,prior[p]-latest.get(p,0)) for p in top)
 absent=sum(prior[p] for p in top if latest.get(p,0)<.2)
 bulk=np.mean([v[3] for v in h[-5:]],axis=0)
 return bulk,missing,absent
R=[]
for r in S.itertuples():
 if r.week<5:continue
 a=features(r,r.away_team); h=features(r,r.home_team)
 ta=T.get((r.game_id,r.away_team)); th=T.get((r.game_id,r.home_team))
 if not a or not h or ta is None or th is None:continue
 for side,x,o,obs,score,rest,orest in [(1,h,a,th,r.home_score,r.home_rest,r.away_rest),(0,a,h,ta,r.away_score,r.away_rest,r.home_rest)]:
  core=[side,rest,orest,*x[0],*o[0]]
  ext=[x[1],x[2], x[1]*o[0][12], x[2]*o[0][12]] # o[0][12] is opponent defensive sack rate
  R.append(dict(id=r.game_id,year=r.season,side=side,base=core,candidate=core+ext,score=score,sacks=obs[4]*obs[3],absent=x[2]))
print('coverage',len(R),pd.Series([r['year'] for r in R]).value_counts().to_dict(),flush=True)
def report(a,b,y):
 a=np.array(a);b=np.array(b);y=np.array(y)
 ar=abs(a-y);br=abs(b-y)
 w=(br<ar-1e-9).sum(); l=(ar<br-1e-9).sum()
 return dict(n=len(y),base=round(ar.mean(),4),cand=round(br.mean(),4),bias0=round((a-y).mean(),4),bias1=round((b-y).mean(),4),closer=f'{w}/{l}',sign_p=round(binomtest(w,w+l).pvalue,3))
L=json.load(open('data/game-official-pregame-locks.json'))['records']
official={x['game_id']:x for x in L if x.get('source')=='DraftKings' and x.get('captured_at_utc','')<x.get('kickoff_utc','') and x.get('forecast_at_utc','')<=x.get('captured_at_utc','')}
def hits(m,b): return [int((m*b>0).sum()),int((m*b<0).sum()),int((b==0).sum())]
for y in [2024,2025,2026]:
 tr=[r for r in R if r['year']<y]; te=[r for r in R if r['year']==y]
 print(y,'train',len(tr),'test',len(te))
 pred={}
 for k in ['sacks','score']:
  yy=[r[k] for r in te]; pp=[]
  for feat in ['base','candidate']:
   model=make_pipeline(StandardScaler(),Ridge(alpha=25)).fit([r[feat] for r in tr],[r[k] for r in tr])
   pp.append(model.predict([r[feat] for r in te]))
  print(k,report(*pp,yy))
  if k=='score': pred=pp
  sel=[i for i,r in enumerate(te) if r['absent']>=0.65]
  if len(sel)>20: print(k,'high_turnover',report(*(np.array(v)[sel] for v in [*pp,yy])))
 frame=pd.DataFrame([dict(id=r['id'],side=r['side'],obs=r['score'],base=p,cand=q) for r,p,q in zip(te,*pred)]).pivot(index='id',columns='side')
 def sums(m):return np.array(frame[m][1]+frame[m][0])
 def margin(m):return np.array(frame[m][1]-frame[m][0])
 print('total',report(sums('base'),sums('cand'),sums('obs')))
 print('margin',report(margin('base'),margin('cand'),margin('obs')))
 print('win',hits(margin('base'),margin('obs')),hits(margin('cand'),margin('obs')))
 if y!=2026:continue
 mask=frame.index.isin(official.keys()); locks=[official[i] for i in frame.index[mask]]
 dm=(margin('cand')-margin('base'))[mask]; dt=(sums('cand')-sums('base'))[mask]
 print('frozen',len(locks))
 for label,d,s,col,v,df in [('margin',dm,margin('obs')[mask],'projected_margin_home','dk_home_spread',1),('total',dt,sums('obs')[mask],'projected_total','dk_total',-1)]:
  p=np.array([g[col] for g in locks]); q=p+d
  line=np.array([np.nan if g.get(v) is None else g[v]*df for g in locks]); ok=np.isfinite(line)
  print('frozen',label,report(p,q,s),'DK',hits((p+line)[ok],(s+line)[ok]),hits((q+line)[ok],(s+line)[ok]))
  if label=='margin': print('frozen winner',hits(p,s),hits(q,s))
