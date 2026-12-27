"""Research-only prior-week team penalty and referee-context totals.
Historical actual crew identity is retrospective. Exact pregame head assignment
requires matched NFL capsule metadata and only prior-game stable-ID crosswalk.
"""
from pathlib import Path
from collections import defaultdict,Counter
import argparse,subprocess,re,os,json,math
import numpy as np,pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
D=Path(__file__).parent; R=Path(__file__).resolve().parents[3]
COLS=['game_id','play_id','posteam','defteam','play_type','epa','yards_gained','interception','fumble_lost','penalty','penalty_team','penalty_type','penalty_yards']
TEAM_NAMES=dict(zip(["Arizona Cardinals","Atlanta Falcons","Baltimore Ravens","Buffalo Bills","Carolina Panthers","Chicago Bears","Cincinnati Bengals","Cleveland Browns","Dallas Cowboys","Denver Broncos","Detroit Lions","Green Bay Packers","Houston Texans","Indianapolis Colts","Jacksonville Jaguars","Kansas City Chiefs","Las Vegas Raiders","Los Angeles Chargers","Los Angeles Rams","Miami Dolphins","Minnesota Vikings","New England Patriots","New Orleans Saints","New York Giants","New York Jets","Philadelphia Eagles","Pittsburgh Steelers","San Francisco 49ers","Seattle Seahawks","Tampa Bay Buccaneers","Tennessee Titans","Washington Commanders"],"ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LV LAC LA MIA MIN NE NO NYG NYJ PHI PIT SF SEA TB TEN WAS".split()))
FIELD={'Referee','Umpire','Down Judge','Line Judge','Field Judge','Side Judge','Back Judge'}
WEIGHTS=(0,.25,.5,1.)
BASE=np.array([22,64,0,5.6,.57,1.3])
PEN=np.array([6.,48.,2.5,1.3])
def norm(t):return {'JAC':'JAX','LAR':'LA','WSH':'WAS'}.get(str(t).upper(),str(t).upper())
def name(t):return re.sub(r'[^a-z0-9]','',str(t).lower())
def num(v):
 try:
  z=float(v);return z if math.isfinite(z) else None
 except:return None
def stamp(v):
 try:
  t=pd.Timestamp(v);return t if t.tzinfo and not pd.isna(t) else None
 except:return None
def reg(a=100):return make_pipeline(StandardScaler(),Ridge(alpha=a))
def metrics(p,a,line,hs=None,avs=None,ph=None,pa=None):
 p,a,line=np.array(p,float),np.array(a,float),np.array(line,float)
 ok=np.isfinite(p)&np.isfinite(a);g=ok&np.isfinite(line)&(a!=line)&(p!=line);h=g&((p-line)*(a-line)>0)
 out=dict(n=int(ok.sum()),mae=round(float(np.mean(np.abs(p[ok]-a[ok]))),4) if ok.any() else None,bias=round(float(np.mean(p[ok]-a[ok])),4) if ok.any() else None,hits=int(h.sum()),misses=int(g.sum()-h.sum()),pushes=int((ok&np.isfinite(line)&(a==line)).sum()),no_pick=int((ok&np.isfinite(line)&(a!=line)&(p==line)).sum()))
 if hs is not None and ok.any():
  out['team_score_mae']=round(float(np.mean(np.r_[np.abs(np.asarray(ph)-np.asarray(hs))[ok],np.abs(np.asarray(pa)-np.asarray(avs))[ok]])),4)
 return out
def read(f,k):return json.load(open(R/'data'/f))[k]
def locks():
 by=defaultdict(list);fin=defaultdict(list)
 for x in read('game-official-pregame-locks.json','records'):by[x['game_id']].append(x)
 for x in read('game-official-results.json','rows'):fin[x['game_id']].append(x)
 out={}
 for gid,ls in by.items():
  if len(ls)!=1 or len(fin[gid])!=1:continue
  l,z=ls[0],fin[gid][0]
  if l.get('lock_status')!='official' or z.get('lock_status')!='official' or l.get('source')!='DraftKings':continue
  k,f,c,q,o=[stamp(l.get(x)) for x in ('kickoff_utc','forecast_at_utc','captured_at_utc','dk_total_updated_at_utc','dk_total_observed_at_utc')]
  if not all((k,f,c,q,o)) or not(f<=c<k and q<=o<=c and o-q<=pd.Timedelta(hours=2)):continue
  if any(l.get(x)!=z.get(x) for x in ('home','away','kickoff_utc','forecast_at_utc','dk_total','dk_at_utc')):continue
  if any(num(l.get(x)) is None for x in ('dk_total','projected_total','projected_margin_home')) or any(num(z.get(x)) is None for x in ('home_score','away_score')):continue
  card=l.get('game_ml_card_evidence',{}).get('game_total',{});key=card.get('selected',{}).get('model')
  ml=num(card.get('predictions',{}).get(key));ga,pa=stamp(card.get('generated_at_utc')),stamp(card.get('published_at_utc'))
  if not(ga and pa and f<=ga<=pa<=c and card.get('game_id')==gid and card.get('player_id')=='GAME' and card.get('market')=='game_total' and card.get('source_commit') and stamp(card.get('kickoff_utc'))==k and stamp(card.get('source_forecast_at_utc'))==f):ml=None
  out[gid]={'lock':l,'final':z,'kickoff':k,'capture':c,'ml':ml}
 return out
def capsules(schedule):
 out={}; meta=[]
 for w in range(11,17):
  path=D/f'week-{w}.pdf'
  if not path.exists():continue
  info=subprocess.check_output(['pdfinfo',str(path)],text=True,env={**os.environ,'TZ':'UTC'})
  created=stamp(re.search(r'^CreationDate:\s*(.*)$',info,re.M).group(1))
  modified=stamp(re.search(r'^ModDate:\s*(.*)$',info,re.M).group(1))
  if not created or not modified or modified<created:continue
  pages=subprocess.check_output(['pdftotext','-layout',str(path),'-'],text=True).split('\f')
  n=0
  for i,page in enumerate(pages):
   lines=[l.strip() for l in page.splitlines() if l.strip()]
   found=[(j,l) for j,l in enumerate(lines) if 'Referee:' in l]
   if len(found)!=1:continue
   j,line=found[0]
   match=re.fullmatch(r'(.+?)\s+\(\d+-\d+(?:-\d+)?\)\s+(.+?)\s+\(\d+-\d+(?:-\d+)?\)',lines[j-1])
   if not match:continue
   a,h=[TEAM_NAMES.get(x.strip()) for x in match.groups()]
   m=re.search(r'([A-Za-z]+, [A-Za-z]+ \d+, 2026)\s*\|\s*([0-9:]+ [AP]M) ET',line)
   if not all((a,h,m)):continue
   try:kick=pd.Timestamp(m.group(1).replace('Deceber','December')+' '+m.group(2)).tz_localize('America/New_York').tz_convert('UTC')
   except ValueError:continue
   q=schedule[(schedule.season==2026)&(schedule.week==w)&(schedule.away_team==a)&(schedule.home_team==h)&(schedule.kickoff==kick)]
   if len(q)!=1 or modified>=kick:continue
   gid=q.iloc[0].game_id;ref=line.split('Referee:',1)[1].strip()
   if not ref or gid in out:continue
   src=f'https://media.nfl.com/content/dam/communications/football-communications/2026/capsules/Week%20{w}%20Capsules.pdf'
   out[gid]={'referee':ref,'kickoff':kick.isoformat(),'created':created.isoformat(),'modified':modified.isoformat(),'page':i+1,'url':src,'source_date_text':m.group(1)}
   n+=1
  meta.append(dict(week=w,pages=len([p for p in pages if p.strip()]),matched=n,created=created.isoformat(),modified=modified.isoformat()))
 return out,meta
def aggregate(year,sched):
 p=pd.read_parquet(D/f'pbp-{year}.parquet',columns=COLS)
 p=p[p.game_id.isin(sched.game_id)].drop_duplicates(['game_id','play_id']).copy()
 p[['posteam','defteam','penalty_team']]=p[['posteam','defteam','penalty_team']].where(p[['posteam','defteam','penalty_team']].notna()).apply(lambda s:s.map(lambda x:norm(x) if pd.notna(x) else None))
 valid=sched.set_index('game_id')[['home_team','away_team']].to_dict('index')
 p=p[p.apply(lambda x:x.posteam in valid[x.game_id].values() and x.defteam in valid[x.game_id].values() and x.posteam!=x.defteam,axis=1)]
 scr=p[p.play_type.isin(['pass','run'])].copy()
 scr['passed']=(scr.play_type=='pass').astype(float)
 scr['turnover']=scr.interception.fillna(0)+scr.fumble_lost.fillna(0)
 x=scr.groupby(['game_id','posteam']).agg(plays=('play_id','size'),epa=('epa','mean'),yp=('yards_gained','mean'),passshare=('passed','mean'),turnover=('turnover','sum'))
 flags=p[(p.penalty==1)&(p.penalty_yards>0)&((p.penalty_team==p.posteam)|(p.penalty_team==p.defteam))].copy()
 flags['stop']=(flags.penalty_team==flags.posteam)&flags.penalty_type.isin(['Offensive Holding','False Start','Delay of Game','Illegal Formation','Offensive Pass Interference','Illegal Shift','Illegal Motion','Ineligible Downfield Pass'])
 flags['extend']=(flags.penalty_team==flags.defteam)&flags.penalty_type.isin(['Defensive Pass Interference','Defensive Holding','Roughing the Passer','Illegal Contact'])
 y=flags.groupby(['game_id','penalty_team']).agg(flags=('play_id','size'),penyards=('penalty_yards','sum'),stop=('stop','sum'),extend=('extend','sum'))
 x.index=x.index.set_names(['game_id','team']);y.index=y.index.set_names(['game_id','team'])
 return x.join(y).fillna({'flags':0,'penyards':0,'stop':0,'extend':0})
def priors(s,ag,officials,caps,locked):
 hist=defaultdict(list); refhist=defaultdict(list); nmap=defaultdict(set); league=[]; leagues_pen=[]; rows=[]; audit=Counter()
 bygame={gid:g for gid,g in officials.groupby('game_id')}
 def crew(g):
  d=bygame.get(g.game_id)
  if d is None:return None,None,[]
  d=d[d.position.isin(FIELD)]
  h=d[d.position=='Referee']
  if len(h)!=1 or not str(h.iloc[0].official_id).startswith('OFF'):return None,None,[]
  hd=h.iloc[0].official_id
  full=d if len(d)==7 and set(d.position)==FIELD and d.official_id.nunique()==7 and all(str(x).startswith('OFF') for x in d.official_id) else None
  return hd,full,list(d[['official_id','official_name','position']].itertuples(index=False,name=None))
 def old_ref(id):
  rec=refhist[id][-40:]
  if len(rec)<5:return None
  w=np.array([2**(-(len(rec)-i-1)/16) for i in range(len(rec))])
  return np.sum(np.array(rec)*w[:,None],axis=0)/(w.sum()+12)
 for (year,week),games in s.groupby(['season','week'],sort=True):
  avg=np.mean(league[-100:]) if len(league)>=30 else 44
  p0=np.mean(leagues_pen[-150:],axis=0) if len(leagues_pen)>=30 else PEN
  base=BASE.copy();base[0]=avg/2
  def state(t):
   h=hist[t][-12:]
   if len(h)<3:return None
   w=np.array([2**(-(len(h)-i-1)/5)*(.55 if item[0]!=year else 1) for i,item in enumerate(h)])
   b=np.array([item[1] for item in h]);p=np.array([item[2] for item in h])
   return ((np.sum(b*w[:,None,None],axis=0)+4*base)/(sum(w)+4),
           (np.sum(p*w[:,None,None],axis=0)+4*p0)/(sum(w)+4))
  states={t:state(t) for t in set(games.home_team)|set(games.away_team)}
  updates=[]; official_updates=[];newnames=[]
  for g in games.itertuples():
   h,a=g.home_team,g.away_team;H,A=states[h],states[a];head,cs,names=crew(g)
   audit['completed_games']+=1
   if head:audit['actual_head_games']+=1
   if cs is not None:audit['actual_full_crew_games']+=1
   expect=2*p0
   if H is not None and A is not None:
    hb,hp=H;ab,ap=A;common=[avg,week,int(g.div_game==1),int(g.roof=='dome')]
    hf=np.r_[hb[0],ab[1],common,g.home_rest-g.away_rest,1]
    af=np.r_[ab[0],hb[1],common,g.away_rest-g.home_rest,0]
    # Each team's prior committed tendency matched with opponent prior drawn tendency.
    expect=(hp[0]+hp[1]+ap[0]+ap[1])/2
    team=expect-2*p0
    rt=old_ref(head) if head else None
    oth=None
    if cs is not None:
     candidates=[old_ref(r.official_id) for r in cs.itertuples() if r.position!='Referee']
     if len(candidates)==6 and all(v is not None for v in candidates):oth=np.mean(candidates,axis=0)
    exact=None
    cap=caps.get(g.game_id); lk=locked.get(g.game_id)
    if cap and lk and stamp(cap['kickoff'])==lk['kickoff']==g.kickoff and stamp(cap['modified'])<lk['capture'] and norm(lk['lock']['home'])==h and norm(lk['lock']['away'])==a:
     ids=nmap[name(cap['referee'])]
     if len(ids)==1:
      rid=next(iter(ids));exact=old_ref(rid)
      if exact is not None:audit['capsule_exact_lock_with_prior_head']+=1
      if head and rid!=head:audit['capsule_actual_head_difference']+=1
     else:audit['capsule_head_crosswalk_missing']+=1
    rows.append(dict(id=g.game_id,season=year,week=week,actual=g.total,hs=g.home_score,avs=g.away_score,line=g.total_line,hf=hf,af=af,team=team,head=rt,crew=oth,exact_head=exact))
   try:x,y=ag.loc[g.game_id,h],ag.loc[g.game_id,a]
   except KeyError:continue
   if min(x.plays,y.plays)<25:continue
   def b(r,points):return np.r_[points,r[['plays','epa','yp','passshare','turnover']].to_numpy(float)]
   hb,ab=b(x,g.home_score),b(y,g.away_score)
   if not(np.isfinite(hb).all() and np.isfinite(ab).all()):continue
   p1=x[['flags','penyards','stop','extend']].to_numpy(float);p2=y[['flags','penyards','stop','extend']].to_numpy(float)
   updates.extend([(h,(year,np.stack([hb,ab]),np.stack([p1,p2]))),(a,(year,np.stack([ab,hb]),np.stack([p2,p1])))])
   # A crew is credited with the same prior game-level penalty residual for all
   # field officials, NOT individual calls; stable prior tendencies are shrunk heavily.
   resid=(p1+p2)-expect
   official_updates.extend((oid,resid) for oid,n,pos in names)
   if head:
    current=next((n for oid,n,pos in names if oid==head and pos=='Referee'),None)
    if current:newnames.append((name(current),head))
   leagues_pen.extend([p1,p2])
  for t,x in updates:hist[t].append(x)
  for oid,v in official_updates:refhist[oid].append(v)
  for n,oid in newnames:nmap[n].add(oid)
  league.extend(games.total.tolist())
 return pd.DataFrame(rows),dict(audit)
def fit_base(f):
 for (s,w),test in f.groupby(['season','week'],sort=True):
  tr=f[(f.season<s)|((f.season==s)&(f.week<w))]
  if len(tr)<250:continue
  m=reg();m.fit(np.vstack([tr.hf.tolist(),tr.af.tolist()]),np.r_[tr.hs,tr.avs])
  f.loc[test.index,'home_pred']=m.predict(np.vstack(test.hf.tolist()));f.loc[test.index,'away_pred']=m.predict(np.vstack(test.af.tolist()))
 f['base']=f.home_pred+f.away_pred;f['resid']=f.actual-f.base
 return f.dropna(subset=['base']).copy()
def features(r,kind,exact=False):
 if kind=='team':return r.team
 h=r.exact_head if exact else r.head
 if h is None:return None
 if kind=='ref':return h
 if kind=='team_ref':return np.r_[r.team,h]
 if kind=='crew':
  if exact or r.crew is None:return None
  return np.r_[r.team,h,r.crew]
 return None
def fit_context(f):
 for (s,w),test in f.groupby(['season','week'],sort=True):
  tr=f[(f.season<s)|((f.season==s)&(f.week<w))]
  for kind in ('team','ref','team_ref','crew'):
   rr=[(features(r,kind),r.resid) for r in tr.itertuples()]
   rr=[(x,y) for x,y in rr if x is not None and np.isfinite(x).all()]
   if len(rr)<150:continue
   model=reg(50);model.fit(np.array([x for x,y in rr]),np.array([y for x,y in rr]))
   for i,r in zip(test.index,test.itertuples()):
    x=features(r,kind)
    if x is not None and np.isfinite(x).all():f.loc[i,kind+'_delta']=model.predict([x])[0]
    if kind in ('ref','team_ref'):
     x=features(r,kind,True)
     if x is not None and np.isfinite(x).all():f.loc[i,kind+'_exact_delta']=model.predict([x])[0]
 return f
def evaluate(f,kind):
 def res(d,w):
  adjust=w*d[kind+'_delta']
  return metrics(d.base+adjust,d.actual,d.line,d.hs,d.avs,d.home_pred+adjust/2,d.away_pred+adjust/2)
 tune=f[f.season.isin([2023,2024])].dropna(subset=[kind+'_delta']);grid=[dict(weight=w,**res(tune,w)) for w in WEIGHTS]
 base=grid[0];choices=[r for r in grid if r['mae']<base['mae'] and r['hits']>=base['hits'] and r['team_score_mae']<=base['team_score_mae']]
 sel=min(choices,key=lambda r:(r['mae'],-r['hits'],r['weight'])) if choices else base
 out={'grid':grid,'selected':sel,'holdout':{}}
 for yr in (2025,2026):
  d=f[f.season==yr].dropna(subset=[kind+'_delta'])
  out['holdout'][str(yr)]={'base':res(d,0),'selected':res(d,sel['weight']),'fixed_half':res(d,.5)}
 return out
def exact_compare(f,locked,study):
 rr=[]
 for r in f.itertuples():
  if r.id not in locked:continue
  l=locked[r.id]['lock'];z=locked[r.id]['final']
  rr.append({'id':r.id,'actual':z['home_score']+z['away_score'],'regular':l['projected_total'],'ml':locked[r.id]['ml'],'line':l['dk_total'],
    'team':getattr(r,'team_delta',np.nan),
    'ref_verified':getattr(r,'ref_exact_delta',np.nan),'team_ref_verified':getattr(r,'team_ref_exact_delta',np.nan),
    'ref_actual':getattr(r,'ref_delta',np.nan),'team_ref_actual':getattr(r,'team_ref_delta',np.nan),'crew_actual':getattr(r,'crew_delta',np.nan)})
 f=pd.DataFrame(rr);out={}
 for m in ('regular','ml'):
  out[m]={}
  for k,ref in [('team','team'),('ref_verified','ref'),('team_ref_verified','team_ref'),('ref_actual','ref'),('team_ref_actual','team_ref'),('crew_actual','crew')]:
   d=f.dropna(subset=[m,k]);w=study[ref]['selected']['weight']
   out[m][k]={'base':metrics(d[m],d.actual,d.line),'selected':metrics(d[m]+w*d[k],d.actual,d.line),'fixed_half':metrics(d[m]+.5*d[k],d.actual,d.line)}
 return out
def main():
 global D,R
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument("--data-dir",type=Path,required=True)
 parser.add_argument("--repo",type=Path,default=R)
 parser.add_argument("--output",type=Path,required=True)
 parser.add_argument("--receipts-output",type=Path,required=True)
 args=parser.parse_args()
 D,R=args.data_dir,args.repo
 s=pd.read_parquet(D/'schedule.parquet');s=s[s.season.between(2018,2026)&(s.game_type=='REG')].copy()
 s.home_team=s.home_team.map(norm);s.away_team=s.away_team.map(norm)
 def kick(r):
  try:return pd.Timestamp(str(r.gameday)+'T'+str(r.gametime)).tz_localize('America/New_York').tz_convert('UTC')
  except:return pd.NaT
 s['kickoff']=s.apply(kick,axis=1)
 caps,meta=capsules(s);print('capsules',len(caps),meta,flush=True)
 s=s[s.home_score.notna()&s.away_score.notna()].copy()
 o=pd.read_parquet(D/'officials.parquet');o=o[o.season_type=='REG']
 ag=[]
 for yr in range(2018,2027):
  ag.append(aggregate(yr,s[s.season==yr]));print('aggregated',yr,len(ag[-1]),flush=True)
 lk=locks();f,audit=priors(s,pd.concat(ag),o,caps,lk);print('features',len(f),'audit',audit,flush=True)
 f=fit_context(fit_base(f));study={k:evaluate(f,k) for k in ('team','ref','team_ref','crew')}
 out={'coverage':audit,'capsule_meta':meta,'research':study,'official':exact_compare(f,lk,study)}
 args.output.write_text(json.dumps(out,indent=2)+'\n')
 args.receipts_output.write_text(json.dumps(caps,indent=2)+'\n')
 print(json.dumps(out,indent=2),flush=True)
if __name__=='__main__':main()
