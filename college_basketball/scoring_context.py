"""Opponent-adjusted scoring context from completed prior basketball boxes only.
Team profiles are season-local and use the existing eight-hour final guard.
This module never requests external feeds or modifies archived projection locks.
"""
import csv
from collections import defaultdict, deque
from math import isfinite

def shrink(hist,prior,weight=3):
    import numpy as np
    if not hist:return np.array(prior,float)
    w=.9**np.arange(len(hist)-1,-1,-1)
    return (np.array(prior)*weight+np.asarray(hist).T@w)/(weight+w.sum())

# Per-side profile: possessions, offensive PPP, defensive PPP, 2P%, 3P%, 3PA/FGA, FT%, FT attempt rate, OR rate, TO rate.
def mbb_profiles(reg,tour):
    out={}
    conflicts=set()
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
            if len(sides)==2 and all(all(isfinite(n) for n in v) for v in sides.values()):
                if gid in out and out[gid]!=sides:conflicts.add(gid)
                out[gid]=sides
    return {gid:v for gid,v in out.items() if gid not in conflicts}

def mbb_espn_profiles(raw):
    games=defaultdict(dict)
    conflicts=set()
    fields={"FGA":"field_goals_attempted","FGM":"field_goals_made","FGA3":"three_point_field_goals_attempted","FGM3":"three_point_field_goals_made","FTA":"free_throws_attempted","FTM":"free_throws_made","OR":"offensive_rebounds","DR":"defensive_rebounds","TO":"total_turnovers","Score":"team_score"}
    for r in csv.DictReader(raw.splitlines()):
        try: vals={k:float(r[v]) for k,v in fields.items()}
        except (KeyError,ValueError,TypeError):continue
        gid,tid=r['game_id'],r['team_id']
        if not gid or not tid or not all(isfinite(n) for n in vals.values()):continue
        if tid in games[gid] and games[gid][tid]!=vals:conflicts.add(gid)
        games[gid][tid]=vals
    out={}
    for gid,teams in games.items():
        if len(teams)!=2 or gid in conflicts:continue
        sides={}
        for tid,t in teams.items():
            opp=next(v for k,v in teams.items() if k!=tid)
            s=t.__getitem__; o=opp.__getitem__; fga=s("FGA");a3=s("FGA3");fgm=s("FGM");m3=s("FGM3");fta=s("FTA")
            poss=fga+.44*fta-s("OR")+s("TO");oposs=o("FGA")+.44*o("FTA")-o("OR")+o("TO")
            if min(fga,poss,oposs)<10 or fga<a3 or fgm<m3:break
            sides[tid]=(poss,s("Score")/poss,o("Score")/oposs,(fgm-m3)/max(1,fga-a3),m3/max(1,a3),a3/fga,s("FTM")/max(1,fta),fta/fga,s("OR")/max(1,s("OR")+o("DR")),s("TO")/poss)
        if len(sides)==2 and all(all(isfinite(n) for n in v) for v in sides.values()):out[gid]=sides
    return out

WIDTH=53

def basketball_features(games,profiles,now,guard):
    prior=[68,1.02,1.02,.49,.34,.36,.70,.32,.29,.18]
    hist=defaultdict(lambda:deque(maxlen=12)); adj=defaultdict(lambda:deque(maxlen=12)); opphist=defaultdict(lambda:deque(maxlen=12))
    finals=sorted([g for g in games if g.scores and g.date+guard<=now],key=lambda g:(g.date,g.id));j=0
    for g in sorted(games,key=lambda g:(g.date,g.id)):
        while j<len(finals) and finals[j].date+guard<=min(now,g.date):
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
        assert len(v)==WIDTH
        yield g,v



def augment(rows, profiles, now, guard):
    """Append features only after generation; missing rows have an explicit flag."""
    contexts=dict((g.id,v) for g,v in basketball_features([r[0] for r in rows],profiles,now,guard))
    return [(g,[*x,*(contexts[g.id] if contexts[g.id] is not None else [0.0]*WIDTH),int(contexts[g.id] is not None)],p)
            for g,x,p in rows], contexts


def fit_total(rows, half_life):
    """Identical total estimator to the incumbent 55% Ridge / 45% HGB recipe."""
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from threadpoolctl import threadpool_limits
    x=[r[1] for r in rows]; latest=max(r[0].season for r in rows)
    y=[sum(r[0].scores) for r in rows]
    w=[2**((r[0].season-latest)/half_life) for r in rows]
    with threadpool_limits(limits=2):
        ridge=make_pipeline(StandardScaler(),Ridge(alpha=30)).fit(x,y,ridge__sample_weight=w)
        boost=HistGradientBoostingRegressor(max_iter=140,max_leaf_nodes=14,min_samples_leaf=35,l2_regularization=9,learning_rate=.05,random_state=26).fit(x,y,sample_weight=w)
    return ridge,boost


def predict_total(models,rows):
    from threadpoolctl import threadpool_limits
    if not rows:return []
    ridge,boost=models
    x=[r[1] for r in rows]
    with threadpool_limits(limits=2):
        return (.55*ridge.predict(x)+.45*boost.predict(x)).tolist()
