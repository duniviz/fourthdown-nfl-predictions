import pandas as pd,numpy as np,json,os
from pathlib import Path
from sklearn.linear_model import Ridge
from sklearn.ensemble import HistGradientBoostingRegressor
from safeguards import chronological_masks
P=Path(os.environ['FD_CONTEXT_WORKDIR'])
END=int(os.environ['FD_CONTEXT_END'])
B=pd.read_parquet(P/'replay.parquet')
F=pd.read_parquet(P/'features.parquet')
keys=['game_id','player_id','market','season','week']
D=B[B.season>=2021].merge(F,on=keys,how='inner',validate='one_to_one')
scales=dict(zip(['passing_yards','attempts','completions','passing_tds','interceptions','rushing_yards','carries','rushing_tds','receiving_yards','receptions','receiving_tds','anytime_td'],[65,8,6,1.2,.8,30,6,.65,25,2.5,.6,.5]))
groups={'expected':['ep_game','diff_game','ep_rate','diff_rate','ep_vol','ep_n','ep_active'],
'role':['recent_share','season_share','recent_pos_share','season_pos_share','volume_change','team_pos_share','rank_prior','rank_change'],
'matchup':['opp_pos_recent','opp_pos_season']}
report={};preds=[]
for m,g in D.groupby('market',sort=True):
 g=g.reset_index(drop=True);sc=scales[m];y=g.actual.to_numpy();c=g.core.to_numpy();z=(y-c)/sc
 train=(g.season<=2023).to_numpy();val=(g.season==2024).to_numpy()
 # no new features: same context/control as earlier tests
 cats=pd.get_dummies(g[['position','team','opponent']],dtype=float).to_numpy()
 x=np.c_[cats,g.home,g.core/sc,np.log1p(g.recent_volume),g.recent_output/sc,g.prior_error,np.log1p(g.prior_games),np.clip(g.opponent_ratio,0,4),g.week/18]
 # feature scale with training-only medians/std. Missing and real zero distinguished.
 def feat(cols):
  A=g[cols].to_numpy(float);missing=~np.isfinite(A)
  med=np.nanmedian(A[train],axis=0);med=np.nan_to_num(med)
  A=np.where(missing,med,A)
  sigma=np.maximum(1e-6,A[train].std(axis=0))
  return np.c_[np.clip((A-med)/sigma,-8,8),missing.astype(float)]
 X={k:feat(v) for k,v in groups.items()}
 opts={};fulls={};controlset={}
 def clip(v):return np.clip(v,0,1) if m=='anytime_td' else np.maximum(v,0)
 def err(v):return (v-y)**2 if m=='anytime_td' else np.abs(v-y)
 for method in ['ridge','tree']:
  def fit(A,mask=train):
   model=Ridge(alpha=50) if method=='ridge' else HistGradientBoostingRegressor(max_iter=65,max_leaf_nodes=15,min_samples_leaf=90,l2_regularization=8,random_state=42,learning_rate=.045,early_stopping=False)
   model.fit(A[mask],z[mask]);return model.predict(A)
  control=fit(x);controlset[method]=clip(c+control*sc)
  for subset in [('expected',),('role',),('matchup',),('expected','role'),('expected','matchup'),('role','matchup'),('expected','role','matchup')]:
   key='+'.join(subset)+'_'+method
   pred=fit(np.c_[x,*[X[k] for k in subset]])
   # isolated incremental correction, capped to 20% of baseline or 0.1 for binary TD prob
   cap=np.maximum(.02, .20*c)
   ad=np.clip((pred-control)*sc,-cap,cap)
   # an expected-only change requires actual past expected data
   if subset==('expected',):ad=np.where(g.ep_game.notna(),ad,0)
   opts[key]=clip(c+ad)
   fulls[key]=clip(c+pred*sc)
 e0=err(c);es={k:err(p) for k,p in opts.items()}
 def scores(a,b):return [round(float(a.mean()),5),round(float(b.mean()),5),round(float(100*(a.mean()-b.mean())/max(.0000001,a.mean())),3)]
 choice=min(es,key=lambda k:es[k][val].mean());choice=choice if es[choice][val].mean()<e0[val].mean() else 'none'
 p=opts[choice] if choice!='none' else c;e=err(p)
 r={'selected':choice,'blocks':{},'variants':{},'full_vs_control':{}}
 for yr in range(2024,END+1):
  b=(g.season==yr).to_numpy()
  if not b.any():continue
  r['blocks'][yr]={'n':int(b.sum()),'scores':scores(e0[b],e[b]),'expected_available':int((b&g.ep_game.notna().to_numpy()).sum()),'depth_prior_available':int((b&g.rank_prior.notna().to_numpy()).sum())}
  r['variants'][yr]={k:scores(e0[b],v[b]) for k,v in es.items()}
  r['full_vs_control'][yr]={k:scores(err(controlset[k.split('_')[-1]])[b],err(v)[b]) for k,v in fulls.items()}
 # Fresh weekly research refit, using the 2024-selected candidate and no current-week outcomes.
 # This is a separately labeled historical screen, not a prospectively frozen prediction.
 r['recent_weekly_refit']=[]
 if choice!='none':
  selected_groups, selected_method=choice.rsplit('_',1)
  subset=selected_groups.split('+')
  matrix=np.c_[x,*[X[k] for k in subset]]
  pairs=sorted(set(zip(g.season,g.week)))[-4:]
  for season,week in pairs:
   earlier,block=chronological_masks(g.season,g.week,season,week)
   if earlier.sum()<100 or not block.any():continue
   def refit(A):
    model=Ridge(alpha=50) if selected_method=='ridge' else HistGradientBoostingRegressor(max_iter=65,max_leaf_nodes=15,min_samples_leaf=90,l2_regularization=8,random_state=42,learning_rate=.045,early_stopping=False)
    model.fit(A[earlier],z[earlier]);return model.predict(A)
   delta=np.clip((refit(matrix)-refit(x))*sc,-np.maximum(.02,.20*c),np.maximum(.02,.20*c))
   if subset==['expected']:delta=np.where(g.ep_game.notna(),delta,0)
   estimate=clip(c+delta)
   r['recent_weekly_refit'].append({'season':int(season),'week':int(week),'training_rows':int(earlier.sum()),'paired_rows':int(block.sum()),'scores':scores(e0[block],err(estimate)[block])})
 else:
  r['recent_weekly_refit_status']='baseline_retained_on_2024_validation'
 report[m]=r
 g['chosen']=choice;g['candidate']=p;g['correction']=p-c
 preds.append(g[g.season>=2024][keys+['position','actual','core','candidate','correction','chosen']])
 print(m,choice,r['blocks'],flush=True)
(P/'results.json').write_text(json.dumps(report,indent=2))
pd.concat(preds).to_parquet(P/'test_predictions.parquet',index=False)
print('DONE rows',len(D),'players',D.player_id.nunique(),flush=True)
