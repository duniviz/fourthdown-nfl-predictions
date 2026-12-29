"""Research-only prior-week drive and contextual feature ablation. No live data writes."""
import argparse,json,re,itertools
from pathlib import Path
from collections import defaultdict
import numpy as np,pandas as pd
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline

COL='game_id season week season_type home_team away_team posteam defteam play_id fixed_drive qtr play_type pass_attempt rush_attempt sack complete_pass pass_touchdown rush_touchdown passer_player_id rusher_player_id receiver_player_id passing_yards rushing_yards receiving_yards total_home_score total_away_score home_score away_score spread_line total_line yardline_100 down ydstogo game_seconds_remaining score_differential drive_time_of_possession drive_start_yard_line air_yards yards_after_catch qb_hit pass_location run_location shotgun no_huddle cpoe epa'.split()
# Groups: drive field position/finishing, score/down/distance, pressure/efficiency,
# player red-zone share. Red-zone and field position are shared with the team.
BASE=['points','plays','attempts','carries','completions','passing_yards','rushing_yards','epa']
GROUPS={'drive':['drives','start_yardline','drive_secs','redplays','redpass','redrush','redtd','avg_yardline'],
        'script':['neutral_att','trail_att','lead_run','third_att','third_success','long_att','no_huddle'],
        'pressure':['dropbacks','qb_hits','sacks','air','yac','cpoe','shortpass','deep_pass']}
PB=['count','yards','comp','td']
PG={'drive':['red_count','red_td','goal_count','yardline'], 'script':['neutral','trailing','leading','third','long','hurry'], 'pressure':['hits','air','yac','cpoe','deep']}
MARKETS={'pass':['attempts','passing_yards','completions','passing_tds'],'rush':['carries','rushing_yards',None,'rushing_tds'],'rec':['targets','receiving_yards','receptions','receiving_tds']}
def prepare(data,through=2026,cutoff_week=None):
 teams=[];players=[];source_games=0
 for year in range(2021,through+1):
  p=pd.read_parquet(data/f'{year}.parquet',columns=COL)
  limit=(cutoff_week-1 if cutoff_week is not None else 16) if year==through else 18
  p=p[p.season_type.eq('REG') & (p.week<=limit)].sort_values(['game_id','play_id'])
  # Reconcile final home and away totals with observed scoreboard. Only complete games.
  g=p.groupby('game_id').agg(home=('home_team','first'),away=('away_team','first'),year=('season','first'),week=('week','first'),hs=('home_score','max'),aws=('away_score','max'),last_h=('total_home_score','last'),last_a=('total_away_score','last'),q=('qtr','max'),spread=('spread_line','first'),total=('total_line','first')).reset_index()
  g=g[(g.hs==g.last_h)&(g.aws==g.last_a)&(g.q>=4)].copy()
  source_games+=len(g)
  p=p[p.game_id.isin(g.game_id)&p.posteam.notna()&p.defteam.notna()]
  # Drive columns are observed only for past games. Use drive start coordinates
  # from first scrimmage play, avoiding string team code conversion.
  z=p[p.play_type.isin(['pass','run','qb_kneel','qb_spike'])].copy()
  z['plays']=1.;z['attempts']=(z.pass_attempt.eq(1)&~z.sack.eq(1)).astype(float)
  z['carries']=z.rush_attempt.eq(1).astype(float);z['completions']=z.attempts*z.complete_pass.fillna(0)
  z['dropbacks']=z.attempts+z.sack.fillna(0);z['qb_hits']=z.qb_hit.fillna(0);z['sacks']=z.sack.fillna(0)
  for c in ['passing_yards','rushing_yards','receiving_yards','epa','air_yards','yards_after_catch','cpoe']:z[c]=z[c].fillna(0.)
  z['red']=(z.yardline_100<=20).astype(float);z['goal']=(z.yardline_100<=5).astype(float)
  z['redplays']=z.red;z['redpass']=z.red*z.attempts;z['redrush']=z.red*z.carries
  z['redtd']=z.red*(z.pass_touchdown.fillna(0)+z.rush_touchdown.fillna(0))
  z['avg_yardline']=z.yardline_100.fillna(50)
  z['neutral']=(z.score_differential.abs()<=8)&(z.qtr<=3);z['trailing']=z.score_differential<-7;z['leading']=z.score_differential>7
  z['third']=z.down.eq(3);z['long']=z.ydstogo>=8;z['hurry']=z.no_huddle.fillna(0)
  z['neutral_att']=z.attempts*z.neutral;z['trail_att']=z.attempts*z.trailing;z['lead_run']=z.carries*z.leading
  z['third_att']=z.third.astype(float);z['third_success']=z.third*(z.epa>0);z['long_att']=z.attempts*z.long
  z['air']=z.air_yards*z.attempts;z['yac']=z.yards_after_catch*z.completions;z['shortpass']=(z.air_yards<10)*z.attempts;z['deep_pass']=(z.air_yards>=15)*z.attempts
  z['no_huddle']=z.hurry
  key=['game_id','posteam']; cols=[c for c in BASE+sum(GROUPS.values(),[]) if c not in ['points','drives','start_yardline','drive_secs','avg_yardline']]
  ag=z.groupby(key)[cols].sum()
  ag['avg_yardline']=z.groupby(key).avg_yardline.mean()
  dr=z[z.fixed_drive.notna()].groupby(key+['fixed_drive']).agg(start_yardline=('yardline_100','first'),first=('game_seconds_remaining','first'),last=('game_seconds_remaining','last')).reset_index()
  dr['drive_secs']=(dr['first']-dr['last']).clip(0,900)
  dt=dr.groupby(key).agg(drives=('fixed_drive','count'),start_yardline=('start_yardline','mean'),drive_secs=('drive_secs','mean'))
  ag=ag.join(dt).reset_index().merge(g,on='game_id')
  ag['points']=np.where(ag.posteam==ag.home,ag.hs,ag.aws)
  ag['opp']=np.where(ag.posteam==ag.home,ag.away,ag.home)
  ag['homeflag']=(ag.posteam==ag.home).astype(float)
  teams.append(ag)
  for role,identity,mask in [('pass','passer_player_id',z.attempts>0),('rush','rusher_player_id',z.carries>0),('rec','receiver_player_id',(z.attempts>0)&z.receiver_player_id.notna())]:
   x=z[mask&z[identity].notna()].copy()
   x['count']=1.;x['yards']=x[{'pass':'passing_yards','rush':'rushing_yards','rec':'receiving_yards'}[role]]
   x['comp']=x.completions if role!='rush' else 0.
   x['td']=x['rush_touchdown' if role=='rush' else 'pass_touchdown'].fillna(0)
   x['red_count']=x.red;x['red_td']=x.red*x.td;x['goal_count']=x.goal;x['yardline']=x.avg_yardline;x['hits']=x.qb_hits;x['deep']=x.deep_pass
   xx=x.groupby(['game_id','posteam',identity])[PB+sum(PG.values(),[])].sum().reset_index().rename(columns={identity:'pid'})
   xx['role']=role;players.append(xx.merge(g[['game_id','year','week']],on='game_id'))
  print('loaded',year,source_games,flush=True)
 t=pd.concat(teams,ignore_index=True);p=pd.concat(players,ignore_index=True)
 return t,p,source_games

def lag(df,keys,fields):
 df=df.sort_values(keys+['year','week','game_id']).reset_index(drop=True).copy()
 group=df.groupby(keys,sort=False)
 shifted=group[fields].shift()
 ew=shifted.groupby([df[k] for k in keys],sort=False).ewm(alpha=.23,min_periods=3,adjust=True).mean()
 ew.index=ew.index.droplevel(list(range(len(keys))))
 for col in fields:df['prev_'+col]=ew[col].reindex(df.index)
 df['prior_n']=group.cumcount()
 df['prev_clock']=group['clock'].shift()
 return df

def features(t,p):
 t=t.copy();t['clock']=t.year*18+t.week
 f=BASE+sum(GROUPS.values(),[])
 # defense aggregates are the opponent offense's previous games vs this defense.
 offense=lag(t,['posteam'],f);defense=lag(t,['opp'],f)
 d=defense[['game_id','opp']+['prev_'+c for c in f]].rename(columns={'opp':'posteam',**{'prev_'+c:'def_'+c for c in f}})
 t=offense.merge(d,on=['game_id','posteam'],validate='one_to_one')
 # own offense + current opposing defense prior profiles, not own defense.
 cols=['game_id','posteam']+['def_'+c for c in f]
 lookup=t[cols].rename(columns={'posteam':'opp',**{'def_'+c:'opp_'+c for c in f}})
 t=t.merge(lookup,on=['game_id','opp'],validate='one_to_one')
 t=t[t.prior_n>=3].copy()
 t['base_mean']=(t.prev_points+t.opp_points)/2+(t.homeflag-.5)*1.2
 p=p.copy();p['clock']=p.year*18+p.week
 p=lag(p,['posteam','pid','role'],PB+sum(PG.values(),[]))
 # Prior appearances only; evaluation conditional on current opportunity.
 p=p[(p.prior_n>=3)&(p.clock-p.prev_clock<=2)].copy()
 p=p.rename(columns={'prev_'+c:'player_'+c for c in PB+sum(PG.values(),[])})
 p=p.merge(t[['game_id','posteam','homeflag','base_mean']+['prev_'+c for c in f]+['opp_'+c for c in f]],on=['game_id','posteam'],suffixes=('_player','_team'),validate='many_to_one')
 return t,p

def fit_grid(frame,target,baseline,basecols,groups):
 a=frame[target].to_numpy(float);prior=frame[baseline].to_numpy(float)
 out={'baseline':prior};train=(frame.year<=2023).to_numpy();tune=(frame.year==2024).to_numpy()
 # Same eligible rows and fixed training and tuning dates, use 50% or full fit.
 for n in range(len(groups)+1):
  for subset in itertools.combinations(groups,n):
   cols=basecols+sum((groups[k] for k in subset),[])
   x=frame[cols].replace([np.inf,-np.inf],np.nan).fillna(0).to_numpy(float)
   name='+'.join(subset) or 'base_features'
   pred=make_pipeline(StandardScaler(),Ridge(alpha=40)).fit(x[train],(a-prior)[train]).predict(x)+prior
   if target!='yards':pred=np.maximum(0,pred)
   out[name]=pred;out[name+'@50']=(pred+prior)/2
 chosen=min(out,key=lambda k:np.mean(abs(a[tune]-out[k][tune])))
 result={}
 for yr in (2024,2025,2026):
  mask=(frame.year==yr).to_numpy()
  result[yr]={k:round(float(np.mean(abs(a[mask]-v[mask]))),5) for k,v in out.items()}
 return chosen,out,result

def score_grid(t,p):
 report={'method':'Prior-week 2021–23 training, 2024 selection, untouched 2025–26; Ridge alpha40 residual to simple historical baseline, all feature subsets including 50% blends. Historical tests conditional on observed player opportunities. Not exact deployed model replay.','groups':{'team':GROUPS,'player':PG},'player':{},'team':{}}
 base=['prev_'+c for c in BASE]+['opp_'+c for c in BASE]+['homeflag']
 tg={k:['prev_'+c for c in v]+['opp_'+c for c in v] for k,v in GROUPS.items()}
 tt=t.dropna(subset=['base_mean']).copy()
 ch,out,r=fit_grid(tt,'points','base_mean',base,tg)
 tt['selected']=out[ch]
 report['team']={'chosen':ch,'team_mae':r,'markets':{}}
 for y,g in tt[tt.year>=2024].groupby('year'):
  h=g.pivot(index='game_id',columns='homeflag',values=['points','base_mean','selected']).dropna()
  q=g.groupby('game_id').first().reindex(h.index)
  rr={}
  for k in ['base_mean','selected']:
   a=h.points.sum(1);m=h.points[1.]-h.points[0.];b=h[k].sum(1);n=h[k][1.]-h[k][0.]
   rr[k]={}
   for typ,actual,pred,line in [('winner',m,n,0.),('spread',m,n,q.spread),('total',a,b,q.total)]:
    ok=(actual!=line)&(pred!=line)&np.isfinite(line)
    rr[k][typ]={'hits':int((((actual-line)*(pred-line)>0)&ok).sum()),'decisions':int(ok.sum()),'mae':round(float(abs(actual-pred).mean()),4)}
  report['team']['markets'][int(y)]=rr
 frames=[]
 for role,markets in MARKETS.items():
  g=p[p.role==role].copy()
  for c,m in zip(PB,markets):
   if not m:continue
   prior='player_'+c
   use=g.dropna(subset=[prior]).copy()
   # Player count/yard/TD priors, team opponent profile, and historical
   # player-specific red-zone, game script and pressure depth.
   pb=['player_'+x for x in PB]+base
   pg={k:tg[k]+['player_'+x for x in PG[k]] for k in PG}
   ch,out,r=fit_grid(use,c,prior,pb,pg)
   use['market']=m;use['actual']=use[c];use['baseline']=use[prior];use['selected']=out[ch]
   frames.append(use[['game_id','year','week','pid','market','actual','baseline','selected']])
   if m=='rushing_yards' and ch=='drive+script+pressure@50':
    cols=pb+sum((pg[k] for k in ('drive','script','pressure')),[])
    x=use[cols].replace([np.inf,-np.inf],np.nan).fillna(0).to_numpy(float)
    train=(use.year<=2023).to_numpy();res=use[c].to_numpy(float)-use[prior].to_numpy(float)
    mdl=make_pipeline(StandardScaler(),Ridge(alpha=40)).fit(x[train],res[train])
    sc,rg=mdl.steps[0][1],mdl.steps[1][1]
    report['rushing_artifact']={'version':'rushing-drive-context-v1','training_through':2023,'selection_season':2024,'blend':.5,'cap':6.,'features':cols,'mean':sc.mean_.tolist(),'scale':sc.scale_.tolist(),'coef':rg.coef_.tolist(),'intercept':float(rg.intercept_),'training_rows':int(train.sum())}
    report['rushing_capped_holdout']={}
    for y,z in use.groupby('year'):
     if y>=2024:
      candidate=z[prior]+(z.selected-z[prior]).clip(-6,6)
      report['rushing_capped_holdout'][int(y)]={'n':len(z),'baseline_mae':float(abs(z[c]-z[prior]).mean()),'capped_mae':float(abs(z[c]-candidate).mean())}

   report['player'][m]={'chosen':ch,'mae':r,'counts':{int(y):len(x) for y,x in use.groupby('year')}}
   print('scored',m,ch,flush=True)
 return report,tt,pd.concat(frames,ignore_index=True)

def replay(t,p,weekly,roster):
 norm=lambda x:re.sub(r'[^a-z0-9]','',str(x).lower())
 ids=defaultdict(set)
 for x in pd.read_csv(roster,low_memory=False).dropna(subset=['display_name','gsis_id']).itertuples():ids[norm(x.display_name)].add(x.gsis_id)
 props=p[p.year==2026].set_index(['game_id','pid','market'])
 teams=t[t.year==2026].set_index('game_id');r=[]
 for w in json.load(open(weekly))['weeks']:
  if w['season']!=2026:continue
  for m in w['markets']:
   for d in m.get('details',[]):
    if d.get('evidence_source')!='official_lock' or d.get('dk_line') is None:continue
    gid=d['game_id'];k=m['market']
    if k in ('game_total','game_margin_home'):
     if gid not in teams.index:continue
     a=teams.loc[gid].sort_values('homeflag')
     if len(a)!=2:continue
     sign=np.array([-1,1]) if k=='game_margin_home' else np.ones(2)
     actual=np.dot(a.points,sign);b=np.dot(a.base_mean,sign);v=np.dot(a.selected,sign)
     line=float(d['dk_line'])*(-1 if k=='game_margin_home' else 1)
    else:
     cand=ids[norm(d['label'])]
     if len(cand)!=1:continue
     x=(gid,next(iter(cand)),k)
     if x not in props.index:continue
     a=props.loc[x]
     if isinstance(a,pd.DataFrame):continue
     actual=a.actual;b=a.baseline;v=a.selected;line=float(d['dk_line'])
    if abs(actual-d['actual'])>1e-8:continue
    r.append(dict(market=k,actual=actual,line=line,regular=d['regular'],ml=d['ml'],regular_candidate=d['regular']+(v-b),ml_candidate=d['ml']+(v-b),regular_capped=round(max(0.,d['regular']+min(6,max(-6,v-b))),1),standalone=v))
 out={}
 for m,g in pd.DataFrame(r).groupby('market'):
  mm={};g=g[g.actual!=g.line]
  for k in ['regular','ml']:
   v=g[(g[k]!=g.line)&(g[k+'_candidate']!=g.line)]
   mm[k]={'n':len(v),'hits':int(((v.actual-v.line)*(v[k]-v.line)>0).sum()),'new_hits':int(((v.actual-v.line)*(v[k+'_candidate']-v.line)>0).sum()),'mae':round(float(abs(v.actual-v[k]).mean()),4),'new_mae':round(float(abs(v.actual-v[k+'_candidate']).mean()),4)}
  if m=='rushing_yards':
   v=g[(g.regular!=g.line)&(g.regular_capped!=g.line)]
   mm['regular_cap6']={'n':len(v),'hits':int(((v.actual-v.line)*(v.regular-v.line)>0).sum()),'new_hits':int(((v.actual-v.line)*(v.regular_capped-v.line)>0).sum()),'mae':round(float(abs(v.actual-v.regular).mean()),4),'new_mae':round(float(abs(v.actual-v.regular_capped).mean()),4)}
  out[m]=mm
 return out
if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('--data',type=Path,required=True);ap.add_argument('--out',type=Path,required=True);ap.add_argument('--roster',type=Path,required=True);ap.add_argument('--weekly',type=Path,default=Path('data/weekly-card-comparison.json'));a=ap.parse_args()
 t,p,n=prepare(a.data);t,p=features(t,p);r,t,p=score_grid(t,p);r['source_games']=n;r['exact_saved_counterfactual']=replay(t,p,a.weekly,a.roster);a.out.write_text(json.dumps(r,indent=2)+'\n')
