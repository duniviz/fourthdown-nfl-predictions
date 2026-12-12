import argparse
from pathlib import Path
from datetime import datetime, timezone, timedelta
from collections import defaultdict, Counter, deque
from csv import DictReader
from unittest.mock import patch
import json,gzip
from college import project as f
from college import pace
C=Path(__file__).parent/'cache'
NOW=datetime(2026,12,12,18,53,tzinfo=timezone.utc)
years=range(2014,2027)
holdouts=(2023,2024,2025,2026)
def tables(name, year, key):
    with (C/f'{name}{year}').open() as file:
        vals={}
        for r in DictReader(file):
            ix=(r['game_id'],r[key])
            if ix in vals: raise ValueError((name,year,ix))
            vals[ix]=r
        return vals
def extract(year,sched):
    sit=tables('situational',year,'pos_team_id')
    tm=tables('team',year,'pos_team_id')
    findings={}
    for g in sched:
        if g.scores is None or g.time+f.FINAL_GUARD>NOW: continue
        o={}
        for tid in (g.home_id,g.away_id):
            key=g.id,tid
            s=sit.get(key,{})
            p=tm.get(key,{})
            ed=f.number(s.get('EPA_success_early_down_rate'))
            xp=f.number(p.get('EPA_explosive_passing_rate'))
            if ed is None or xp is None or not (0<=ed<=1 and 0<=xp<=1): continue
            early=f.number(s.get('early_downs')); att=f.number(p.get('passes'))
            if early is None or early<15 or att is None or att<8: continue
            o[tid]=(ed,xp)
        if len(o)==2: findings[g.id]=o
    return findings
def build_signals(games, facts):
    ordered=sorted(games,key=lambda g:(g.time,g.id))
    done=[g for g in ordered if g.scores is not None and g.time+f.FINAL_GUARD<=NOW]
    hist=defaultdict(lambda:deque(maxlen=8)); j=0
    out={}
    fixed=(.45,.14)
    def ratings(s,t,default=True):
        prior=hist[s,t]
        if not default and (len(prior)<3 or not all(x is not None for x in prior)):return None
        used=[x for x in prior if x is not None]
        v=[]
        for k in range(4):
            val=fixed[k%2]
            v.append((3*val+sum(x[k] for x in used))/(3+len(used)))
        return v
    for g in ordered:
        while j<len(done) and done[j].time+f.FINAL_GUARD<=min(NOW,g.time):
            p=done[j]; j+=1
            h,a=p.home_id,p.away_id; x=facts.get(p.id)
            # Snapshot opponent ratings before ingesting either side of this game.
            off_h=ratings(p.season,h); off_a=ratings(p.season,a)
            if x:
                adj=lambda values,prior,offset: tuple(value - prior[k+offset] + fixed[k] for k,value in enumerate(values))
                rx_h=(*adj(x[h],off_a,2),*adj(x[a],off_a,0))
                rx_a=(*adj(x[a],off_h,2),*adj(x[h],off_h,0))
                hist[p.season,h].append(rx_h); hist[p.season,a].append(rx_a)
            else:
                hist[p.season,h].append(None); hist[p.season,a].append(None)
        h=ratings(g.season,g.home_id,False); a=ratings(g.season,g.away_id,False)
        if h is not None and a is not None:
            out[g.id]=([h[0],h[2],a[0],a[2]],[h[1],h[3],a[1],a[3]])
    return out
def maepairs(rows,ref,vals,locks):
    errors=[[0,0],[0,0]]
    counts=defaultdict(Counter)
    for (g,_,_),a,b in zip(rows,ref,vals,strict=True):
        aa,ba=(f.prediction(v) for v in (a,b))
        a=(aa['home_margin'],aa['total']); b=(ba['home_margin'],ba['total'])
        m,t=g.scores[0]-g.scores[1],sum(g.scores)
        for i,p in enumerate((a,b)):
            errors[i][0]+=abs(m-p[0])
            errors[i][1]+=abs(t-p[1])
        def mark(k,acc,pa,pb):
            c=counts[k]
            if not acc:c['push']+=1; return
            if not pa or not pb:c['no_pick']+=1;return
            hits=[(p>0)==(acc>0) for p in (pa,pb)]
            c['paired']+=1;c['baseline']+=hits[0];c['new']+=hits[1]
            c['baseline_only']+=hits==[True,False];c['new_only']+=hits==[False,True]
        mark('winner',m,a[0],b[0])
        r=locks.get(g.id,{})
        if f.stamp(r.get('kickoff'))!=g.time or r.get('teams')!=[g.home_id,g.away_id]:continue
        for metric,data in r['markets'].items():
            q=data['quote']; ob,cap,quoted=(f.stamp(k) for k in (q['observed'],data['captured'],q['quoted']))
            if not (q.get('event_id') and quoted<=ob<=cap<g.time and ob-quoted<=f.MAX_QUOTE_AGE and f.LOCK_END<=g.time-cap<=g.time-ob<=f.LOCK_START):continue
            if metric=='spread':
                line=q['values'][0]; mark(metric,m+line,a[0]+line,b[0]+line)
            if metric=='total':
                line=q['values'][0]; mark(metric,t-line,a[1]-line,b[1]-line)
    return {'n':len(rows),'errors':[[round(v/len(rows),4) for v in x] for x in errors],'hits':counts}
def run(output):
    all_schedule={year:f.load_games((C/f'sch{year}').read_text(),year) for year in range(2001,2027)}
    assert all(all_schedule.values())
    games=sum(all_schedule.values(),[])
    assert len(set(g.id for g in games))==len(games)
    with patch.object(f,'get',lambda url:(C/f"adv{url.rsplit('_',1)[1][:-4]}").read_text()):
        adv=f.load_advanced(years)
    assert len(adv)>10000, len(adv)
    drives={}
    for year in years:
        p=C/f'drgz{year}'; raw=gzip.decompress(p.read_bytes()) if p.is_file() else (C/f'dr{year}').read_bytes()
        dr=pace.parse_drives(raw.decode('utf-8-sig'),{g.id:{g.home_id,g.away_id} for g in all_schedule[year] if g.scores and g.time+f.FINAL_GUARD<=NOW})
        assert dr
        drives.update(dr)
    ps=pace.pace_by_game(games,drives,NOW,f.FINAL_GUARD)
    facts={}
    for year in years:
        vals=extract(year,all_schedule[year]); print('data',year,len(vals),flush=True); assert len(vals)>200
        facts.update(vals)
    sig=build_signals(games,facts)
    frows=[r for r in f.features(games,NOW,adv) if r[0].scores and r[0].time+f.FINAL_GUARD<=NOW]
    prows=pace.extend(frows,ps)
    paz={r[0].id:r for r in prows}
    assert len(frows)==len(prows) and len(paz)==len(prows)
    lks=json.loads(Path('research/ncaa/live/college-football/2026.json').read_text())['records']
    rv={}
    for year in holdouts:
        horizon=[r for r in frows if r[0].season==year]
        tests=[r for r in horizon if r[0].id in sig and pace.ineligible_reason(r[0],all_schedule[year],drives,ps,NOW,f.FINAL_GUARD) is None]
        # Same predicted matchups, identical original architecture (55% Ridge, 45% HGBR).
        # Candidate is evaluated only where live Pace baseline and both stats are available.
        training=[r for r in prows if r[0].season<year]
        tbase=[paz[r[0].id] for r in tests]
        baseline=f.predict(f.train(training),tbase)
        s={}
        for indices,label in [([0],'early_down'),([1],'explosive_pass'),([0,1],'both')]:
            def extend(rows):
                return [(g,[*x,*(num for k in indices for num in sig.get(g.id,((0.,)*4,(0.,)*4))[k]),int(g.id in sig)],reg) for g,x,reg in rows]
            test_rows=extend(tbase); train_rows=extend(training)
            vals=f.predict(f.train(train_rows),test_rows)
            s[label]=maepairs(tbase,baseline,vals,lks)
        rv[year]={'complete':len(horizon),'paired':len(tbase),'training':len(training),'candidate':s}
        output.write_text(json.dumps(rv,indent=2)+'\n')
        print(year,rv[year],flush=True)
if __name__=='__main__':
    parser=argparse.ArgumentParser(description='Read-only FBS early-down and passing explosiveness forward-season replay')
    parser.add_argument('--input-dir', type=Path, default=C)
    parser.add_argument('--output', type=Path, default=Path('fbs_new_results.json'))
    parsed=parser.parse_args()
    C=parsed.input_dir
    run(parsed.output)
