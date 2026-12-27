"""Prior-only scoring profile experiment. Existing baseline fit, no production modifications."""
import argparse, csv, json, gzip, hashlib, os
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
from college_basketball import project as mbb
from college import project as cfb
from college import pace as pace
ROOT=Path(os.environ.get("FOURTHDOWN_COLLEGE_STUDY_INPUTS","."))
NOW=datetime.fromisoformat(os.environ.get("FOURTHDOWN_COLLEGE_STUDY_CUTOFF","2026-12-27T20:00:00+00:00"))
def read(p): return p.read_text(encoding="utf-8-sig")
def shrink(hist,prior,weight=3):
    if not hist:return np.array(prior,float)
    w=.9**np.arange(len(hist)-1,-1,-1)
    return (np.array(prior)*weight+np.asarray(hist).T@w)/(weight+w.sum())

# Per-side profile: possessions, offensive PPP, defensive PPP, 2P%, 3P%, 3PA/FGA, FT%, FT attempt rate, OR rate, TO rate.
def mbb_profiles(reg,tour):
    out={}
    for raw in (reg,tour):
        for r in csv.DictReader(raw.splitlines()):
            gid=f'{r["Season"]}-{r["DayNum"]}-{r["WTeamID"]}-{r["LTeamID"]}'
            sides={}
            for p,q in [('W','L'),('L','W')]:
                s=lambda k:float(r[p+k]); o=lambda k:float(r[q+k])
                fga=s("FGA"); fgm=s("FGM"); a3=s("FGA3"); m3=s("FGM3"); fta=s("FTA")
                poss=fga+.44*fta-s("OR")+s("TO")
                oposs=o("FGA")+.44*o("FTA")-o("OR")+o("TO")
                if min(fga,poss,oposs)<10 or fga<a3 or fgm<m3:break
                sides[r[p+"TeamID"]]=(poss,s("Score")/poss,o("Score")/oposs,(fgm-m3)/max(1,fga-a3),m3/max(1,a3),a3/fga,s("FTM")/max(1,fta),fta/fga,s("OR")/max(1,s("OR")+o("DR")),s("TO")/poss)
            if len(sides)==2:out[gid]=sides
    return out

def mbb_espn_profiles(raw):
    games=defaultdict(dict)
    fields={"FGA":"field_goals_attempted","FGM":"field_goals_made","FGA3":"three_point_field_goals_attempted","FGM3":"three_point_field_goals_made","FTA":"free_throws_attempted","FTM":"free_throws_made","OR":"offensive_rebounds","DR":"defensive_rebounds","TO":"total_turnovers","Score":"team_score"}
    for r in csv.DictReader(raw.splitlines()):
        try: vals={k:float(r[v]) for k,v in fields.items()}
        except (KeyError,ValueError,TypeError):continue
        games[r['game_id']][r['team_id']]=vals
    out={}
    for gid,teams in games.items():
        if len(teams)!=2:continue
        sides={}
        for tid,t in teams.items():
            opp=next(v for k,v in teams.items() if k!=tid)
            s=t.__getitem__; o=opp.__getitem__; fga=s("FGA");a3=s("FGA3");fgm=s("FGM");m3=s("FGM3");fta=s("FTA")
            poss=fga+.44*fta-s("OR")+s("TO");oposs=o("FGA")+.44*o("FTA")-o("OR")+o("TO")
            if min(fga,poss,oposs)<10 or fga<a3 or fgm<m3:break
            sides[tid]=(poss,s("Score")/poss,o("Score")/oposs,(fgm-m3)/max(1,fga-a3),m3/max(1,a3),a3/fga,s("FTM")/max(1,fta),fta/fga,s("OR")/max(1,s("OR")+o("DR")),s("TO")/poss)
        if len(sides)==2:out[gid]=sides
    return out

def basketball_features(games,profiles):
    prior=[68,1.02,1.02,.49,.34,.36,.70,.32,.29,.18]
    hist=defaultdict(lambda:deque(maxlen=12)); adj=defaultdict(lambda:deque(maxlen=12)); opphist=defaultdict(lambda:deque(maxlen=12))
    finals=sorted([g for g in games if g.scores and g.date+mbb.GUARD<=NOW],key=lambda g:(g.date,g.id));j=0
    for g in sorted(games,key=lambda g:(g.date,g.id)):
        while j<len(finals) and finals[j].date+mbb.GUARD<=g.date:
            prev=finals[j]; h,a=(prev.season,prev.home_id),(prev.season,prev.away_id);d=profiles.get(prev.id,{})
            if h[1] in d and a[1] in d:
                oldh=shrink(hist[h],prior); olda=shrink(hist[a],prior)
                ph,pa=d[h[1]],d[a[1]]
                # residual relative to opponent's pregame rates; no target game information in the opposing rating.
                for t,o,p,q,oldopp in [(h,a,ph,pa,olda),(a,h,pa,ph,oldh)]:
                    hist[t].append(p);opphist[t].append(q)
                    adj[t].append((p[0]-oldopp[0],p[1]-oldopp[2],p[2]-oldopp[1]))
            j+=1
        h,a=(g.season,g.home_id),(g.season,g.away_id)
        if min(len(hist[h]),len(hist[a]))<4:yield g,None;continue
        hh,aa=shrink(hist[h],prior),shrink(hist[a],prior)
        hd,ad=shrink(opphist[h],prior),shrink(opphist[a],prior)
        ha,ab=shrink(adj[h],[0,0,0]),shrink(adj[a],[0,0,0])
        # matchup-specific adjusted PPPs and interaction. Fit model is free to shrink coefficients.
        possessions=(hh[0]+aa[0])/2
        hp=1.02+ha[1]+ab[2];ap=1.02+ab[1]+ha[2]
        shot=lambda x,y: ((1-(x[5]+y[5])/2)*(x[3]+y[3]) + (x[5]+y[5])/2*1.5*(x[4]+y[4]))
        v=[*hh,*aa,*hd,*ad,*ha,*ab,possessions,hp,ap,possessions*(hp+ap),possessions*(hp-ap),shot(hh,ad),shot(aa,hd)]
        yield g,v

def report(base,new,test,raw_lines,kind):
    N=len(test);b=np.asarray(base);c=np.asarray(new);margin=np.array([g.scores[0]-g.scores[1] for g,_,_ in test]);total=np.array([sum(g.scores) for g,_,_ in test]);y=np.column_stack([margin,total])
    result={'n':N}
    for key,p in [('base',b),('new',c)]:
        errs=abs(p-y)
        result[key]={'margin_mae':float(errs[:,0].mean()),'total_mae':float(errs[:,1].mean()),'score_mae':float(np.mean(abs(np.column_stack([(p[:,1]+p[:,0])/2,(p[:,1]-p[:,0])/2])-np.array([g.scores for g,_,_ in test])))),'winner_hits':int(np.sum(np.sign(p[:,0])==np.sign(margin)))}
    # Exact timestamp/source verification is separate from retrospective predictions; quotes matched by ID only after verification.
    for name,col in [('spread',0),('total',1)]:
      sub=[]
      for i,(g,_,_) in enumerate(test):
        if g.id in raw_lines and name in raw_lines[g.id]:
            line=raw_lines[g.id][name]; target=-line if name=='spread' else line
            act=np.sign(y[i,col]-target); bb=np.sign(b[i,col]-target);nn=np.sign(c[i,col]-target)
            if act and bb and nn:sub.append((act==bb,act==nn))
      if sub:result[name]={'paired':len(sub),'base_hits':int(sum(x[0] for x in sub)),'new_hits':int(sum(x[1] for x in sub))}
    return result

def backtest(rows,extras,trainer,predictor,years,lines,kind):
    merged=[(r[0],r[1],r[2],e) for r,(g,e) in zip(rows,extras,strict=True) if r[0].id==g.id and g.scores is not None]
    width=len(next(e for g,x,p,e in merged if e is not None))
    out={}
    for yr in years:
        train=[(g,x,p,e) for g,x,p,e in merged if g.season<yr]
        test=[(g,x,p,e) for g,x,p,e in merged if g.season==yr and e is not None]
        a=[(g,x,p) for g,x,p,e in train]; z=[(g,x+list(e if e is not None else [0]*width)+[int(e is not None)],p) for g,x,p,e in train]
        b=[(g,x,p) for g,x,p,e in test]; w=[(g,x+list(e)+[1],p) for g,x,p,e in test]
        if not b:continue
        pred0=predictor(trainer(a),b);pred1=predictor(trainer(z),w)
        result=report(pred0,pred1,b,lines,kind)
        if kind=='mbb':
            hybrid=np.asarray(pred0).copy()
            hybrid[:,1]=np.asarray(pred1)[:,1]
            result['totals_only_hybrid']=report(pred0,hybrid,b,lines,kind)
            if yr==2027 and '--simulation' in __import__('sys').argv:
                from college import simulate
                cal=simulate.read_calibration()['NCAAM']
                totals=[0,0,0,0,0,0,0] # count, hits base/new, pushes/no pick, exact margin count check
                paired=[]
                for (g,x,p),old,new in zip(b,pred0,hybrid):
                    quote=lines.get(g.id,{})
                    if 'total' not in quote:continue
                    xline=quote['total']
                    row={'id':g.id,'kickoff':g.date.isoformat(),'lines':{'total':xline,**({'home_spread':quote['spread']} if 'spread' in quote else {})},'regular':mbb.scores(p),'ml':mbb.scores(old)}
                    a=simulate.simulate(row,cal,'NCAAM')['models']['ml']
                    ref=row['ml']['total'];row['ml']=mbb.scores(new);row['ml_variant']='scoring_context_total_v1';row['ml_simulation_reference_total']=ref
                    z=simulate.simulate(row,cal,'NCAAM')['models']['ml']
                    for k in ('winner','spread','margin_range'):
                        assert a.get(k)==z.get(k)
                    totals[0]+=1
                    actual=np.sign(sum(g.scores)-xline)
                    d0=np.sign(a['total']['over']-a['total']['under']);d1=np.sign(z['total']['over']-z['total']['under'])
                    if not actual:totals[3]+=1
                    elif not d0 or not d1:totals[4]+=1
                    else:
                        totals[1]+=int(d0==actual);totals[2]+=int(d1==actual);totals[5]+=1
                    if actual:
                        paired.append((float((a['total']['over']/(a['total']['over']+a['total']['under'])-(actual>0))**2),float((z['total']['over']/(z['total']['over']+z['total']['under'])-(actual>0))**2)))
                result['simulated_total_comparison']={'all_exact_quotes':totals[0],'paired_decided':totals[5],'baseline_hits':totals[1],'challenger_hits':totals[2],'actual_pushes':totals[3],'no_decision':totals[4],'baseline_brier':float(np.mean(np.array(paired)[:,0])),'challenger_brier':float(np.mean(np.array(paired)[:,1])),'margin_draw_invariance':True,'calibration_year':cal['error_season']}

        # paired Regular: compare explicit product with existing formula using fixed 25% blend (prespecified).
        if kind=='mbb':
            base=np.array([p for g,x,p,e in test]);chall=base.copy()
            for i,(g,x,p,e) in enumerate(test):
                total=e[-4]; margin=e[-3]+(0 if g.neutral else 3.3)
                chall[i]=.75*base[i]+.25*np.array([margin,total])
            result['regular_25pct_product']=report(base,chall,b,lines,kind)
        out[yr]=result
        print(kind,yr,json.dumps(result),flush=True)
    return out

def exact_lines(games,filename):
    locks=json.loads(read(ROOT/'data'/filename))['records'];out={}
    for g in games:
        if g.id not in locks:continue
        r=locks[g.id]; t=g.date if hasattr(g,'date') else g.time
        if r.get('final')!=list(g.scores or ()) or r.get('teams')!=[g.home_id,g.away_id] or datetime.fromisoformat(r['kickoff'])!=t:continue
        for name in ['spread','total']:
            v=r.get('markets',{}).get(name,{})
            try:
                c,q=datetime.fromisoformat(v['captured']),v['quote']
                obs,qt=map(datetime.fromisoformat,[q['observed'],q['quoted']])
                if not (qt<=obs<=c<t and 10*60<=(t-c).total_seconds()<=55*60 and 10*60<=(t-obs).total_seconds()<=55*60 and (c-qt).total_seconds()<=7200):continue
                out.setdefault(g.id,{})[name]=float(q['values'][0])
            except (ValueError,KeyError,TypeError,IndexError):continue
    return out

def run_mbb():
    d=ROOT/'data'; raw=lambda name:read(d/(name+'.csv'))
    reg,tour=raw('MRegularSeasonCompactResults'),raw('MNCAATourneyCompactResults')
    dr,dt=raw('MRegularSeasonDetailedResults'),raw('MNCAATourneyDetailedResults')
    games=mbb.historical(reg,tour,raw('MTeams'),raw('MSeasons'))
    boxes=mbb.historical_advanced(dr,dt);profiles=mbb_profiles(dr,dt)
    if (d/'mbb2027.csv').exists() and (d/'box2027.csv').exists():
        schedule,box=raw('mbb2027'),raw('box2027')
        games=[g for g in games if g.season<2027]+mbb.current_schedule(schedule,2027)
        boxes.update(mbb.current_box_advanced(box));profiles.update(mbb_espn_profiles(box))
    rows=list(mbb.feature_rows(games,NOW,boxes))
    out=backtest(rows,basketball_features(games,profiles),mbb.fit,mbb.predict,[2027] if '--simulation' in __import__('sys').argv else [2024,2025,2026,2027],exact_lines(games,'mbb-locks.json'),'mbb')
    (ROOT/('mbb-simulation-output.json' if '--simulation' in __import__('sys').argv else 'mbb-output.json')).write_text(json.dumps(out,indent=2))


def cfb_drives(games):
    by_year=defaultdict(dict)
    for g in games:
        if g.scores:by_year[g.season][g.id]={g.home_id,g.away_id}
    drives={}; profiles={}
    for year in sorted(by_year):
        path=ROOT/'cfbdata'/f'dr{year}.gz'; raw=gzip.decompress(path.read_bytes()).decode() if path.exists() else (read(ROOT/'cfbdata'/f'dr{year}') if (ROOT/'cfbdata'/f'dr{year}').exists() else None)
        if raw is None:continue
        drives.update(pace.parse_drives(raw,by_year[year]))
        seen={};bad=set()
        for r in csv.DictReader(raw.splitlines()):
            gid,tid,did=[r[k] for k in ('game_id','team_id','drive_id')]
            if gid not in by_year[year]:continue
            try:
                period=int(r['start_period']);plays=int(r['offensive_plays']);start=int(r['start_yard_line']);yards=int(r['yards']); res=r['result']
            except (TypeError,ValueError):continue
            if tid not in by_year[year][gid] or not did.isdecimal() or not 1<=period<=4 or not 1<=plays<=30 or not 0<=start<=100:continue
            if res in ('END OF HALF','END OF GAME','END OF REGULATION'):continue
            row=(tid,period,plays,start,yards,res)
            if (gid,did) in seen and seen[gid,did]!=row:bad.add(gid)
            seen[gid,did]=row
        per=defaultdict(lambda:defaultdict(list))
        for (gid,_),row in seen.items():
            if gid not in bad:per[gid][row[0]].append(row[1:])
        for gid,teams in per.items():
            if len(teams)!=2:continue
            info={}
            for tid,rr in teams.items():
                if not 6<=len(rr)<=24:break
                # Offensive drive result only; TD approximated as 7, field goal 3, no defensive scores.
                arr=np.array([(float(p),float(s),float(y),7 if r=='TD' else 3 if r=='FG' else 0, int(r=='TD'),int(r=='FG'),int(r in ('FUMBLE','INT','INTERCEPTION')), int(r=='PUNT'), int(r in ('TD','FG') and s>=25)) for period,p,s,y,r in rr])
                # no red-zone travel estimate without play-by-play; score finishing and field position instead.
                info[tid]=(len(rr),*arr.mean(axis=0))
            if len(info)==2:profiles[gid]=info
    return drives,profiles

def football_features(games,profiles):
    # drives, plays, field position as yards-to-goal, yards/drive, points/drive, TD rate, FG rate, turnover rate, punt rate, long-field score rate
    prior=[12,5.5,72,29,2.15,.24,.16,.12,.39,.29]
    hist=defaultdict(lambda:deque(maxlen=10)); opphist=defaultdict(lambda:deque(maxlen=10));adj=defaultdict(lambda:deque(maxlen=10))
    finals=sorted([g for g in games if g.scores and g.time+cfb.FINAL_GUARD<=NOW],key=lambda g:(g.time,g.id));j=0
    for g in sorted(games,key=lambda g:(g.time,g.id)):
        while j<len(finals) and finals[j].time+cfb.FINAL_GUARD<=g.time:
            prev=finals[j];h,a=(prev.season,prev.home_id),(prev.season,prev.away_id);d=profiles.get(prev.id,{})
            if h[1] in d and a[1] in d:
                oldh,olda=shrink(hist[h],prior),shrink(hist[a],prior)
                oldhd,oldad=shrink(opphist[h],prior),shrink(opphist[a],prior)
                ph,pa=d[h[1]],d[a[1]]
                for t,p,q,o,od in [(h,ph,pa,olda,oldad),(a,pa,ph,oldh,oldhd)]:
                    hist[t].append(p);opphist[t].append(q)
                    adj[t].append((p[4]-od[4],q[4]-o[4],p[0]-o[0]))
            j+=1
        h,a=(g.season,g.home_id),(g.season,g.away_id)
        if min(len(hist[h]),len(hist[a]))<3:yield g,None;continue
        hh,aa=shrink(hist[h],prior),shrink(hist[a],prior)
        hd,ad=shrink(opphist[h],prior),shrink(opphist[a],prior)
        ha,ab=shrink(adj[h],[0,0,0]),shrink(adj[a],[0,0,0])
        possessions=(hh[0]+aa[0])/2
        hp=2.15+ha[0]+ab[1];ap=2.15+ab[0]+ha[1]
        yield g,[*hh,*aa,*hd,*ad,*ha,*ab,possessions,hp,ap,possessions*(hp+ap),possessions*(hp-ap)]

def run_cfb():
    d=ROOT/'cfbdata';games=[]
    for p in sorted(d.glob('sch*')):games.extend(cfb.load_games(read(p),int(p.name[3:])))
    adv={}
    keys=[('off_epa','off_epa'),('def_epa','def_epa'),('off_success','off_success_rate'),('def_success','def_success_rate'),('pass_epa','off_pass_epa'),('rush_epa','off_rush_epa')]
    for p in d.glob('adv*'):
        for r in csv.DictReader(read(p).splitlines()):
            adv[(str(r['game_id']),str(r['team_id']))]={k:cfb.number(r.get(v)) for k,v in keys}
    drives,profiles=cfb_drives(games);print('cfb drives',len(drives),'profile',len(profiles),flush=True)
    base=list(cfb.features(games,NOW,adv));signals=pace.pace_by_game(games,drives,NOW,cfb.FINAL_GUARD)
    rows=pace.extend(base,signals)
    extra=[(g,e if g.id in signals else None) for g,e in football_features(games,profiles)]
    out=backtest(rows,extra,cfb.train,cfb.predict,[2023,2024,2025,2026],exact_lines(games,'cfb-locks.json'),'cfb')
    (ROOT/'cfb-output.json').write_text(json.dumps(out,indent=2))

if __name__=='__main__':
    import sys
    (run_cfb if 'cfb' in sys.argv else run_mbb)()
