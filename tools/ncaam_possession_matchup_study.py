"""Research: can own/opponent foul and rebounding profiles improve NCAAM ML?"""
import argparse
from collections import defaultdict, deque
import csv
from datetime import datetime, timezone
import io
import json
from math import isfinite
from pathlib import Path
from statistics import mean

from college_basketball import project as mbb
from tools.ncaa_opponent_study import Inputs, load_mbb


def profiles(*archives):
    out, conflicts = {}, set()
    for raw in archives:
        for r in csv.DictReader(io.StringIO(raw)):
            try:
                ids = tuple(str(int(r[p+"TeamID"])) for p in ("W", "L"))
                key = "-".join((str(int(r["Season"])), str(int(r["DayNum"])), *ids))
                sides = [tuple(int(r[p+k]) for k in ("OR", "DR", "FTA", "FGA", "PF"))
                         for p in ("W", "L")]
            except (KeyError, ValueError, TypeError):
                continue
            if ids[0] == ids[1] or any(min(s)<0 or max(s)>160 or s[3]<10 for s in sides):
                continue
            v = dict(zip(ids, sides))
            if key in out and out[key] != v:
                conflicts.add(key)
            out[key] = v
    return {k:v for k,v in out.items() if k not in conflicts}


def espn_profiles(raw):
    out=defaultdict(dict)
    conflicts=set()
    fields=("offensive_rebounds","defensive_rebounds","free_throws_attempted","field_goals_attempted","fouls")
    for r in csv.DictReader(io.StringIO(raw)):
        try:
            game,team,opp=(r[k] for k in ("game_id","team_id","opponent_team_id"))
            vals=tuple(int(float(r[k])) for k in fields)
        except (KeyError,TypeError,ValueError,OverflowError):
            continue
        if not all(k.isdecimal() for k in (game,team,opp)) or team==opp or min(vals)<0 or max(vals)>160 or vals[3]<10:
            continue
        value=opp,vals
        if team in out[game] and out[game][team]!=value:
            conflicts.add(game)
        out[game][team]=value
    return {g:{t:pair[1] for t,pair in v.items()} for g,v in out.items()
            if g not in conflicts and len(v)==2 and all(v.get(other,(0,))[0]==t for t,(other,_) in v.items())}


def rates(hist):
    sums = [0.0]*8
    for i,(own,opp) in enumerate(reversed(hist)):
        w=.89**i
        o,d,ft,fg,pf=own
        oo,od,oft,ofg,opf=opp
        for j,v in enumerate((o,o+od,oo,oo+d,ft,fg,oft,ofg)):
            sums[j]+=w*v
    return [(n+p*r)/(d+p) for n,d,p,r in zip(sums[::2],sums[1::2],(65,65,120,120),(.29,.29,.32,.32))]


WIDTH = 20

def matchup_rows(games,observed,now):
    ordered=sorted(games,key=lambda g:(g.date,g.id))
    finals=[g for g in ordered if g.scores is not None and g.date+mbb.GUARD<=now]
    history=defaultdict(lambda:deque(maxlen=12))
    i=0
    for game in ordered:
        while i<len(finals) and finals[i].date+mbb.GUARD<=min(now,game.date):
            old=finals[i]
            vals=observed.get(old.id,{})
            h,a=old.home_id,old.away_id
            if h!=a and h in vals and a in vals:
                history[old.season,h].append((vals[h],vals[a]))
                history[old.season,a].append((vals[a],vals[h]))
            i+=1
        h,a=(history[game.season,k] if k else () for k in (game.home_id,game.away_id))
        if min(len(h),len(a))<4:
            yield game,None
            continue
        hp,ap=rates(h),rates(a)
        hr,ar=(hp[0]+ap[1])/2,(ap[0]+hp[1])/2
        hf,af=(hp[2]+ap[3])/2,(ap[2]+hp[3])/2
        x=[*hp,*ap,len(h),len(a),hr,ar,hf,af,hr-ar,hr+ar,hf-af,hf+af,hp[0]-ap[1],hp[2]-ap[3]]
        assert len(x)==WIDTH and all(isfinite(v) for v in x)
        yield game,x


def compare(games,boxes,observed,years,now):
    rows=[]
    for (g,x,p),(other,style) in zip(mbb.feature_rows(games,now,boxes),matchup_rows(games,observed,now),strict=True):
        assert g is other
        if g.scores is not None and g.date+mbb.GUARD<=now:
            rows.append(((g,x,p),(g,[*x,*(style or [0.]*WIDTH),int(style is not None)],p),style is not None))
    output={}
    for year in years:
        training=[r for r in rows if r[0][0].season<year]
        slate=[r for r in rows if r[0][0].season==year]
        eligible=[r for r in slate if r[2]]
        tr0,tr1,_=map(list,zip(*training))
        te0,te1,_=map(list,zip(*eligible))
        base=mbb.predict(mbb.fit(tr0),te0)
        new=mbb.predict(mbb.fit(tr1),te1)
        games_n=hits_a=hits_b=base_only=new_only=0
        errors=[[],[],[],[]]
        for (g,_,_),b,c in zip(te0,base,new,strict=True):
            bp,cp=mbb.scores(b),mbb.scores(c)
            target=g.scores[0]-g.scores[1]
            total=sum(g.scores)
            bm,cm=bp["home_margin"],cp["home_margin"]
            if target and bm and cm:
                games_n+=1
                a=(bm>0)==(target>0); b=(cm>0)==(target>0)
                hits_a+=a; hits_b+=b; base_only+=a and not b; new_only+=b and not a
            for es,e in zip(errors,(abs(bm-target),abs(cm-target),abs(bp["total"]-total),abs(cp["total"]-total))):es.append(e)
        output[year]={"training":len(training),"season_games":len(slate),"eligible":len(eligible),"decided_pairs":games_n,
            "baseline_winners":hits_a,"challenger_winners":hits_b,"baseline_only":base_only,"challenger_only":new_only,
            **dict(zip(("baseline_margin_mae","challenger_margin_mae","baseline_total_mae","challenger_total_mae"),map(mean,errors)))}
        print(year,output[year],flush=True)
    return output


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache",type=Path,default=Path("/tmp/mbb-possession-inputs-1212"))
    p.add_argument("--output",type=Path,default=Path("/tmp/mbb-possession-study-1212.json"))
    p.add_argument("--years",type=int,nargs="+",default=(2024,2025,2026))
    p.add_argument("--offline",action="store_true")
    a=p.parse_args(); a.cache.mkdir(parents=True,exist_ok=True)
    inputs=Inputs(a.cache,a.offline)
    games,boxes=load_mbb(inputs,max(a.years))
    obs=profiles(inputs.fetch("detailed",mbb.DETAILED_URL),inputs.fetch("tourney_detailed",mbb.TOURNEY_DETAILED_URL))
    if 2027 in a.years:
        games=[g for g in games if g.season<2027]
        schedule=inputs.fetch("schedule_2027",mbb.SCHEDULE_URL.format(season=2027))
        livebox=inputs.fetch("box_2027",mbb.TEAM_BOX_URL.format(season=2027))
        games.extend(mbb.current_schedule(schedule,2027))
        boxes.update(mbb.current_box_advanced(livebox))
        obs.update(espn_profiles(livebox))
    res=compare(games,boxes,obs,a.years,datetime.now(timezone.utc))
    a.output.write_text(json.dumps({"method":"Same production ML; add prior same-season four-factor matchup block. No DK lines in historical archive.",
                                   "input_sha256":inputs.digests,"holdouts":res},indent=2)+"\n")


if __name__=="__main__":
    main()
