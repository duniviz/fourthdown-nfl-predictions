"""Exact past-week volume/efficiency baseline family + learned venue residuals.
Raw complete-game rows only; no target stats used in forecast inputs.
Roof physics known: dome/outdoors/retractable; realized open/closed excluded for target.
"""
import pandas as pd,numpy as np,math,json,time,os
from pathlib import Path
from collections import defaultdict
P=Path(os.environ['FD_CONTEXT_WORKDIR'])
END=int(os.environ['FD_CONTEXT_END'])
ASOF=os.environ['FD_CONTEXT_ASOF']
S=pd.read_parquet(P/'schedule.parquet')
S=S[(S.game_type=='REG')&S.home_score.notna()&S.away_score.notna()&(S.gameday<ASOF)].copy()
S['venue_roof']=S.roof.map({'dome':'indoor','outdoors':'outdoor','closed':'retractable','open':'retractable'}).fillna('unknown')
S['venue_surface']=S.surface.map({'grass':'grass','dessograss':'hybrid','a_turf':'turf','astroplay':'turf','astroturf':'turf','fieldturf':'turf','matrixturf':'turf','sportturf':'turf'}).fillna('unknown')
S=S.set_index('game_id')
metrics=['passing_yards','attempts','completions','passing_tds','interceptions','rushing_yards','carries','rushing_tds','receiving_yards','receptions','receiving_tds','anytime_td']
volidx=np.array([0,0,0,0,0,1,1,1,2,2,2,3])
prior=np.array([6.6,1.,.63,.043,.022,4.1,1.,.030,7.,.64,.045,.045])
priorops=np.array([70,70,70,100,100,35,35,80,25,25,60,60])
scale=np.array([65,8,6,1.2,0.8,30,6,.65,25,2.5,.6,.5])
roles=['QB','RB','WR','TE','FB']
volnames=['attempts','carries','targets']
fields=metrics[:-1]
# keyed cumulative residuals of prior forecasts, updated only after whole week
# prior records are within-player and across seasons, but decay by last 40 eligible appearances
prev=defaultdict(list)
out=[]
for season in range(2016,END+1):
 f=P/f'player-{season}.parquet'
 if not f.exists():raise RuntimeError(f)
 p=pd.read_parquet(f)
 p=p[p.game_id.isin(S.index)&p.season_type.astype(str).isin(['REG','2'])&p.player_id.notna()&p.team.notna()].copy()
 # exact unique player-game-team; duplicate rows rejected
 p=p.drop_duplicates(['game_id','player_id','team'],keep=False)
 p[fields+['targets']]=p[fields+['targets']].fillna(0).clip(lower=0)
 hist=defaultdict(list);teamvol=defaultdict(list);defhist=defaultdict(list)
 for week,weekdf in p.groupby('week',sort=True):
  records=[]
  for r in weekdf.to_dict('records'):
   g=S.loc[r['game_id']]
   roof=g.venue_roof; turf=g.venue_surface
   y=np.array([r[k] for k in fields]+[int(r['rushing_tds']+r['receiving_tds']>0)],float)
   v0=np.array([r[k] for k in volnames],float);v=np.r_[v0,v0[1]+v0[2]]
   records.append((r,y,v,roof,turf,int(r['team']==g.home_team)))
  # compute baseline forecasts and allocations only from past rows
  predinfo={}
  eligiblevol=defaultdict(lambda:np.zeros(4))
  for (team,pid),h in hist.items():
   if len(h)<3 or week-h[-1][0]>2:continue
   Y=np.stack([z[1] for z in h]);V=np.stack([z[2] for z in h])
   n=min(8,len(h)); w=.88**np.arange(n-1,-1,-1)
   expected=.65*(w@V[-n:]/w.sum())+.35*V.mean(axis=0)
   rate=(w@Y[-n:]+prior*priorops)/((w@V[-n:])[volidx]+priorops)
   base=.8*(expected[volidx]*rate)+.2*Y.mean(axis=0)
   v5=V[-5:]; allocation=.7*v5[-3:].mean(axis=0)+.3*v5.mean(axis=0)
   eligiblevol[team]+=allocation
   predinfo[(team,pid)]=(base,expected,allocation,len(h),V[-5:].mean(axis=0),Y[-5:].mean(axis=0))
  # context aggregates
  defavg={t:np.mean(rows,axis=0) for t,rows in defhist.items() if rows}
  league=np.mean(list(defavg.values()),axis=0) if defavg else np.ones(len(metrics))
  targets={t:.65*np.mean(rows[-4:],axis=0)+.35*np.mean(rows,axis=0) for t,rows in teamvol.items() if rows}
  updates=[]
  for r,y,v,roof,turf,home in records:
   team,pid,opp=r['team'],r['player_id'],r['opponent_team']
   info=predinfo.get((team,pid))
   if info is None:continue
   base,expected,allocation,n,rv,ry=info
   if team not in targets:continue
   alloc=targets[team]*allocation/np.maximum(.1,eligiblevol[team])
   adjvol=.75*alloc+.25*expected
   ratio=defavg.get(opp,league)/np.maximum(1,league)
   dN=len(defhist.get(opp,[]))
   oppadj=1+np.clip((ratio-1)*.30*dN/(dN+6),-.1,.1)
   pred=base*(adjvol[volidx]/np.maximum(.1,expected[volidx]))*oppadj
   # anytime TD is probability proxy derived from expected rushing + receiving TDs
   pred[-1]=1-np.exp(-max(0,pred[7]+pred[10]))
   pos=str(r.get('position','OTHER')).upper()
   if pos not in roles:pos='OTHER'
   for m,metric in enumerate(metrics):
    # only prior involvement, not target game touches; all eligible players incl. low-volume.
    vi=volidx[m]
    if rv[vi]<.5:continue
    # Avoid predicting yard/volume for a player with no historical attempts/targets.
    # Role-cohort flag allows meaningful primary-volume evaluation.
    main=int(rv[vi]>=[10,3,2,2][vi])
    old=prev[(pid,m)][-40:]
    def shr(group):
     if not group:return 0.
     return sum(z[0] for z in group)/(len(group)+10)
    overall=shr(old)
    rp=[z for z in old if roof!='unknown' and z[1]==roof]
    sp=[z for z in old if turf!='unknown' and z[2]==turf]
    # difference from historical general residual; min 1 obs and stronger shrinkage on sparse splits
    rf=(sum(z[0]-overall for z in rp)/(len(rp)+12)) if rp else 0.
    sf=(sum(z[0]-overall for z in sp)/(len(sp)+12)) if sp else 0.
    both=[z for z in old if roof!='unknown' and turf!='unknown' and z[1]==roof and z[2]==turf]
    bf=sum(z[0]-overall for z in both)/(len(both)+16) if both else 0.
    error=(y[m]-pred[m])/scale[m]
    out.append((season,int(week),r['game_id'],pid,pos,team,opp,metric,float(y[m]),float(pred[m]),float(rv[vi]),float(ry[m]),n,home,float(ratio[m]),overall,roof,turf,rf,sf,bf,len(rp),len(sp),main))
    updates.append(((pid,m),(float(np.clip(error,-4,4)),roof,turf)))
  for k,z in updates:prev[k].append(z)
  tw=defaultdict(lambda:np.zeros(4));dw=defaultdict(lambda:np.zeros(len(metrics)))
  for r,y,v,roof,turf,home in records:
   hist[(r['team'],r['player_id'])].append((int(week),y,v))
   tw[r['team']]+=v
   dw[r['opponent_team']]+=y
  for t,v in tw.items():teamvol[t].append(v)
  for t,y in dw.items():defhist[t].append(y)
 print('replayed',season,'rows',len(out),flush=True)
cols=['season','week','game_id','player_id','position','team','opponent','market','actual','core','recent_volume','recent_output','prior_games','home','opponent_ratio','prior_error','roof','surface','roof_delta','surface_delta','both_delta','n_roof','n_surface','role_primary']
p=pd.DataFrame(out,columns=cols)
p.to_parquet(P/'replay.parquet',index=False)
print('ROWS',len(p),'PLAYERS',p.player_id.nunique(),'GAMES',p.game_id.nunique(),'markets',p.market.value_counts().to_dict(),flush=True)
