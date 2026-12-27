"""Deterministic annual QBR artifact export. Never publishes or replaces production."""
import argparse,hashlib,json
from pathlib import Path
import numpy as np,pandas as pd
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge
from threadpoolctl import threadpool_limits
from qbr_xpass_totals import setup,rows_from
from inference import SCHEMA,BASE_NAMES,QBR_NAMES

def require_completed_latest(schedule,target):
    last=schedule[(schedule.season==target-1)&schedule.game_type.eq('REG')]
    expected=272 if target-1>=2021 else 256
    # Explicit known 2022 cancellation. Any future cancellation/ambiguity needs
    # a reviewed source exception rather than a silent partial-season train.
    if target-1==2022:expected=271
    finals=last[last.home_score.notna()&last.away_score.notna()]
    if len(finals)!=expected or finals.game_id.nunique()!=expected:
        raise ValueError(f"Prior regular season incomplete: {len(finals)} of {expected} completed games")

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--target-season',type=int,required=True);p.add_argument('--pbpdir',type=Path,required=True);p.add_argument('--qbr',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    if a.target_season<2022:p.error('At least four prior seasons needed')
    require_completed_latest(pd.read_parquet(a.pbpdir/'schedule.parquet'),a.target_season)
    sched,profile,qbc,pbc=setup(a.pbpdir,a.qbr,2018,a.target_season-1)
    train=[r for r in rows_from(sched,profile) if r['season']<a.target_season]
    if len(train)<200 or not any(r['season']==a.target_season-1 for r in train):raise ValueError('Latest completed training season missing')
    models={}
    with threadpool_limits(limits=2):
        for key in ('base','qbr'):
            m=make_pipeline(StandardScaler(),Ridge(alpha=100)).fit(np.array([r[key] for r in train]),[r['actual_total'] for r in train])
            scale=m.named_steps['standardscaler'];est=m.named_steps['ridge']
            models[key]={'mean':scale.mean_.tolist(),'scale':scale.scale_.tolist(),'coefs':est.coef_.tolist(),'intercept':float(est.intercept_)}
    out={'schema':SCHEMA,'target_season':a.target_season,'trained_through_season':a.target_season-1,'training_rows':len(train),'alpha':100,
        'feature_names':['week']+[f'{t}_{k}' for t in ('home','away') for k in BASE_NAMES]+[f'{t}_{k}' for t in ('home','away') for k in QBR_NAMES],
        'models':models,'source_sha256':{x.name:hashlib.sha256(x.read_bytes()).hexdigest() for x in [a.qbr,a.pbpdir/'schedule.parquet',*[a.pbpdir/f'pbp-{y}.parquet' for y in range(2018,a.target_season)]]},
        'notes':'Annual research artifact; requires review and explicit promotion; no production writes or game-day retraining.'}
    a.output.write_text(json.dumps(out,indent=2)+'\n');print('Exported annual research QBR artifact',a.target_season,len(train),'prior-season games')
if __name__=='__main__':main()
