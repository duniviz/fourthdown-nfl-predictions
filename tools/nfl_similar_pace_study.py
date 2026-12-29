"""Research-only prior-week comparable-pace totals on public NFLverse PBP."""
import numpy as np,pandas as pd
from collections import defaultdict
from pathlib import Path
import argparse
parser=argparse.ArgumentParser();parser.add_argument('--data',type=Path,required=True);parser.add_argument('--weekly',type=Path,default=Path('data/weekly-card-comparison.json'));parser.add_argument('--out',type=Path,required=True);args=parser.parse_args()
data=args.data
rows=[]
for year in range(2018,2027):
 p=pd.read_parquet(data/f'{year}.parquet',columns=['game_id','season','week','season_type','home_team','away_team','posteam','defteam','play_type','play_id','qtr','home_score','away_score','total_home_score','total_away_score','total_line'])
 p=p[p.season_type.eq('REG') & ((p.week<=16) if year==2026 else True)].sort_values(['game_id','play_id'])
 g=p.groupby('game_id').agg(year=('season','first'),week=('week','first'),home=('home_team','first'),away=('away_team','first'),hs=('home_score','max'),aws=('away_score','max'),last_h=('total_home_score','last'),last_a=('total_away_score','last'),q=('qtr','max'),line=('total_line','first')).reset_index()
 g=g[(g.hs==g.last_h)&(g.aws==g.last_a)&(g.q>=4)]
 z=p[p.posteam.notna()&p.defteam.notna()&p.play_type.isin(['pass','run','qb_kneel','qb_spike'])].groupby(['game_id','posteam']).size().rename('n').reset_index()
 for q in g.itertuples():
  a=z[z.game_id.eq(q.game_id)].set_index('posteam').n
  if q.home in a and q.away in a:rows.append([q.year,q.week,q.game_id,q.home,q.away,q.hs,q.aws,int(a[q.home]),int(a[q.away]),q.q,q.line])
print('loaded',len(rows),flush=True)
t=pd.DataFrame(rows,columns=['year','week','gid','home','away','hs','aws','hp','ap','q','line'])
t['actual_total']=t.hs+t.aws;t['plays']=t.hp+t.ap
hist=defaultdict(list);est=[]
def mean(x,year):
 x=x[-12:];w=np.array([.85**(len(x)-i-1)*(.5 if r[0]!=year else 1.) for i,r in enumerate(x)])
 return np.average(np.array([r[1:] for r in x]),axis=0,weights=w)
for (y,w),g in t.groupby(['year','week']):
 for r in g.itertuples():
  if min(len(hist[r.home]),len(hist[r.away]))<3:continue
  h,a=mean(hist[r.home],y),mean(hist[r.away],y)
  pace_h=(h[0]+a[1])/2;pace_a=(a[0]+h[1])/2
  ppp_h=(h[4]+a[5])/2;ppp_a=(a[4]+h[5])/2
  est.append((r.gid,pace_h+pace_a,pace_h*ppp_h+pace_a*ppp_a,(h[2]+a[3]+a[2]+h[3])/2))
 for r in g.itertuples():
  hist[r.home].append((y,r.hp,r.ap,r.hs,r.aws,r.hs/r.hp,r.aws/r.ap));hist[r.away].append((y,r.ap,r.hp,r.aws,r.hs,r.aws/r.ap,r.hs/r.hp))
t=t.merge(pd.DataFrame(est,columns=['gid','estimated_plays','ppp_total','simple_total']),on='gid',how='left')
# All comparable records were complete prior to the target football week, and
# their features themselves were generated from their own prior weeks.
t=t.dropna(subset=['estimated_plays','ppp_total','simple_total']).sort_values(['year','week','gid']).reset_index(drop=True)
t['incumbent']=t.simple_total+(.5*(t.ppp_total-t.simple_total)).clip(-4,4)
t['eff']=t.ppp_total/t.estimated_plays
variants={f'{mode}_{k}_{strength}':[] for mode in ('pace','pace_eff','pace_eff_residual') for k in (30,60,120) for strength in (.25,.5,1.)}
for r in t.itertuples():
 prior=t[(t.year<r.year)|((t.year==r.year)&(t.week<r.week))]
 if len(prior)<160:
  for v in variants.values():v.append(np.nan)
  continue
 # Similar pace by estimated plays, or pace + expected points per play.
 dist=(prior.estimated_plays-r.estimated_plays).abs()/4
 e=(prior.eff-r.eff).abs()/.04
 for mode in ('pace','pace_eff','pace_eff_residual'):
  d=dist if mode=='pace' else np.sqrt(dist*dist+e*e)
  for k in (30,60,120):
   idx=d.nsmallest(k).index
   q=prior.loc[idx];w=1/(1+d.loc[idx].to_numpy())
   center=np.average(q.actual_total if mode!='pace_eff_residual' else q.actual_total-q.incumbent,weights=w)
   if mode=='pace_eff_residual':center+=r.incumbent
   for s in (.25,.5,1.):
    variants[f'{mode}_{k}_{s}'].append(r.incumbent+np.clip(s*(center-r.incumbent),-4,4))
for k,v in variants.items():t[k]=v

def metrics(a,x,line):
 ok=(a!=line)&(x!=line)&np.isfinite(line)&np.isfinite(x)
 return dict(n=int(ok.sum()),hits=int((((a-line)*(x-line)>0)&ok).sum()),mae=round(float(np.mean(abs(a-x))),5))
train=t[t.year==2023].dropna();all_names=['incumbent']+list(variants)
a=train.actual_total;l=train.line
res={k:metrics(a,train[k],l) for k in all_names}
# Select by tuning hit-rate, then MAE, and require no tuning MAE regression.
valid=[k for k in all_names if res[k]['mae']<=res['incumbent']['mae']]
best=max(valid,key=lambda k:(res[k]['hits']/res[k]['n'],-res[k]['mae']))
report={'data_source':'NFLverse PBP 2018–26, completed score reconciliation, offensive scrimmage pass/run/kneel/spike. Prior 12 games own and opponent allowed volume and efficiency. Each similar game prior weeks only. 2023 selection, 2024–26 holdouts. Fixed 50% PPP + four-point cap baseline proxy. 27 similar pace/efficiency variants, extra four-point cap. No actual target game plays used.','chosen':best,'tune':res,'holdout':{}}
for y,g in t[t.year>=2024].groupby('year'):
 report['holdout'][int(y)]={k:metrics(g.actual_total,g[k],g.line) for k in ['simple_total','ppp_total','incumbent',best]}

# Apply the chosen additional pace adjustment to the reconstructed bounded PPP overlay
# on exact unchanged Regular and ML saved official lines; both base and adjusted
# are evaluated on common nonpush/decisive rows.
import json
week=json.load(open(args.weekly))
p=t[t.year==2026].set_index('gid');rr=[]
for w in week['weeks']:
 if w['season']!=2026:continue
 for m in w['markets']:
  if m['market']!='game_total':continue
  for r in m.get('details',[]):
   if r.get('evidence_source')!='official_lock' or r.get('dk_line') is None or r['game_id'] not in p.index:continue
   q=p.loc[r['game_id']]
   if q.actual_total!=r['actual']:continue
   delta=q[best]-q.incumbent
   for model in ('regular','ml'):
    base=r[model]
    ppp=base+np.clip(.5*(q.ppp_total-base),-4,4)
    rr.append(dict(model=model,actual=r['actual'],line=r['dk_line'],original=base,ppp=ppp,similar=ppp+delta))
r=pd.DataFrame(rr);report['exact_saved']={}
for k,g in r.groupby('model'):
 ok=(g.actual!=g.line)&(g.ppp!=g.line)&(g.similar!=g.line)
 z=g[ok];report['exact_saved'][k]={m:metrics(z.actual,z[m],z.line) for m in ['original','ppp','similar']}
print(json.dumps(report,indent=2))
args.out.write_text(json.dumps(report,indent=2)+'\n')
