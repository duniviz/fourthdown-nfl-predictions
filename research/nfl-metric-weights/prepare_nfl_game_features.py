#!/usr/bin/env python3
"""Prepare matched FourthDown baseline game features for the neutral-efficiency replay."""
from pathlib import Path
import argparse,json,sys
import polars as pl
ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument('--repo',type=Path,required=True)
ap.add_argument('--games',type=Path,required=True)
ap.add_argument('--pbp',type=Path,required=True)
ap.add_argument('--features',type=Path,required=True)
args=ap.parse_args()
sys.path.insert(0,str(args.repo))
from research.expanded_game_feature_lab import features
snapshot_cutoff_date='2026-12-12'
if args.features and args.features.exists():
    cached=json.loads(args.features.read_text()); data,coverage=cached['data'],cached['coverage']
else:
    schedule=(pl.read_csv(args.games,infer_schema_length=2000,ignore_errors=True)
              .filter((pl.col('season')>=2016)&(pl.col('season')<=2026)&(pl.col('gameday')<=snapshot_cutoff_date)&(pl.col('game_type')=='REG') & pl.col('home_score').is_not_null() & pl.col('away_score').is_not_null()))
    data=[];coverage={}
    for year in range(2016,2027):
        sf=schedule.filter(pl.col('season')==year);games=sf.to_dicts()
        try:
            cols=['game_id','season','week','season_type','play_type','posteam','defteam','epa','success','yardline_100','cpoe']
            plays=(pl.scan_parquet(args.pbp/f'{year}.parquet')
                .filter(pl.col('game_id').is_in(sf.get_column('game_id').implode()) &
                        (pl.col('season_type')=='REG') &
                        pl.col('play_type').is_in(['run','pass']) &
                        pl.col('posteam').is_not_null() & pl.col('defteam').is_not_null())
                .select(cols).collect())
            # Each row must match the schedule-side source IDs after resolving
            # the three checked historical relocation aliases.
            if year<2020:
                aliases={**({'LA':'STL'} if year<2016 else {}),**({'LAC':'SD'} if year<2017 else {}),'LV':'OAK'}
                plays=plays.with_columns(pl.col(k).replace(aliases).alias(k) for k in ('posteam','defteam'))
            games_meta=sf.select('game_id','home_team','away_team')
            plays=plays.join(games_meta,on='game_id',how='inner').filter(
                 ((pl.col('posteam')==pl.col('home_team')) & (pl.col('defteam')==pl.col('away_team'))) |
                 ((pl.col('posteam')==pl.col('away_team')) & (pl.col('defteam')==pl.col('home_team'))))
            valid=plays.group_by('game_id','posteam').agg(pl.col('epa').count().alias('n')).filter(pl.col('n')>=25).group_by('game_id').len().filter(pl.col('len')==2).get_column('game_id')
            plays=plays.filter(pl.col('game_id').is_in(valid.implode()))
            rows=features([g for g in games if g['game_id'] in set(valid.to_list())],plays.select(cols[1:]).to_dicts())
            coverage[str(year)]={'finals':len(games),'matched_pbp_finals':len(valid),'plays':len(plays),'eligible_games':len(rows),'pass_cpoe_coverage':round(plays.filter(pl.col('play_type')=='pass')['cpoe'].is_not_null().mean(),4)}
            day={g['game_id']:g['gameday'] for g in games}
            for r in rows:
                r['date']=day[r['game_id']]
            data.extend(rows)
            print(year,coverage[str(year)],flush=True)
        except Exception as exc:
            coverage[str(year)]={'error':str(exc)}; print(year,str(exc)[:400],flush=True)
    if args.features: args.features.write_text(json.dumps({'data':data,'coverage':coverage}))
if set(coverage)!=set(map(str,range(2016,2027))) or any('error' in x for x in coverage.values()):
    raise RuntimeError(f"incomplete coverage: {[(k,v) for k,v in coverage.items() if 'error' in v]}")
