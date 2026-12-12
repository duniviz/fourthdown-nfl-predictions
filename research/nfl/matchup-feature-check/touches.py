import os
from pathlib import Path
import pandas as pd, numpy as np
from collections import defaultdict
D=Path(os.environ["NFL_MATCHUP_INPUT_DIR"])
sched=pd.read_csv(D/'games.csv',usecols=['season','game_type','week','gameday','gametime','home_team','away_team','game_id','home_score'])
sched=sched[sched.season.between(2022,2026)&sched.game_type.eq('REG')&sched.home_score.notna()].copy()
sched['tip']=pd.to_datetime(sched.gameday+' '+sched.gametime).dt.tz_localize('America/New_York').dt.tz_convert('UTC')
cols=['game_id','posteam','receiver_player_id','rusher_player_id','air_yards','yardline_100','qb_scramble','qb_kneel','two_point_attempt','play_type']
for y in range(2022,2027):
 g=sched[sched.season.eq(y)]
 p=pd.read_csv(D/f'pbp{y}.gz',usecols=cols,low_memory=False)
 x=p[p.game_id.isin(g.game_id)&p.two_point_attempt.ne(1)].copy()
 x['player']=x.receiver_player_id.where(x.play_type.eq('pass')&x.air_yards.notna(),x.rusher_player_id.where(x.play_type.eq('run')&x.qb_scramble.ne(1)&x.qb_kneel.ne(1)))
 x['role']=np.where(x.play_type.eq('pass'),np.where(x.air_yards>=15,'deep','short'),np.where(x.yardline_100<=5,'goal','carry'))
 e=x[x.player.notna()].groupby(['game_id','posteam','player','role']).size()
 A=defaultdict(dict)
 for (gid,team,pid,role),cnt in e.items():
  A[(gid,team)].setdefault(pid,np.zeros(4))[('short','deep','carry','goal').index(role)]=cnt
 hist=defaultdict(list)
 stats=[0]*9
 role_err=defaultdict(list)
 for r in g.sort_values('tip').itertuples():
  for team in [r.away_team,r.home_team]:
   current=A[(r.game_id,team)]
   past=[a for w,ts,a in hist[team] if (w<r.week and ts+pd.Timedelta(hours=36)<r.tip)][-6:]
   hist[team].append((r.week,r.tip,current))
   if len(past)<5 or not current or any(not a for a in past):continue
   estimate={pid:sum(h.get(pid,np.zeros(4)) for h in past)/len(past) for h in past for pid in h}
   # Candidate triggers only if a high-volume player missed the latest game entirely;
   # does not know whether he comes back for the target game.
   lost=[pid for pid,v in estimate.items() if v.sum()>=8 and pid not in past[-1]]
   if len(lost)!=1:continue
   leader=lost[0]; stats[0]+=1;stats[1]+=leader in current
   eligible=list(estimate)
   others=[pid for pid in eligible if pid!=leader and pid in past[-1]]
   if not others:continue
   base=np.array([estimate[pid] for pid in eligible])
   actual=np.array([current.get(pid,np.zeros(4)) for pid in eligible])
   w=base[[eligible.index(i) for i in others]].copy()
   for j in range(4):
    q=w[:,j]
    if q.sum()>0:
     q=q/q.sum(); delta=base[eligible.index(leader),j]*.5
     base0=base[:,j].copy(); cand=base0.copy();cand[[eligible.index(i) for i in others]]+=delta*q;cand[eligible.index(leader)]-=delta
     for ix in [eligible.index(i) for i in others]:
      role_err[('short','deep','carry','goal')[j]].append((abs(base0[ix]-actual[ix,j]),abs(cand[ix]-actual[ix,j])))
   stats[2]+=1
 print(y,'triggers / leader reappeared / usable',*stats[:3],{role:(len(a),tuple(np.round(np.mean(a,axis=0),4))) for role,a in role_err.items()},flush=True)
