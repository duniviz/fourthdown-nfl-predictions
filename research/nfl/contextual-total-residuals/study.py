"""NFL prior-week scoring context experiment. Research only; no postkickoff features used for exact archive overlay."""
from pathlib import Path
from collections import defaultdict,Counter
import argparse,json,math,re
import numpy as np,pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
D=Path(__file__).parent
R=Path(__file__).resolve().parents[3]
ATTR=['points','plays','epa','yp','passshare','turnover']
DEFAULT=np.array([22,64,0,5.6,.57,1.3])
ALPHA_BASE=100; ALPHA_CONTEXT=50
WEIGHTS=(0,.25,.5,1.)
def model(a=ALPHA_CONTEXT):return make_pipeline(StandardScaler(),Ridge(alpha=a))
def norm(t):return {'JAC':'JAX','LAR':'LA','WSH':'WAS'}.get(str(t).upper(),str(t).upper())
def name(s):
 s=re.sub(r"[^a-z0-9]","",str(s).lower())
 return re.sub(r"(jr|sr|iii|ii|iv)$","",s)
def stamp(v):
 try:
  z=pd.Timestamp(v)
  return z if z.tzinfo and not pd.isna(z) else None
 except:return None
def num(v):
 try:
  x=float(v);return x if math.isfinite(x) else None
 except:return None
def read(f,k):return json.load(open(R/'data'/f))[k]
def ready_archives():
 locks=defaultdict(list);finals=defaultdict(list)
 for x in read('game-official-pregame-locks.json','records'):locks[x['game_id']].append(x)
 for x in read('game-official-results.json','rows'):finals[x['game_id']].append(x)
 verified={}
 for gid,xs in locks.items():
  if len(xs)!=1 or len(finals[gid])!=1:continue
  x,z=xs[0],finals[gid][0]
  if x.get('lock_status')!='official' or x.get('source')!='DraftKings' or z.get('lock_status')!='official':continue
  k,ft,cap,q,obs=[stamp(x.get(i)) for i in ('kickoff_utc','forecast_at_utc','captured_at_utc','dk_total_updated_at_utc','dk_total_observed_at_utc')]
  if not all((k,ft,cap,q,obs)) or not (ft<=cap<k and q<=obs<=cap and obs-q<=pd.Timedelta(hours=2)):continue
  if any(x.get(i)!=z.get(i) for i in ('home','away','kickoff_utc','forecast_at_utc','dk_total','dk_at_utc')):continue
  if num(x.get('dk_total')) is None or num(x.get('projected_total')) is None or any(num(z.get(i)) is None for i in ['home_score','away_score']):continue
  card=x.get('game_ml_card_evidence',{}).get('game_total',{}); m=card.get('selected',{}).get('model'); ml=num(card.get('predictions',{}).get(m))
  g,p=stamp(card.get('generated_at_utc')),stamp(card.get('published_at_utc'))
  if not (g and p and ft<=g<=p<=cap and card.get('game_id')==gid and card.get('player_id')=='GAME' and card.get('market')=='game_total' and card.get('source_commit') and stamp(card.get('kickoff_utc'))==k and stamp(card.get('source_forecast_at_utc'))==ft):ml=None
  verified[gid]=dict(lock=x,final=z,k=k,cap=cap,ft=ft,ml=ml)
 weather=defaultdict(list); injury=defaultdict(list); starters=defaultdict(list)
 for w in read('weather-history.json','snapshots'):weather[w['game_id']].append(w)
 for h in read('v2-history.json','games'):injury[h['game_id']].append(h)
 for x in read('verified-starters.json','starters'):starters[x['game_id']].append(x)
 return verified,weather,injury,starters
def metric(p,a,line):
 p,a,line=np.asarray(p,dtype=float),np.asarray(a,dtype=float),np.asarray(line,dtype=float)
 ok=np.isfinite(p)&np.isfinite(a);g=ok&np.isfinite(line)&(a!=line)&(p!=line)
 h=((p-line)*(a-line)>0)&g
 return dict(n=int(ok.sum()),mae=round(float(np.mean(np.abs(p[ok]-a[ok]))),4) if ok.any() else None,bias=round(float(np.mean(p[ok]-a[ok])),4) if ok.any() else None,hits=int(h.sum()),misses=int(g.sum()-h.sum()),pushes=int((ok&np.isfinite(line)&(a==line)).sum()),no_pick=int((ok&np.isfinite(line)&(a!=line)&(p==line)).sum()))
def history_features(schedule,players,reports):
 verified,weather,archive,starters=ready_archives()
 player_by={g:rows for g,rows in players.groupby('game_id')}
 history=defaultdict(list);league=[];output=[]; exact={}; audit=Counter()
 def weather_features(wind,temp,pass_share):
  return [max(0,wind-10),max(0,35-temp)/10,max(0,wind-10)*(pass_share-.5)]
 for (year,week),games in schedule.groupby(['season','week'],sort=True):
  avg=np.mean(league[-100:]) if len(league)>=30 else 44
  prior=DEFAULT.copy();prior[0]=avg/2
  def state(t):
   recent=history[t][-12:]
   if len(recent)<3:return None
   w=np.array([2**(-(len(recent)-i-1)/5)*(.55 if a[0]!=year else 1) for i,a in enumerate(recent)])
   x=np.array([a[1] for a in recent])
   return (np.sum(x*w[:,None,None],axis=0)+4*prior)/(sum(w)+4)
  def roles(t):
   # Prior game weights include all previous team games, so long-term absence naturally decays.
   recent=history[t][-6:]; out={}; nmap=defaultdict(set); d=np.zeros(2)
   for i,(y,stats,pp) in enumerate(recent):
    w=2**(-(len(recent)-i-1)/3)*(.55 if y!=year else 1)
    for pid,n,pos,att,touches in pp:
     if pos=='QB':
      d[0]+=w*att; v=np.array([w*att,0.])
     elif pos in ('WR','RB','TE','FB'):
      d[1]+=w*touches;v=np.array([0.,w*touches])
     else:continue
     out[pid]=out.get(pid,np.zeros(2))+v
     nmap[(n,pos)].add(pid)
   # Shrink toward zero missing-volume estimate when only a few games are available.
   return {i:v/(d+np.array([30,40])) for i,v in out.items()},nmap
  teams=set(games.home_team)|set(games.away_team);st={t:state(t) for t in teams};role={t:roles(t) for t in teams}
  def absences(t,records,id_mode=True):
   # Out designation weighted 1, doubtful .75; not proof of absence.
   vals=np.zeros(2);unmatched=0;seen=set()
   for rec in records:
    pos,identity,status=rec
    if status not in ('Out','Doubtful','Injured Reserve') or pos not in ('QB','WR','RB','TE','FB'):continue
    byid,names=role[t]
    if id_mode:pid=identity
    else:
     matches=names[(name(identity),pos)];pid=next(iter(matches)) if len(matches)==1 else None
    if pid is None or pid not in byid:unmatched+=1;continue
    if pid in seen:continue
    seen.add(pid)
    vals+=byid[pid]*(.75 if status=='Doubtful' else 1)
   return np.minimum(vals,1),unmatched
  def injury_for(g,k,strict):
   vals=np.zeros(2);miss=0
   for t in (g.home_team,g.away_team):
    rs=reports.get((year,week,t),[])
    if strict:
     rs=[x for x in rs if x[3] is not None and k-pd.Timedelta(days=8)<=x[3]<=k-pd.Timedelta(minutes=30)]
    if not rs:return None
    # For duplicates retain latest valid snapshot; conflicting same-timestamp reports drop player.
    groups=defaultdict(list)
    for r in rs:groups[r[1]].append(r)
    selected=[]
    for pid,v in groups.items():
     if strict:
      latest=max(r[3] for r in v);v=[r for r in v if r[3]==latest]
     if len(set((r[0],r[2]) for r in v))==1:selected.append(v[0][:3])
    val,u=absences(t,selected);vals+=val;miss+=u
   return list(vals)
  def exact_context(g,base,share):
   v=verified.get(g.game_id)
   if not v:return None
   if {norm(v['lock']['home']),norm(v['lock']['away'])}!={g.home_team,g.away_team}:return None
   k,cap=v['k'],v['cap']; out={}
   # Issued weather only, matching kickoff and both teams. The hourly period must include kickoff.
   wx=[]
   for w in weather[g.game_id]:
    captured,period=stamp(w.get('captured_at_utc')),stamp(w.get('forecast_period_start'))
    if w.get('status')!='forecast' or w.get('source')!='US National Weather Service hourly forecast' or not captured or not period or captured>cap or stamp(w.get('kickoff_utc'))!=k or not period<=k<period+pd.Timedelta(hours=1):continue
    if norm(w.get('home'))!=g.home_team or norm(w.get('away'))!=g.away_team:continue
    ws=re.findall(r'\d+(?:\.\d+)?',str(w.get('wind_speed')));temp=num(w.get('temperature_f'))
    if not ws or temp is None:continue
    wx.append((captured,float(max(map(float,ws))),temp,num(w.get('precipitation_probability'))))
   if wx:
    _,wind,temp,rain=max(wx,key=lambda x:x[0]);out['weather']=weather_features(wind,temp,share);out['rain']=rain;out['wind']=wind
   # Immutable earliest published V2 injury list, from before lock; existing modeled injuries excluded.
   av=[]
   for a in archive[g.game_id]:
    pub=stamp(a.get('published_at_utc'))
    if pub and pub<=v['ft']<=cap and stamp(a.get('kickoff_utc'))==k and norm(a.get('home'))==g.home_team and norm(a.get('away'))==g.away_team:av.append((pub,a))
   if av:
    a=max(av,key=lambda x:x[0])[1];vals=np.zeros(2);miss=0;known=True
    for t in (g.home_team,g.away_team):
     d=next((x for tt,x in a.get('injury_adjustments',{}).items() if norm(tt)==t),None)
     qb=next((x for tt,x in a.get('qb_starter_adjustments',{}).items() if norm(tt)==t),{})
     if not isinstance(d,dict) or 'unmodeled_injuries' not in d or 'reported_out' not in d:known=False;break
     # Don't double count existing numerical adjustments; absence evidence limited to the unmodeled list.
     rs=[(r.get('position'),r.get('player'),r.get('status')) for r in d['unmodeled_injuries'] if isinstance(r,dict)]
     if num(qb.get('points')) not in (None,0):rs=[r for r in rs if r[0]!='QB']
     val,u=absences(t,rs,id_mode=False);vals+=val;miss+=u
    if known:out['injury']=list(vals);audit['exact_unmatched_injury_names']+=miss
   # Starter evidence: distinct pregame QB1 if timestamped and unambiguous; audit only.
   qb_count=0;switch_count=0
   for t in (g.home_team,g.away_team):
    qs=[x for x in starters[g.game_id] if norm(x.get('team'))==t and x.get('position')=='QB' and x.get('status') in ('confirmed','projected') and x.get('depth_rank',1)==1 and (stmp:=stamp(x.get('observed_at_utc') or x.get('confirmed_at_utc'))) and stmp<=cap]
    latest=max([stamp(x.get('observed_at_utc') or x.get('confirmed_at_utc')) for x in qs],default=None)
    names={name(x['player']) for x in qs if stamp(x.get('observed_at_utc') or x.get('confirmed_at_utc'))==latest}
    if len(names)==1:
     qb_count+=1;byid,nmap=role[t]
     leaders=sorted(byid.items(),key=lambda kv:kv[1][0],reverse=True)
     if leaders and leaders[0][1][0]>.5:
      known_ids=nmap[(next(iter(names)),'QB')]
      if len(known_ids)==1 and leaders[0][0] not in known_ids:switch_count+=1
   audit['exact_qb1_sides']+=qb_count;audit['exact_qb1_changed_prior_leader']+=switch_count
   return out
  updates=[]
  for g in games.itertuples():
   h,a=g.home_team,g.away_team;H,A=st[h],st[a]
   k=pd.Timestamp(str(g.gameday)+'T'+str(g.gametime)).tz_localize('America/New_York') if isinstance(g.gametime,str) else None
   if H is not None and A is not None:
    common=[avg,week,int(g.div_game==1),int(g.roof=='dome')]
    hf=np.r_[H[0],A[1],common,g.home_rest-g.away_rest,1]
    af=np.r_[A[0],H[1],common,g.away_rest-g.home_rest,0]
    pass_share=float((H[0,4]+A[0,4])/2)
    # observed weather allowed solely as exogenous proxy outside exact lock sample.
    wx=None
    if g.roof=='dome':wx=[0.,0.,0.]
    elif g.roof=='outdoors' and num(g.wind) is not None and num(g.temp) is not None:wx=weather_features(g.wind,g.temp,pass_share)
    inj=injury_for(g,k,True) if k is not None and year<=2024 else None
    proxy=injury_for(g,k,False) if year>=2025 else None
    pr=player_by.get(g.game_id)
    plays=[np.nan,np.nan]
    if pr is not None:
     for i,t in enumerate((h,a)):
      z=pr[pr.team==t];plays[i]=float(z.attempts.sum()+z.carries.sum()+z.sacks_suffered.sum())
    output.append(dict(id=g.game_id,season=year,week=week,hs=g.home_score,avs=g.away_score,actual=g.total,line=g.total_line,hf=hf,af=af,weather=wx,injury=inj,injury_proxy=proxy,plays_h=plays[0],plays_a=plays[1],avg=avg,eff=H[0,2]+H[1,2]+A[0,2]+A[1,2]))
    e=exact_context(g,H,pass_share)
    if e is not None:exact[g.game_id]=e
   pr=player_by.get(g.game_id)
   if pr is None:continue
   def box(t,points):
    z=pr[pr.team==t]
    n=z.attempts.sum()+z.carries.sum()+z.sacks_suffered.sum()
    if n<30:return None,None
    vals=np.array([points,n,(z.passing_epa.sum()+z.rushing_epa.sum())/n,(z.passing_yards.sum()+z.rushing_yards.sum())/n,z.attempts.sum()/n,z.passing_interceptions.sum()+z.fumbles_lost_total.sum()])
    pp=[(x.player_id,name(x.player_display_name),x.position,float(x.attempts),float(x.carries+x.targets)) for x in z.itertuples() if isinstance(x.player_id,str)]
    return vals,pp
   hv,hp=box(h,g.home_score);av,ap=box(a,g.away_score)
   if hv is None or av is None:continue
   updates.extend([(h,(year,np.stack([hv,av]),hp)),(a,(year,np.stack([av,hv]),ap))])
  for t,x in updates:history[t].append(x)
  league.extend(games.total.tolist())
 return pd.DataFrame(output),exact,verified,dict(audit)
def fit_base(f):
 for (s,w),test in f.groupby(['season','week'],sort=True):
  train=f[(f.season<s)|((f.season==s)&(f.week<w))]
  if len(train)<250:continue
  X=np.vstack([train.hf.tolist(),train.af.tolist()]); y=np.r_[train.hs,train.avs]
  m=model(ALPHA_BASE);m.fit(X,y)
  f.loc[test.index,'base_h']=m.predict(np.vstack(test.hf.tolist()));f.loc[test.index,'base_a']=m.predict(np.vstack(test.af.tolist()))
  # Independent expected plays forecast, fitted before target week (no actual target pace).
  yy=np.r_[train.plays_h,train.plays_a];ok=np.isfinite(yy)&(yy>=30)
  m=model(ALPHA_BASE);m.fit(X[ok],yy[ok])
  f.loc[test.index,'expected_plays']=m.predict(np.vstack(test.hf.tolist()))+m.predict(np.vstack(test.af.tolist()))
 f['base']=f.base_h+f.base_a;f['resid']=f.actual-f.base
 f['pace']= [[x-128,(x-128)*y] for x,y in zip(f.expected_plays,f.eff)]
 return f.dropna(subset=['base','expected_plays']).copy()
def context_features(r,kind,exact=None,proxy=False):
 if kind=='pace':return r.pace
 if kind=='weather':return (exact or {}).get('weather') if exact is not None else r.weather
 if kind=='injury':return (exact or {}).get('injury') if exact is not None else (r.injury_proxy if proxy else r.injury)
 raise ValueError(kind)
def fit_context(f,exact):
 for (s,w),test in f.groupby(['season','week'],sort=True):
  train=f[(f.season<s)|((f.season==s)&(f.week<w))]
  for kind in ('pace','weather','injury'):
   rr=[(context_features(x,kind),x.resid) for x in train.itertuples()]
   rr=[(x,y) for x,y in rr if x is not None and np.all(np.isfinite(x))]
   if len(rr)<150:continue
   m=model();m.fit(np.array([x for x,y in rr]),np.array([y for x,y in rr]))
   for i,r in zip(test.index,test.itertuples()):
    x=context_features(r,kind,proxy=(kind=='injury' and s>=2025))
    if x is not None and np.all(np.isfinite(x)):f.loc[i,kind+'_delta']=m.predict([x])[0]
    if r.id in exact:
     xx=context_features(r,kind,exact[r.id])
     if xx is not None and np.all(np.isfinite(xx)):f.loc[i,kind+'_exact_delta']=m.predict([xx])[0]
 return f
def compare(f,kind):
 # Fixed chronological split: tune 2023-24 for pace and weather; 2022 tune for injury,
 # timestamped 2023-24 injury holdouts. Untimestamped 2025-26 statuses proxy only.
 years=[2022] if kind=='injury' else [2023,2024]
 d=f[f.season.isin(years)].dropna(subset=[kind+'_delta'])
 def result(q,w):return metric(q.base+w*q[kind+'_delta'],q.actual,q.line)
 b=result(d,0); grid=[dict(weight=w,**result(d,w)) for w in WEIGHTS]
 choices=[x for x in grid if x['hits']>=b['hits'] and x['mae']<b['mae']]
 selected=min(choices,key=lambda r:(r['mae'],-r['hits'],r['weight'])) if choices else grid[0]
 out={'tune_years':years,'grid':grid,'selected':selected,'holdout':{}}
 for y in ([2023,2024,2025,2026] if kind=='injury' else [2025,2026]):
  d=f[f.season==y].dropna(subset=[kind+'_delta'])
  out['holdout'][str(y)]={'baseline':result(d,0),'selected':result(d,selected['weight']),'fixed_half':result(d,.5)}
 return out
def official_compare(f,exact,verified,study):
 z=[]
 for r in f.itertuples():
  if r.id not in exact:continue
  a=verified[r.id];l=a['lock'];fin=a['final']
  z.append(dict(id=r.id,week=r.week,regular=float(l['projected_total']),ml=a['ml'],line=float(l['dk_total']),actual=float(fin['home_score']+fin['away_score']),rain=exact[r.id].get('rain'),wind=exact[r.id].get('wind'),**{k:getattr(r,k+'_exact_delta',np.nan) for k in ['pace','weather','injury']}))
 d=pd.DataFrame(z);out={}
 for m in ('regular','ml'):
  out[m]={}
  for k in ('pace','weather','injury'):
   q=d.dropna(subset=[m,k]);sel=study[k]['selected']['weight']
   out[m][k]={'base':metric(q[m],q.actual,q.line),'selected':metric(q[m]+sel*q[k],q.actual,q.line),'fixed_half':metric(q[m]+.5*q[k],q.actual,q.line)}
  # Additional exact rain/wind threshold correction: fit only earlier lock weeks, test untouched weeks 14–16.
  q=d.dropna(subset=[m,'rain','wind']).copy()
  tr=q[q.week<=13];te=q[q.week>=14]
  X=np.array([[max(0,r.rain-25)/50,max(0,r.wind-10)/5] for r in tr.itertuples()]);x=np.array([[max(0,r.rain-25)/50,max(0,r.wind-10)/5] for r in te.itertuples()])
  if len(tr)>=12 and len(te):
   # Ridge to raw actual-minus-original, no unregularized intercept for an effect-only weather rule.
   fit=Ridge(alpha=20,fit_intercept=False).fit(X,tr.actual-tr[m])
   out[m]['rain_wind_exact']={'train_n':len(tr),'test_base':metric(te[m],te.actual,te.line),'test_adjust':metric(te[m]+fit.predict(x),te.actual,te.line),'coeff':fit.coef_.tolist()}
 return out
def main():
 global D,R
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument("--data-dir",type=Path,required=True)
 parser.add_argument("--repo",type=Path,default=R)
 parser.add_argument("--output",type=Path,required=True)
 args=parser.parse_args()
 D,R=args.data_dir,args.repo
 s=pd.read_parquet(D/'schedule.parquet');s=s[s.season.between(2018,2026)&(s.game_type=='REG')&s.home_score.notna()&s.away_score.notna()].copy()
 s.home_team=s.home_team.map(norm);s.away_team=s.away_team.map(norm)
 cols=['game_id','team','player_id','player_display_name','position','attempts','carries','targets','sacks_suffered','passing_epa','rushing_epa','passing_yards','rushing_yards','passing_interceptions','fumbles_lost_total']
 p=pd.concat([pd.read_parquet(f,columns=cols) for f in sorted(D.glob('player-*.parquet'))]);p.team=p.team.map(norm)
 for c in cols[5:]:p[c]=p[c].fillna(0)
 reports=defaultdict(list);coverage={}
 for f in sorted(D.glob('injury-*.parquet')):
  d=pd.read_parquet(f);year=int(f.stem[-4:]);coverage[str(year)]={'rows':len(d),'timestamped':int(d.date_modified.notna().sum()) if 'date_modified'in d else 0}
  for x in d.itertuples():
   if x.game_type!='REG' or not x.gsis_id:continue
   reports[(int(x.season),int(x.week),norm(x.team))].append((x.position,x.gsis_id,x.report_status,stamp(getattr(x,'date_modified',None))))
 f,exact,verified,audit=history_features(s,p,reports);print('feature rows',len(f),'exact archive with contexts',len(exact),'archive',len(verified),'audit',audit,flush=True)
 f=fit_context(fit_base(f),exact)
 study={k:compare(f,k) for k in ('pace','weather','injury')};o={'coverage':coverage,'exact_audit':audit,'research':study,'official':official_compare(f,exact,verified,study)}
 args.output.write_text(json.dumps(o,indent=2)+'\n');print(json.dumps(o,indent=2),flush=True)
if __name__=='__main__':main()
