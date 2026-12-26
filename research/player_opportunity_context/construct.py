import pandas as pd,numpy as np,os
from pathlib import Path
P=V=Path(os.environ['FD_CONTEXT_WORKDIR'])
END=int(os.environ['FD_CONTEXT_END'])
ASOF=os.environ['FD_CONTEXT_ASOF']
base=pd.read_parquet(V/'replay.parquet');base=base[base.season>=2021]
S=pd.read_parquet(V/'schedule.parquet');S=S[(S.game_type=='REG')&S.home_score.notna()&S.away_score.notna()&(S.gameday<ASOF)].copy()
S['kick']=pd.to_datetime(S.gameday.astype(str)+' '+S.gametime.astype(str),errors='coerce',format='mixed').dt.tz_localize('America/New_York',ambiguous='NaT',nonexistent='NaT').dt.tz_convert('UTC');S=S.set_index('game_id')
M={'passing_yards':('attempts','pass_attempt','pass_yards_gained_exp','pass_yards_gained'),'attempts':('attempts','pass_attempt','pass_yards_gained_exp','pass_yards_gained'),'completions':('attempts','pass_attempt','pass_completions_exp','pass_completions'),'passing_tds':('attempts','pass_attempt','pass_touchdown_exp','pass_touchdown'),'interceptions':('attempts','pass_attempt','pass_interception_exp','pass_interception'),'rushing_yards':('carries','rush_attempt','rush_yards_gained_exp','rush_yards_gained'),'carries':('carries','rush_attempt','rush_yards_gained_exp','rush_yards_gained'),'rushing_tds':('carries','rush_attempt','rush_touchdown_exp','rush_touchdown'),'receiving_yards':('targets','rec_attempt','rec_yards_gained_exp','rec_yards_gained'),'receptions':('targets','rec_attempt','receptions_exp','receptions'),'receiving_tds':('targets','rec_attempt','rec_touchdown_exp','rec_touchdown'),'anytime_td':('rushrec','rushrec_exp','any_exp','any_actual')}
vcols=['attempts','carries','targets','rushrec'];ecols=sorted({col for _,a,b,c in M.values() for col in [a,b,c]});out=[]
for year in range(2021,END+1):
 d=pd.read_parquet(V/f'player-{year}.parquet');d=d[d.game_id.isin(S.index)&d.season_type.astype(str).isin(['REG','2'])&d.player_id.notna()].drop_duplicates(['game_id','player_id','team'],keep=False).copy()
 d['rushrec']=d.carries.fillna(0)+d.targets.fillna(0);d[vcols]=d[vcols].fillna(0).clip(lower=0)
 d['position']=d.position.where(d.position.isin(['QB','RB','WR','TE','FB']),'OTHER')
 ep=pd.read_parquet(P/f'ep-{year}.parquet');ep=ep[ep.game_id.isin(S.index)&ep.player_id.notna()].drop_duplicates(['game_id','player_id','posteam'],keep=False).copy()
 ep['rushrec_exp']=ep.rush_attempt.fillna(0)+ep.rec_attempt.fillna(0);ep['any_exp']=ep.rush_touchdown_exp.fillna(0)+ep.rec_touchdown_exp.fillna(0);ep['any_actual']=ep.rush_touchdown.fillna(0)+ep.rec_touchdown.fillna(0)
 ep=ep[['game_id','player_id','posteam','week']+ecols].rename(columns={'posteam':'team'}).merge(d[['game_id','player_id','team']].drop_duplicates(),on=['game_id','player_id','team'],validate='one_to_one')
 dep=pd.read_parquet(P/f'depth-{year}.parquet')
 if year<=2024:
  dep=dep[(dep.game_type=='REG')&(dep.formation=='Offense')&dep.gsis_id.notna()].copy();dep['rank']=pd.to_numeric(dep.depth_team,errors='coerce');dep=dep.rename(columns={'gsis_id':'player_id','club_code':'team'})
  dep=dep.groupby(['week','team','player_id'],as_index=False)['rank'].min()
 else:
  dep=dep[(dep.pos_grp=='3WR 1TE')&dep.pos_abb.isin(['QB','RB','WR','TE','FB'])&dep.gsis_id.notna()].copy()
  dep['dt']=pd.to_datetime(dep.dt,utc=True,errors='coerce');dep['rank']=pd.to_numeric(dep.pos_rank,errors='coerce');dep=dep.rename(columns={'gsis_id':'player_id'})
  dep=dep.groupby(['team','dt','player_id'],as_index=False)['rank'].min()
  snaps={team:{dt:g[['player_id','rank']] for dt,g in b.groupby('dt',sort=True)} for team,b in dep.groupby('team')}
  snapdates={t:pd.DatetimeIndex(list(v.keys())).sort_values() for t,v in snaps.items()}
 print(year,'expected matched',len(ep),'observed',len(d),flush=True)
 target=base[base.season==year]
 for w,cur in target.groupby('week'):
  old=d[d.week<w];recent=old[old.week>=w-4];earlier=old[(old.week>=w-8)&(old.week<w-4)]
  exp=ep[ep.week<w].sort_values('week')
  # Build depth rank maps only once per matchup/team/cutoff.
  dr=[]
  if year<=2024:
   pl=dep[dep.week==w-1][['team','player_id','rank']].rename(columns={'rank':'rank_prior'})
   pl2=dep[dep.week==w-2][['team','player_id','rank']].rename(columns={'rank':'rank_old'})
   depth=pl.merge(pl2,on=['team','player_id'],how='outer',validate='one_to_one');depth['rank_now']=np.nan
  else:
   for game in cur.game_id.unique():
    gi=S.loc[game];cut=gi.kick-pd.Timedelta(hours=3)
    for team in [gi.home_team,gi.away_team]:
     dates=snapdates.get(team,pd.DatetimeIndex([],tz='UTC'));parts=[]
     for lag,col in [(7,'rank_prior'),(14,'rank_old'),(0,'rank_now')]:
      bound=cut-pd.Timedelta(days=lag);loc=dates.searchsorted(bound,side='right')-1
      if loc>=0 and bound-dates[loc]<=pd.Timedelta(days=4):parts.append(snaps[team][dates[loc]].rename(columns={'rank':col}))
      else:parts.append(pd.DataFrame(columns=['player_id',col]))
     g=parts[0].merge(parts[1],on='player_id',how='outer',validate='one_to_one').merge(parts[2],on='player_id',how='outer',validate='one_to_one');g['game_id']=game;g['team']=team;dr.append(g)
   depth=pd.concat(dr,ignore_index=True) if dr else pd.DataFrame(columns=['game_id','team','player_id','rank_prior','rank_old','rank_now'])
  depth['rank_change']=pd.to_numeric(depth.rank_prior,errors='coerce')-pd.to_numeric(depth.rank_old,errors='coerce');depth['rank_now_change']=pd.to_numeric(depth.rank_now,errors='coerce')-pd.to_numeric(depth.rank_prior,errors='coerce')
  depth=depth.drop(columns='rank_old')
  pg=['team','player_id']
  precent=recent.groupby(pg)[vcols].sum();pall=old.groupby(pg)[vcols].sum()
  avg_recent=recent.groupby(pg)[vcols].mean();avg_earlier=earlier.groupby(pg)[vcols].mean()
  tr=recent.groupby('team')[vcols].sum();ta=old.groupby('team')[vcols].sum()
  pr=recent.groupby(['team','position'])[vcols].sum();pa=old.groupby(['team','position'])[vcols].sum()
  orc=recent.groupby(['opponent_team','position'])[vcols].sum();osc=old.groupby(['opponent_team','position'])[vcols].sum()
  ngr=recent.groupby('opponent_team').game_id.nunique();nga=old.groupby('opponent_team').game_id.nunique()
  el5=exp.groupby(pg).tail(5);el8=exp.groupby(pg).tail(8)
  ec=el5.groupby(pg)[ecols].sum();en=el5.groupby(pg).size();em8=el8.groupby(pg)[ecols].mean()
  for m,(v,ev,ex,av) in M.items():
   q=cur[cur.market==m][['season','week','game_id','player_id','market','team','opponent','position']].copy()
   if q.empty:continue
   # map using reindex, no slow per-player filtering
   ix=pd.MultiIndex.from_frame(q[pg]);px=pd.MultiIndex.from_frame(q[['team','position']]);ox=pd.MultiIndex.from_frame(q[['opponent','position']])
   def lookup(obj,k):return obj[v].reindex(k).fillna(0).to_numpy(float)
   lvol=lookup(precent,ix);svol=lookup(pall,ix);t=lookup(tr,q.team);st=lookup(ta,q.team);posv=lookup(pr,px);psv=lookup(pa,px)
   q['recent_share']=lvol/np.maximum(1,t);q['season_share']=svol/np.maximum(1,st);q['recent_pos_share']=lvol/np.maximum(1,posv);q['season_pos_share']=svol/np.maximum(1,psv);q['team_pos_share']=posv/np.maximum(1,t)
   rm=avg_recent[v].reindex(ix).fillna(0).to_numpy(float);ear=avg_earlier[v].reindex(ix).to_numpy(float);q['volume_change']=rm-np.where(np.isfinite(ear),ear,rm)
   q['opp_pos_recent']=lookup(orc,ox)/np.maximum(1,ngr.reindex(q.opponent).fillna(0).to_numpy());q['opp_pos_season']=lookup(osc,ox)/np.maximum(1,nga.reindex(q.opponent).fillna(0).to_numpy())
   eop=ec[ev].reindex(ix).to_numpy(float);eout=ec[ex].reindex(ix).to_numpy(float);eact=ec[av].reindex(ix).to_numpy(float);nn=en.reindex(ix).to_numpy(float)
   mask=(nn>=2)&(eop>0)
   for k,a in {'ep_game':eout/nn,'diff_game':(eact-eout)/nn,'ep_rate':eout/eop,'diff_rate':(eact-eout)/eop,'ep_vol':eop/nn,'ep_n':nn,'ep_active':em8[ex].reindex(ix).to_numpy(float)}.items():q[k]=np.where(mask,a,np.nan)
   q=q.merge(depth,on=['team','player_id'] if year<=2024 else ['game_id','team','player_id'],how='left',validate='many_to_one')
   out.append(q.drop(columns=['team','opponent','position']))
 print(year,'rows',sum(len(a) for a in out),flush=True)
f=pd.concat(out,ignore_index=True);f.to_parquet(P/'features.parquet',index=False);print('DONE',len(f),flush=True)
