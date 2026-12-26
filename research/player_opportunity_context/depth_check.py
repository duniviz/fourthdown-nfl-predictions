import pandas as pd,numpy as np,json,os
from pathlib import Path
from sklearn.linear_model import Ridge
P=Path(os.environ['FD_CONTEXT_WORKDIR']);B=pd.read_parquet(P/'replay.parquet');F=pd.read_parquet(P/'features.parquet')
D=B[B.season>=2025].merge(F,on=['game_id','player_id','market','season','week'],how='inner',validate='one_to_one')
scale=dict(zip(['passing_yards','attempts','completions','passing_tds','interceptions','rushing_yards','carries','rushing_tds','receiving_yards','receptions','receiving_tds','anytime_td'],[65,8,6,1.2,.8,30,6,.65,25,2.5,.6,.5]))
o={}
for m,g in D.groupby('market'):
 g=g.reset_index(drop=True);sc=scale[m];y=g.actual.to_numpy();c=g.core.to_numpy();z=(y-c)/sc
 av=g.rank_now.notna().to_numpy();train=((g.season==2025)&(g.week<=12)).to_numpy()&av;val=((g.season==2025)&(g.week>12)).to_numpy()&av;hold=(g.season>=2026).to_numpy()&av
 if min(train.sum(),val.sum(),hold.sum())<30:continue
 def feat(cols):
  a=g[cols].to_numpy(float);missing=~np.isfinite(a)
  med=np.nan_to_num(np.nanmedian(a[train],axis=0));a=np.where(missing,med,a)
  return np.c_[np.clip((a-med)/np.maximum(1e-6,a[train].std(axis=0)),-8,8),missing.astype(float)]
 cat=pd.get_dummies(g[['position','team','opponent']],dtype=float).to_numpy()
 x=np.c_[cat,g.home,g.core/sc,np.log1p(g.recent_volume),g.recent_output/sc,g.prior_error,np.log1p(g.prior_games),np.clip(g.opponent_ratio,0,4),g.week/18,feat(['recent_share','season_share','recent_pos_share','season_pos_share','volume_change','team_pos_share','rank_prior','rank_change'])]
 ctrl=Ridge(alpha=50).fit(x[train],z[train]).predict(x)
 A=np.c_[x,feat(['rank_now','rank_now_change'])]
 pred=Ridge(alpha=50).fit(A[train],z[train]).predict(A)
 q=c+np.where(av,np.clip((pred-ctrl)*sc,-.2*c,.2*c),0);q=np.clip(q,0,1) if m=='anytime_td' else np.maximum(q,0)
 err=lambda a: ((a-y)**2 if m=='anytime_td' else abs(a-y))
 e0,e=err(c),err(q)
 def stats(mask):
  a,b=e0[mask].mean(),e[mask].mean()
  return dict(n=int(mask.sum()),base=round(float(a),5),new=round(float(b),5),improvement=round(float(100*(a-b)/a),3))
 o[m]={'train':int(train.sum()),'2025_val':stats(val),'2026_onward_holdout':stats(hold)}
 print(m,o[m],flush=True)
(P/'depth-current-results.json').write_text(json.dumps(o,indent=2))
