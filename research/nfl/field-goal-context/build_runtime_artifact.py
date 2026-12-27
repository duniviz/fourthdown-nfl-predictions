"""Generate an isolated pregame FG candidate artifact from completed weeks only."""
import argparse,json,hashlib
from datetime import datetime,timezone
from pathlib import Path
import numpy as np,pandas as pd
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge
from study import COLS,aggregate,build

def coeff(f,model):
    x=np.vstack([f[model+'_h'].tolist(),f[model+'_a'].tolist()]); y=np.r_[f.hs,f.as_]
    m=make_pipeline(StandardScaler(),Ridge(alpha=100));m.fit(x,y)
    s,r=m.steps[0][1],m.steps[1][1]
    return dict(mean=s.mean_.tolist(),scale=s.scale_.tolist(),coefficient=r.coef_.tolist(),intercept=float(r.intercept_))
def main():
    p=argparse.ArgumentParser();p.add_argument('--cache',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--season',type=int,required=True);p.add_argument('--week',type=int,required=True);a=p.parse_args()
    now=pd.Timestamp(datetime.now(timezone.utc))
    s=pd.read_parquet(a.cache/'schedule.parquet')
    s=s[(s.season.between(2018,a.season))&(s.game_type=='REG')].copy()
    def kickoff(r):return pd.Timestamp(r.gameday+' '+r.gametime,tz='America/New_York').tz_convert('UTC')
    s['kickoff']=s.apply(kickoff,axis=1)
    older=s[(s.season<a.season)|((s.season==a.season)&(s.week<a.week))].copy()
    if older.home_score.isna().any() or older.away_score.isna().any() or (older.kickoff>=now).any():raise ValueError('Prior weeks incomplete or not past')
    blocks=older.groupby(['season','week']).gameday.agg(['min','max'])
    if (blocks['min']<=blocks['max'].shift()).any():raise ValueError('Overlapping week dates')
    targets=s[(s.season==a.season)&(s.week==a.week)&(s.kickoff>now)&s.home_score.isna()&s.away_score.isna()].copy()
    if targets.empty:raise ValueError('No unstarted future matchups')
    # Strict: target scoring or lines are absent entirely; this evidence does not need a price.
    targets.loc[:,['home_score','away_score','total_line']]=np.nan
    # No observed roof closure from target. Dome is accepted only as fixed label, otherwise neutral.
    targets['roof']=targets.roof.where(targets.roof=='dome',None)
    data={};sources={}
    for year in range(2018,a.season+1):
        path=a.cache/f'pbp-{year}.parquet'; sources[path.name]=hashlib.sha256(path.read_bytes()).hexdigest()
        d=pd.read_parquet(path,columns=COLS);valid=older[older.season==year];d=d[d.game_id.isin(valid.game_id)]
        mapping=valid.set_index('game_id');h=d.game_id.map(mapping.home_team);aw=d.game_id.map(mapping.away_team)
        d=d[((d.posteam==h)&(d.defteam==aw))|((d.posteam==aw)&(d.defteam==h))]
        data.update(aggregate(d))
    most_recent=older[older.season==a.season].week.max()
    if int(most_recent)!=a.week-1:raise ValueError('Missing prior completed week')
    prev=older[(older.season==a.season)&(older.week==most_recent)]
    if not all((g.game_id,t) in data for g in prev.itertuples() for t in [g.home_team,g.away_team]):raise ValueError('Incomplete prior week play-by-play')
    f,coverage=build(pd.concat([older,targets],ignore_index=True),data)
    train=f[f.season.lt(a.season)|((f.season==a.season)&(f.week<a.week))]
    train=train.dropna(subset=['hs','as_'])
    if len(train)<250:raise ValueError('Too few historical games')
    upcoming=f[(f.season==a.season)&(f.week==a.week)]
    models={m:coeff(train,m) for m in ['base','opportunity','recent_kicker']}
    now2=pd.Timestamp(datetime.now(timezone.utc)); games=[]
    for g in targets.itertuples():
        if g.kickoff<=now2:continue
        row=upcoming[upcoming.id==g.game_id]
        if len(row)!=1:continue
        z=row.iloc[0]
        games.append(dict(game_id=g.game_id,home=g.home_team,away=g.away_team,kickoff_utc=g.kickoff.isoformat(),season=int(g.season),week=int(g.week),features={k:{'home':[float(x) for x in z[k+'_h']],'away':[float(x) for x in z[k+'_a']]} for k in models},prior_kicker={'home':z['prior_kicker_home'],'away':z['prior_kicker_away']}))
    if not games:raise ValueError('No eligible future inference rows')
    artifact=dict(schema_version=1,research_only=True,production_eligible=False,generated_at_utc=now2.isoformat(),source="nflverse pregame research",source_schedule_sha256=hashlib.sha256((a.cache/'schedule.parquet').read_bytes()).hexdigest(),sources_sha256=sources,season=a.season,week=a.week,training_through_week=a.week-1,training_through_season=a.season,training_games=len(train),previous_week_games=len(prev),previous_week_complete=True,models=models,games=games)
    a.output.write_text(json.dumps(artifact,indent=2,allow_nan=False)+'\n')
if __name__=='__main__':main()
