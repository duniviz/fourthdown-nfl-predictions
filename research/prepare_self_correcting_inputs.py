"""Prepare only the free historical inputs used by FourthDown's score models."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import pickle
from urllib.request import urlopen,Request
from tools.ncaa_opponent_study import Inputs,load_fbs,load_mbb
from college import project as fbs
from college_basketball import project as mbb

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--cache',type=Path,required=True)
    p.add_argument('--as-of',default='2026-12-22T18:30:00+00:00')
    p.add_argument('--football-through',type=int,default=2026)
    p.add_argument('--basketball-through',type=int,default=2027)
    a=p.parse_args();a.cache.mkdir(parents=True,exist_ok=True)
    now=datetime.fromisoformat(a.as_of)
    if now.tzinfo is None:p.error('--as-of must include a timezone')
    cache=Inputs(a.cache)
    url='https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv'
    path=a.cache/'nfl-games.csv'
    if not path.exists():
        with urlopen(Request(url,headers={'User-Agent':'FourthDown research'}),timeout=60) as r:path.write_bytes(r.read())
    # Prefetch advanced files before load_fbs patches its reader.
    with ThreadPoolExecutor(6) as ex:list(ex.map(lambda y:cache.fetch(f'fbs-metrics-{y}',fbs.ADVANCED_URL.format(season=y)),range(2014,a.football_through+1)))
    g,m=load_fbs(cache,a.football_through)
    pickle.dump([r for r in fbs.features(g,now,m) if r[0].scores is not None and r[0].time+fbs.FINAL_GUARD<=now],(a.cache/'fbs-rows.pkl').open('wb'))
    g,m=load_mbb(cache,a.basketball_through-1)
    g.extend(mbb.current_schedule(cache.fetch(f'schedule_{a.basketball_through}',mbb.SCHEDULE_URL.format(season=a.basketball_through)),a.basketball_through))
    m.update(mbb.current_box_advanced(cache.fetch(f'box_{a.basketball_through}',mbb.TEAM_BOX_URL.format(season=a.basketball_through))))
    pickle.dump([r for r in mbb.feature_rows(g,now,m) if r[0].scores is not None and r[0].date+mbb.GUARD<=now],(a.cache/'mbb-rows.pkl').open('wb'))

if __name__=='__main__':main()
