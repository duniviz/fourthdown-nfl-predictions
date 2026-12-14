"""Lagged recruiting class proxy; not a roster/timestamp claim."""
import argparse,json,math,sys,unicodedata,re
from pathlib import Path
from datetime import datetime,timedelta
from collections import Counter
from ncaam_preseason_replay import stamp,replay,CT,GUARD

def key(s):
    return re.sub('[^a-z0-9]','',unicodedata.normalize('NFKD',str(s or '')).encode('ascii','ignore').decode().lower())

def classes(path):
    out={};conflict=set()
    for f in Path(path).glob('mbb_recruit*.json'):
        year=int(f.stem.removeprefix('mbb_recruit'))
        for r in json.loads(f.read_text()):
            n=key(r.get('team')); v=r.get('rating')
            if type(r.get('year')) is not int or r['year']!=year or not n or type(v) not in (int,float) or not math.isfinite(v) or v<=0:continue
            k=year,n; row=(v,r.get('teamId',r.get('team_id')))
            if k in out and out[k]!=row:conflict.add(k)
            out[k]=row
    return {k:v[0] for k,v in out.items() if k not in conflict}

def evaluate(games,index,cutoff):
    rows=[];seen=set(); coverage={}
    for g in sorted(games,key=lambda g:str(g.get('kickoff'))):
        y=g.get('season'); t=stamp(g.get('kickoff')); pred=stamp(g.get('forecast_asof'))
        if type(y) is not int or not t or not pred or pred>=t or (cutoff-t).total_seconds()<GUARD:continue
        loc=t.astimezone(CT)
        if loc.year!=y-1 or loc.month not in (11,12) or g.get('baseline')!='regular_torvik_35':continue
        ident=g.get('game_id')
        if not ident or (y,ident) in seen:continue
        seen.add((y,ident)); cov=coverage.setdefault(y,Counter());cov['baseline_games']+=1
        h,a=key(g.get('home_name')),key(g.get('away_name'))
        if not h or h==a:continue
        hr,ar=index.get((y-2,h)),index.get((y-2,a))
        if hr is None or ar is None:continue
        margin,total,hp,ap=(g.get(x) for x in ('margin','total','home_final','away_final'))
        if not all(type(v) in (int,float) and math.isfinite(v) for v in (margin,total,hp,ap)) or hp==ap:continue
        cov['paired']+=1
        rows.append((y,[hr-ar,hr+ar],(margin,total),(hp-ap,hp+ap)))
    return {'coverage':coverage,'folds':replay(rows),'limitation':'Recruiting class from the prior completed academic season only; historical export revisions lack an as-of archive. Exact normalized names only. No portal, roster retention, or DraftKings claims.'}

def make_forecasts(home,cutoff):
    from college_basketball import project as m
    from tools.ncaa_opponent_study import opponent_rows
    from tools.ncaam_external_ratings import read_rating_rows
    from pyarrow.parquet import ParquetFile
    games=[];boxes={};ratings={}
    for path in sorted(home.glob('mbb_schedule_*.csv')):
        y=int(path.stem.split('_')[-1]); bp=home/f'team_box_{y}.csv'; rp=home/f'{y}.parquet'
        if not bp.is_file() or not rp.is_file():continue
        games+=m.current_schedule(path.read_text(),y)
        boxes.update(m.current_box_advanced(bp.read_text()));ratings[y]=read_rating_rows(
            dict(date=row["date"].strftime("%Y%m%d"),team=row["team"],adjoe=row["adj_oe"],adjde=row["adj_de"],adjt=row["adj_tempo"],barthag=row["barthag"])
            for row in ParquetFile(rp).read(columns=["date","team","adj_oe","adj_de","adj_tempo","barthag"]).to_pylist())
    games=list({(g.season,g.id):g for g in games}.values())
    for (g,_,b),(other,_,a,w) in zip(m.feature_rows(games,cutoff,boxes),opponent_rows(games,cutoff,'basketball',boxes),strict=True):
        assert g is other
        if not g.scores or g.date+m.GUARD>cutoff or g.date.astimezone(CT).month not in (11,12):continue
        now=g.date-timedelta(seconds=1)
        day=now.astimezone(CT).date()
        prior=[(day-timedelta(days=i)).strftime("%Y%m%d") for i in range(2,m.MAX_TRANK_LAG_DAYS+1)]
        p,meta=m.regular_forecast(g,b,(a,w),ratings[g.season],prior,now)
        if meta.get('trank_weight')!=.35:continue
        yield dict(season=g.season,game_id=g.id,kickoff=g.date.isoformat(),forecast_asof=now.isoformat(),
                   home_name=g.home,away_name=g.away,baseline='regular_torvik_35',margin=p[0],total=p[1],
                   home_final=g.scores[0],away_final=g.scores[1])

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--recruit-dir',type=Path,required=True)
    group=p.add_mutually_exclusive_group(required=True);group.add_argument('--forecasts',type=Path);group.add_argument('--cache',type=Path)
    p.add_argument('--as-of',required=True)
    a=p.parse_args();now=stamp(a.as_of)
    if not now:p.error('--as-of needs timezone')
    games=json.loads(a.forecasts.read_text()) if a.forecasts else make_forecasts(a.cache,now)
    idx=classes(a.recruit_dir)
    out=evaluate(games,idx,now);out['classes_by_year']=dict(Counter(y for y,_ in idx))
    print(json.dumps(out,indent=2))

if __name__=='__main__':main()
