"""Recruiting and transfer ablation: only independently dated preseason snapshots."""
import argparse,json,math
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict,Counter
from zoneinfo import ZoneInfo
import numpy as np
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

BLOCKS={'recruiting':('recruit_rating',),'transfer':('transfer_in','transfer_out','returning_minutes')}
CT=ZoneInfo('America/Chicago')
GUARD=8*3600

def stamp(s):
    try:
        d=datetime.fromisoformat(s.replace('Z','+00:00'))
        return d.astimezone(timezone.utc) if d.tzinfo else None
    except (TypeError,ValueError,AttributeError):
        return None

def finite(v):
    return type(v) in (float,int) and math.isfinite(v)

def snapshot_index(rows):
    """One uniquely dated complete preseason team-season row; never infer a date."""
    seen={}; conflicts=set()
    for r in rows:
        year=r.get('season'); when=stamp(r.get('as_of')); team=r.get('team_id')
        if type(year) is not int or not when or not team or not r.get('provenance'): continue
        # October 31 23:59 Central is the latest permitted cutoff.
        if when>=datetime(year-1,11,1,tzinfo=CT) or when<datetime(year-1,4,1,tzinfo=CT): continue
        k=year,str(team)
        if k in seen and seen[k]!=r:conflicts.add(k)
        seen[k]=r
    return {k:r for k,r in seen.items() if k not in conflicts}

def rows_for(games,snaps,block,cutoff):
    seen=set(); out=[]
    fields=tuple(f for name in block for f in BLOCKS[name])
    for g in sorted(games,key=lambda x:str(x.get('kickoff'))):
        y=g.get('season'); dt=stamp(g.get('kickoff')); captured=stamp(g.get('forecast_asof'))
        if not dt or not captured or captured>=dt:continue
        day=dt.astimezone(CT)
        if type(y) is not int or day.year!=y-1 or day.month not in (11,12) or (cutoff-dt).total_seconds()<GUARD:continue
        ids=[str(g.get(k)) for k in ('home_id','away_id')]
        if ids[0]==ids[1] or not g.get('game_id') or (y,g['game_id']) in seen:continue
        both=[snaps.get((y,t)) for t in ids]
        if any(not s or stamp(s['as_of'])>captured for s in both):continue
        nums=[[s.get(f) for f in fields] for s in both]
        if any(not all(finite(v) for v in x) for x in nums):continue
        if 'transfer' in block and any(s['transfer_in']<0 or s['transfer_out']<0 or not 0<=s['returning_minutes']<=1 for s in both):continue
        m,t,h,a=(g.get(k) for k in ('margin','total','home_final','away_final'))
        if not all(finite(v) for v in (m,t,h,a)) or h==a or g.get('baseline')!='regular_torvik_35':continue
        seen.add((y,g['game_id']))
        out.append((y,[u-v for u,v in zip(*nums)]+[u+v for u,v in zip(*nums)],(m,t),(h-a,h+a)))
    return out

def replay(rows):
    out={}
    for y in sorted({r[0] for r in rows}):
        train=[r for r in rows if r[0]<y]; test=[r for r in rows if r[0]==y]
        if len(train)<150 or len(test)<40:
            out[y]={'training':len(train),'eligible':len(test),'scored':False}
            continue
        x=lambda rr:np.array([r[1] for r in rr])
        p=lambda rr:np.array([r[2] for r in rr])
        z=lambda rr:np.array([r[3] for r in rr])
        fit=make_pipeline(StandardScaler(),Ridge(alpha=300)).fit(x(train),z(train)-p(train))
        b=np.round(p(test),1); c=np.round(p(test)+fit.predict(x(test)),1); a=z(test)
        ok=(b[:,0]!=0)&(c[:,0]!=0)
        count=lambda f:int((np.sign(f[ok,0])==np.sign(a[ok,0])).sum())
        out[y]={'training':len(train),'eligible':len(test),'winner_pairs':int(ok.sum()),
                'base_winners':count(b),'challenger_winners':count(c),
                'base_mae':np.abs(a-b).mean(axis=0).tolist(),'challenger_mae':np.abs(a-c).mean(axis=0).tolist()}
    return out

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--forecasts',type=Path,required=True);p.add_argument('--snapshots',type=Path,required=True)
    p.add_argument('--as-of',required=True)
    a=p.parse_args(); cutoff=stamp(a.as_of)
    if not cutoff:p.error('explicit timezone required')
    snaps=snapshot_index(json.loads(a.snapshots.read_text()))
    games=json.loads(a.forecasts.read_text())
    result={'+'.join(block):replay(rows_for(games,snaps,block,cutoff)) for block in [('recruiting',),('transfer',),('recruiting','transfer')]}
    print(json.dumps({'cutoff':cutoff.isoformat(),'snapshot_teams_by_season':dict(Counter(y for y,_ in snaps)),
                      'nov_dec_folds':result,'status':'no date-safe paired sample' if not any(result.values()) else 'see folds'},indent=2))

if __name__=='__main__':main()
