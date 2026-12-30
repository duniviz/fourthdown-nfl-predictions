"""Research-only held-out scoring benchmark. Run from repository root via python -m research.nfl_tree_models.scoring --data-dir <nflverse cache> --output <local csv>. No odds requests."""
import sys,os
os.environ['OMP_NUM_THREADS']='2'
os.environ['OPENBLAS_NUM_THREADS']='2'
import argparse,inspect
from tools import nfl_ml_totals_features as f
a=argparse.ArgumentParser();a.add_argument('--data-dir',required=True);a.add_argument('--output',required=True);args=a.parse_args()
import numpy as np,pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.ensemble import HistGradientBoostingRegressor,GradientBoostingRegressor
from catboost import CatBoostRegressor
from lightgbm import LGBMRegressor
src=inspect.getsource(f.build_features)
original=src
src=src.replace('actual=g.home_score+g.away_score,line=g.total_line,','actual=g.home_score+g.away_score,margin=g.home_score-g.away_score,margin_base=(H[0]+A[8]-A[0]-H[8])/2,spread=g.spread_line,line=g.total_line,')
if src==original:raise ValueError('Feature builder no longer matches the archived benchmark')
exec(src,f.__dict__)
rows=f.build_features(*f.load_inputs(args.data_dir))
print(rows.groupby('season').actual.count(),flush=True)
def make(name):
    if name=='ridge': return make_pipeline(StandardScaler(),Ridge(alpha=30))
    if name=='GB': return GradientBoostingRegressor(loss='squared_error',n_estimators=80,max_depth=2,learning_rate=.035,random_state=42)
    if name=='HGB': return HistGradientBoostingRegressor(max_iter=80,max_depth=3,learning_rate=.04,l2_regularization=10,random_state=42)
    if name=='CatBoost': return CatBoostRegressor(iterations=100,depth=3,learning_rate=.035,l2_leaf_reg=10,verbose=False,thread_count=2,random_seed=42,allow_writing_files=False)
    if name=='LightGBM': return LGBMRegressor(n_estimators=100,max_depth=3,num_leaves=7,learning_rate=.035,min_child_samples=40,reg_lambda=10,verbosity=-1,n_jobs=2,random_state=42)
names=['ridge','GB','HGB','CatBoost','LightGBM']
out=[]
for (y,w),g in rows[(rows.season>=2025)&rows.actual.notna()].groupby(['season','week']):
    prior=rows[((rows.season<y)|((rows.season==y)&(rows.week<w)))&(rows.season>=2021)&rows.actual.notna()]
    g=g.copy()
    for target,base,features in [('actual','base',f.FEATURES),('margin','margin_base',f.FEATURES+['margin_base'])]:
        for name in names:
            model=make(name); model.fit(prior[features],prior[target]-prior[base])
            g[target+'_'+name]=g[base]+model.predict(g[features])
    out.append(g)
    print(y,w,len(g),flush=True)
z=pd.concat(out)
z.to_csv(args.output,index=False)
for y,g in z.groupby('season'):
    print('season',y,'n',len(g))
    t=g[g.line.notna()&(g.actual!=g.line)]
    m=g[g.spread.notna()&(g.margin!=g.spread)]
    win=g[g.margin!=0]
    for c in ['base','ppp']+['actual_'+n for n in names]:
        print(c,'total_mae',round(abs(g[c]-g.actual).mean(),3),'hits',sum((t[c]>t.line)==(t.actual>t.line)),len(t))
    for c in ['margin_base']+['margin_'+n for n in names]:
        print(c,'margin_mae',round(abs(g[c]-g.margin).mean(),3),'winner_hits',sum((win[c]>0)==(win.margin>0)),len(win),'ATS',sum((m[c]>m.spread)==(m.margin>m.spread)),len(m))
