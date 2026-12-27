"""Fit the exact season-forward QBR delta artifact and verify stdlib inference."""
import argparse,json,hashlib
from pathlib import Path
from datetime import datetime,timezone,timedelta
import numpy as np
import pandas as pd
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge
from threadpoolctl import threadpool_limits
from qbr_xpass_totals import setup,rows_from
from inference import build_profiles,context,predict_delta,SCHEMA,BASE_NAMES,QBR_NAMES,team

def main():
    p=argparse.ArgumentParser();p.add_argument('--pbpdir',type=Path,required=True);p.add_argument('--qbr',type=Path,required=True);p.add_argument('--artifact',type=Path,required=True);p.add_argument('--verified',type=Path,required=True);p.add_argument('--live',type=Path);p.add_argument('--now',default='2026-12-27T22:30:00+00:00');a=p.parse_args()
    now=datetime.fromisoformat(a.now);season=2026
    sched,features,qbc,pbc=setup(a.pbpdir,a.qbr);samples=rows_from(sched,features)
    train=[r for r in samples if r['season']<season];test=[r for r in samples if r['season']==season]
    models={};fitted={}
    with threadpool_limits(limits=2):
        for key in ('base','qbr'):
            m=make_pipeline(StandardScaler(),Ridge(alpha=100)).fit(np.array([r[key] for r in train]),[r['actual_total'] for r in train])
            scale=m.named_steps['standardscaler'];est=m.named_steps['ridge']
            models[key]={'mean':scale.mean_.tolist(),'scale':scale.scale_.tolist(),'coefs':est.coef_.tolist(),'intercept':float(est.intercept_)}
            fitted[key]=m
    artifact={'schema':SCHEMA,'target_season':season,'trained_through_season':season-1,'training_rows':len(train),'alpha':100,
      'feature_names':['week']+[f'{t}_{k}' for t in ('home','away') for k in BASE_NAMES]+[f'{t}_{k}' for t in ('home','away') for k in QBR_NAMES],
      'models':models,'source_sha256':{x.name:hashlib.sha256(x.read_bytes()).hexdigest() for x in [a.qbr,a.pbpdir/'schedule.parquet',*[a.pbpdir/f'pbp-{y}.parquet' for y in range(2018,season)]]},
      'notes':'Research artifact only. Extra QBR delta is relative to the matched rich Ridge baseline. Not an authorized standalone replacement or automatically active overlay.'}
    a.artifact.write_text(json.dumps(artifact,indent=2)+'\n')
    # Exact self-contained stdlib inference on current-season reconstructed holdout vectors.
    schedule=pd.read_parquet(a.pbpdir/'schedule.parquet');schedule=schedule[schedule.season.eq(season)].to_dict('records')
    cols=['game_id','posteam','defteam','play_type','epa','success','cpoe','yardline_100','passer_player_id','rusher_player_id','total_home_score','total_away_score']
    pbp=pd.read_parquet(a.pbpdir/f'pbp-{season}.parquet',columns=cols).to_dict('records')
    q=pd.read_parquet(a.qbr);q=q[q.season.eq(season)].to_dict('records')
    profiles=build_profiles(schedule,pbp,q,season,19);byid={g['game_id']:g for g in schedule}
    max_vector=0.;max_pred=0.
    with threadpool_limits(limits=2):
        for r in test:
            v,e=context(byid[r['game_id']],schedule,profiles,require_latest=False)
            assert v is not None,(r['game_id'],e)
            max_vector=max(max_vector,float(np.max(abs(np.array(v)-np.array(r['qbr'])))))
            pred=predict_delta(artifact,v,season)
            for k in ('base','qbr'):
                direct=fitted[k].predict(np.asarray([r[k]]))[0]
                max_pred=max(max_pred,abs(direct-pred[k]))
    assert max_vector<1e-9 and max_pred<1e-9,(max_vector,max_pred)
    # Prospective calculation only for future game kickoffs; no simulated or saved lock writes.
    def kick(g):
        try:return pd.Timestamp(g['gameday']+' '+g['gametime'],tz='America/New_York').tz_convert('UTC').to_pydatetime()
        except (TypeError,ValueError):return None
    upcoming=[s for s in schedule if s.get('game_type')=='REG' and (k:=kick(s)) and k>=now+timedelta(minutes=30) and pd.isna(s.get('home_score')) and pd.isna(s.get('away_score'))]
    week=min(int(g['week']) for g in upcoming)
    profiles=build_profiles(schedule,pbp,q,season,week)
    live=json.loads(a.live.read_text()) if a.live else {};bylive={g['game_id']:g for g in live.get('games',[])}
    future=[]
    for s in sorted(upcoming,key=kick):
        if int(s['week'])!=week:continue
        v,e=context(s,schedule,profiles,require_latest=True)
        if v is None:future.append({'game_id':s['game_id'],'status':'unavailable','reason':e});continue
        pred=predict_delta(artifact,v,season)
        row={'game_id':s['game_id'],'kickoff':kick(s).isoformat(),'status':'research_preview','prior_week_receipt':e,**pred}
        old=bylive.get(s['game_id'])
        if old and old.get('kickoff_utc')==row['kickoff'] and old.get('week')==week:
            row['saved_live_regular_total']=old.get('projected_total');row['existing_band_calibration']=old.get('regular_total_calibration')
            if row['saved_live_regular_total'] is not None:row['illustrative_extra_qbr_total']=row['saved_live_regular_total']+pred['delta']
        future.append(row)
    a.verified.write_text(json.dumps({'target_season':season,'as_of':now.isoformat(),'training_rows':len(train),'historical_current_season_vectors_checked':len(test),'max_abs_feature_difference':max_vector,'max_abs_prediction_difference':max_pred,'future_week':week,'future_rows':future,'source_provenance':{'qbr_release_updated':'2026-12-27T12:01:10Z','pbp_current_release_updated':'2026-12-27T22:01:44Z','current_pbp_sha256':hashlib.sha256((a.pbpdir/f'pbp-{season}.parquet').read_bytes()).hexdigest()},'note':'Prospective research preview, not frozen prediction; no lock or production writes. Any extra delta applies on top of existing center once, never reruns existing band calibration.'},indent=2)+'\n')
    print('exact heldout vectors',len(test),'max feature',max_vector,'max prediction',max_pred,'future week',week,'future eligible',sum(r['status']=='research_preview' for r in future),'of',len(future),flush=True)
if __name__=='__main__':main()
