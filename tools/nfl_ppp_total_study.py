"""Research-only PPP replay; no production or archive writes."""
import pandas as pd,numpy as np
from pathlib import Path
from collections import defaultdict
import json,argparse
a=argparse.ArgumentParser();a.add_argument("--data-dir",type=Path,required=True,help="nflverse schedule.parquet and pbp-YYYY.parquet");a.add_argument("--weekly",type=Path,required=True,help="archived weekly-card-comparison.json");args=a.parse_args();d=args.data_dir
s=pd.read_parquet(d/'schedule.parquet').query("season>=2018 and season<=2026 and game_type=='REG'").dropna(subset=['home_score','away_score']).sort_values(['season','week','game_id'])
snap={}
for year in range(2018,2027):
 p=pd.read_parquet(d/f'pbp-{year}.parquet',columns=['game_id','posteam','defteam','play_type'])
 p=p[p.game_id.isin(s.game_id)&p.posteam.notna()&p.defteam.notna()&p.play_type.isin(['pass','run','qb_kneel','qb_spike'])]
 snap.update(p.groupby(['game_id','posteam']).size().to_dict())
hist=defaultdict(list);rows=[]
def avg(h,y):
 h=h[-12:];v=np.array([x[1] for x in h]);w=np.array([.85**(len(h)-i-1)*(.5 if x[0]!=y else 1) for i,x in enumerate(h)])
 return np.average(v,axis=0,weights=w)
for (year,week),block in s.groupby(['season','week']):
 after=[]
 for g in block.itertuples():
  h,a=g.home_team,g.away_team
  hp,ap=snap.get((g.game_id,h)),snap.get((g.game_id,a))
  if not hp or not ap:continue
  if len(hist[h])>=3 and len(hist[a])>=3:
   H,A=avg(hist[h],year),avg(hist[a],year)
   pred=[]
   for X,Y in [(H,A),(A,H)]:
    pace=(X[2]+Y[3])/2
    ppp=(X[0]/X[2]+Y[1]/Y[3])/2
    base=(X[0]+Y[1])/2
    pred.append((pace*ppp,base,pace))
   rows.append(dict(id=g.game_id,year=year,week=week,actualH=g.home_score,actualA=g.away_score,pppH=pred[0][0],pppA=pred[1][0],baseH=pred[0][1],baseA=pred[1][1],line=g.total_line))
  after.extend([(h,year,[g.home_score,g.away_score,hp,ap]),(a,year,[g.away_score,g.home_score,ap,hp])])
 for t,y,v in after:hist[t].append((y,v))
x=pd.DataFrame(rows);
for yr in [2023,2024,2025,2026]:
 a=x[x.year==yr];act=a.actualH+a.actualA; mask=a.line.notna()&(act!=a.line)
 for k in ['base','ppp']:
  p=a[k+'H']+a[k+'A'];m=a[k+'H']-a[k+'A']
  print(yr,k,len(a),'team MAE',np.mean(np.abs(a[k+'H']-a.actualH)+np.abs(a[k+'A']-a.actualA))/2,'total MAE',np.mean(abs(p-act)),'OU',int((((p-a.line)*(act-a.line)>0)&mask).sum()),int(mask.sum()),'winner',int(((m*(a.actualH-a.actualA))>0).sum()))
# exact official lock results vs PPP predictions using prior-game inputs, no future data.
weekly=json.loads(args.weekly.read_text());g={r.id:r for r in x.itertuples() if r.year==2026}
for side in ['regular','ml']:
 for market in ['game_total','game_margin_home']:
  matches=[]
  for w in weekly['weeks']:
   for m in w['markets']:
    if m['market']!=market:continue
    for r in m['details']:
     if r['evidence_source']!='official_lock' or r.get('dk_line') is None or r['game_id'] not in g:continue
     p=g[r['game_id']]
     challenger=p.pppH+p.pppA if market=='game_total' else p.pppH-p.pppA;actual=p.actualH+p.actualA if market=='game_total' else p.actualH-p.actualA
     if actual!=r['actual']:continue
     line=r['dk_line'];active=r[side]; compare=line if market=='game_total' else -line
     if actual==compare or active==compare or challenger==compare:continue
     matches.append((active,challenger,actual,compare))
  a=np.array(matches)
  for w in [.25,.5,.75,1.]:
   # Fixed bounded blend on the same non-push pairs, never relabel projections.
   z=a[:,0]+np.clip(w*(a[:,1]-a[:,0]),-4,4)
   ok=z!=a[:,3]
   print('exact bounded',side,market,w,int(ok.sum()),'MAE',np.abs(a[ok,0]-a[ok,2]).mean(),np.abs(z[ok]-a[ok,2]).mean(),'hits',((a[ok,0]-a[ok,3])*(a[ok,2]-a[ok,3])>0).sum(),((z[ok]-a[ok,3])*(a[ok,2]-a[ok,3])>0).sum())
