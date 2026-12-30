"""Research-only NFL props temporal replay; never requests odds or alters forecasts.

Run from repository root with CatBoost, LightGBM and XGBoost CPU installed.
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 python -m research.nfl_tree_models.props
"""
import pandas as pd, numpy as np, json
from sklearn.linear_model import Ridge
from sklearn.ensemble import RandomForestRegressor,HistGradientBoostingRegressor
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from xgboost import XGBRegressor
from catboost import CatBoostRegressor
from lightgbm import LGBMRegressor
import catboost,lightgbm,xgboost
print('versions',catboost.__version__,lightgbm.__version__,xgboost.__version__,flush=True)
def models(count=False):
 n=80 if count else 100; leaf=8 if count else 15
 return {'ridge':make_pipeline(StandardScaler(),Ridge(alpha=100)),
 'RF':RandomForestRegressor(n_estimators=n,max_depth=4 if count else 5,min_samples_leaf=leaf,random_state=42,n_jobs=1),
 'GB':HistGradientBoostingRegressor(max_iter=n,max_leaf_nodes=7 if count else 9,min_samples_leaf=8 if count else 25,l2_regularization=20,random_state=42),
 'XGB':XGBRegressor(n_estimators=n,max_depth=3,learning_rate=.05,min_child_weight=leaf,reg_lambda=20,random_state=42,n_jobs=1,tree_method='hist'),
 'CatBoost':CatBoostRegressor(iterations=n,depth=3,learning_rate=.05,l2_leaf_reg=20,random_seed=42,thread_count=1,verbose=False,allow_writing_files=False),
 'LightGBM':LGBMRegressor(n_estimators=n,max_depth=3,num_leaves=7 if count else 8,learning_rate=.05,min_child_samples=leaf,reg_lambda=20,random_state=42,n_jobs=1,verbosity=-1)}
def evaluate(tr,va,features,count=False):
 x,y=tr[features].to_numpy(),tr.actual.to_numpy(); xx,yy=va[features].to_numpy(),va.actual.to_numpy()
 errors={'baseline':round(float(np.mean(np.abs(xx[:,0]-yy))),3)}
 for k,m in models(count).items():
  m.fit(x,y); pred=np.maximum(0,m.predict(xx)); errors[k]=round(float(np.mean(np.abs(pred-yy))),3)
 return errors
p=pd.read_csv('data/ml-card-training.csv.gz');p.recent_volume=p.recent_volume.round(1)
for season in [2025,2026]:
 for market,t in p.groupby('market'):
  for short,features in [('base',['new','week']),('form',['new','old','prior_games','recent_volume','recent_yards','week'])]:
   tr=t[t.season<season];va=t[t.season==season]
   print(json.dumps([season,market,short,len(tr),len(va),evaluate(tr,va,features)]),flush=True)
from datetime import datetime
from collections import Counter
sh=json.load(open('data/weekly-shadow-forecasts.json'))['rows'];pr=json.load(open('data/player-results.json'))['rows']
def k(r):return tuple(str(r.get(x)) for x in ('game_id','player_id','stat_key'))
def dt(v):
 try:return datetime.fromisoformat(v.replace('Z','+00:00'))
 except:return
ac={};conflicts=set()
for r in pr:
 if r.get('dnp') or r.get('played') is False or r.get('actual') is None:continue
 key=k(r)
 if key in ac and r['actual']!=ac[key]:conflicts.add(key)
 ac[key]=r['actual']
for key in conflicts:ac.pop(key,None)
ident=Counter(k(r) for r in sh if r.get('model')=='live')
rows=[]
for r in sh:
 if r.get('model')!='live' or ident[k(r)]!=1 or r.get('stat_key') not in ['attempts','carries','completions','receptions'] or k(r) not in ac or not dt(r.get('kickoff_utc')) or not dt(r.get('predicted_at_utc')) or dt(r['kickoff_utc'])<=dt(r['predicted_at_utc']):continue
 season,week=map(int,r['game_id'].split('_')[:2])
 if r.get('projection') is not None:rows.append({'season':season,'week':week,'market':r['stat_key'],'new':float(r['projection']),'actual':float(ac[k(r)])})
c=pd.DataFrame(rows)
for cutoff in [14,15,16]:
 for market,t in c.groupby('market'):
  tr=t[t.week<cutoff];va=t[t.week==cutoff]
  print(json.dumps([2026,'count',market,cutoff,len(tr),len(va),evaluate(tr,va,['new','week'],True)]),flush=True)
