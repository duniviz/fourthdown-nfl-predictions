"""Winner-only overtime calibration test; no published data is changed.
Usage: python research/nfl_winner_overtime_study.py /path/to/nflverse/games.csv
The score centers in the broad sample are a chronological proxy, not frozen forecasts.
Source: https://github.com/nflverse/nfldata/blob/master/data/games.csv
"""
import sys
import csv, json, numpy as np, itertools, collections, hashlib
from datetime import datetime
from pathlib import Path
R=list(csv.DictReader(open(sys.argv[1])))
R=[r for r in R if r['game_type']=='REG' and 2017<=int(r['season'])<=2026 and r['home_score'] and r['away_score'] and r['gameday']<='2026-12-26']
R.sort(key=lambda r:(int(r['season']),int(r['week']),r['game_id']))
byid={r['game_id']:r for r in R}
# Chronological broad proxy: 8 most recent games, league-strength shrinkage.
# Same simulation distribution, but reconstructed centers are not production forecasts.
hist=collections.defaultdict(list); broad=[]
for (season,week),rr in itertools.groupby(R,key=lambda r:(int(r['season']),int(r['week']))):
 rr=list(rr)
 for r in rr:
  def mean(t,i):
   x=hist[t][-8:]
   return (sum(v[i] for v in x)+4*22.5)/(len(x)+4)
  h,a=r['home_team'],r['away_team']
  hs=(mean(h,0)+mean(a,1))/2+1.0;as_=(mean(a,0)+mean(h,1))/2-1.0
  rng=np.random.default_rng(int(hashlib.sha256(r['game_id'].encode()).hexdigest()[:16],16))
  pace=rng.normal(0,3,10000); dg=np.maximum(0,np.rint(rng.normal(hs+pace,10)))-np.maximum(0,np.rint(rng.normal(as_+pace,10)))
  p=np.array([(dg>0).mean(),(dg<0).mean(),(dg==0).mean()])
  y=0 if float(r['home_score'])>float(r['away_score']) else 1 if float(r['home_score'])<float(r['away_score']) else 2
  broad.append((season,week,p,y))
 for r in rr:
  h,a=r['home_team'],r['away_team'];hs,as_=float(r['home_score']),float(r['away_score']);hist[h].append((hs,as_));hist[a].append((as_,hs))
train=[x for x in broad if x[0]<=2023]
rate=sum(y==2 for _,_,p,y in train)/sum(p[2] for _,_,p,y in train)
factor=round(rate,2)
print('TRAIN',len(train), 'actual',sum(y==2 for _,_,p,y in train), 'raw tie',np.mean([p[2] for _,_,p,y in train]),'factor',factor)
def adjust(p):
 t=p[2]*factor
 return np.array([p[0]/(p[0]+p[1])*(1-t), p[1]/(p[0]+p[1])*(1-t),t])
def eval(v):
 A=np.array([p for _,_,p,y in v]);Y=np.eye(3)[[y for _,_,p,y in v]];B=np.array([adjust(p) for p in A]); diff=((B-Y)**2-(A-Y)**2).sum(axis=1)
 return dict(n=len(v),actual_ties=int(Y[:,2].sum()),raw_tie=float(A[:,2].mean()),adjusted_tie=float(B[:,2].mean()),raw_brier=float(np.mean(((A-Y)**2).sum(axis=1))),adjusted_brier=float(np.mean(((B-Y)**2).sum(axis=1))),raw_tie_brier=float(np.mean((A[:,2]-Y[:,2])**2)),adjusted_tie_brier=float(np.mean((B[:,2]-Y[:,2])**2)),winner_hits_raw=int(np.sum(np.argmax(A[:,:2],axis=1)==np.argmax(Y,axis=1))),winner_hits_adj=int(np.sum(np.argmax(B[:,:2],axis=1)==np.argmax(Y,axis=1))))
hold=[x for x in broad if x[0]>=2024]
print('HOLD',eval(hold))
for yr in (2024,2025,2026):print(yr,eval([x for x in hold if x[0]==yr]))
def stamp(s):return datetime.fromisoformat(s.replace('Z','+00:00'))
locks=json.load(open('data/game-official-pregame-locks.json'))['records']
archive=collections.defaultdict(list)
for r in locks:
 ev=r.get('pregame_simulation') or {};g=byid.get(r['game_id'])
 if not g or r['lock_status']!='official' or ev.get('method')!='nfl-matchup-panel-v1' or ev.get('draws')!=10000:continue
 if not (stamp(ev['forecast_at'])==stamp(r['forecast_at_utc'])<=stamp(ev['regular_simulated_at'])<=stamp(ev['saved_at'])<stamp(r['kickoff_utc']) and stamp(r['captured_at_utc'])<=stamp(ev['saved_at'])):continue
 if r['home']!=g['home_team'] or r['away']!=g['away_team']:continue
 y=0 if float(g['home_score'])>float(g['away_score']) else 1 if float(g['home_score'])<float(g['away_score']) else 2
 for model in ['regular','ml']:
  c=ev.get('models',{}).get(model,{}).get('winner')
  if not c or sum(c.values())!=10000:continue
  if model=='ml':
   if not all(ev.get('ml_inputs',{}).get(k,{}).get('source_commit')==r.get('game_ml_card_evidence',{}).get(k,{}).get('source_commit') and ev['ml_inputs'][k]['model']==r['game_ml_card_evidence'][k]['selected']['model'] and ev['ml_inputs'][k]['candidate']==r['game_ml_card_evidence'][k]['predictions'][ev['ml_inputs'][k]['model']] for k in ('game_margin_home','game_total')):continue
  p=np.array([c[k]/10000 for k in ('home','away','push')]);archive[model].append((2026,int(r['week']),p,y))
for m,v in archive.items():print(m,eval(v))
