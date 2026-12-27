"""Research-only, dependency-free NFL QBR totals feature and artifact inference.
Use completed game schedule/PBP/QBR rows, no target-week outcome or target QB.
"""
import math
from collections import defaultdict,Counter
from datetime import datetime,timezone
BASE_NAMES=('points_for','points_against','epa','success','plays','pass_rate','pass_epa','rush_epa','def_epa','def_pass_epa','def_rush_epa','redzone','cpoe')
QBR_NAMES=('qbr_total','qbr_raw','pts_added_per_play','qb_plays','opp_qbr_total','opp_qbr_raw','opp_pts_added_per_play','opp_qb_plays','qualifier_dominance')
ALIASES={'LAR':'LA','JAC':'JAX','WSH':'WAS','OAK':'LV'}
SCHEMA='nflverse-prior-five-qualified-qbr-v1'
def team(value):return ALIASES.get(str(value),str(value))
def number(value):
    try:
        v=float(value)
        return v if math.isfinite(v) else None
    except (ValueError,TypeError,OverflowError):return None
def yes(value):return value is True or value==1
def avg(seq):
    v=[x for raw in seq if (x:=number(raw)) is not None]
    return sum(v)/len(v) if v else None
def clean_id(value):
    return str(value).split('.')[0] if value is not None else ''
def completed(s):
    return s.get('game_type')=='REG' and number(s.get('home_score')) is not None and number(s.get('away_score')) is not None
def target_prior(s,season,week):
    try:return int(s.get('season'))==season and int(s.get('week'))<week and s.get('game_type')=='REG'
    except (TypeError,ValueError):return False

def build_profiles(schedules,pbp,qbr,season,target_week):
    """Strictly prior-week team stats. Reject duplicate schedule identity/GSIS conflicts."""
    prior=[s for s in schedules if target_prior(s,season,target_week) and completed(s)]
    ids=Counter(s.get('game_id') for s in prior);schedule={s['game_id']:s for s in prior if ids[s['game_id']]==1}
    plays=defaultdict(list);score=defaultdict(lambda:[[],[]]);poss=defaultdict(set)
    for p in pbp:
        gid=p.get('game_id');s=schedule.get(gid)
        if s is None:continue
        t,o=team(p.get('posteam')),team(p.get('defteam'));h,a=team(s['home_team']),team(s['away_team'])
        if (v:=number(p.get('total_home_score'))) is not None:score[gid][0].append(v)
        if (v:=number(p.get('total_away_score'))) is not None:score[gid][1].append(v)
        if t in (h,a):poss[gid].add(t)
        if {t,o}!={h,a} or p.get('play_type') not in ('pass','run') or number(p.get('epa')) is None:continue
        plays[gid].append((t,o,p))
    off=defaultdict(list);deff=defaultdict(list);identity=set()
    for gid,items in plays.items():
        s=schedule[gid];h,a=team(s['home_team']),team(s['away_team'])
        if poss[gid]!={h,a} or not all(score[gid]) or (max(score[gid][0]),max(score[gid][1]))!=(float(s['home_score']),float(s['away_score'])):continue
        for t,o,p in items:
            off[(gid,t)].append(p);deff[(gid,o)].append(p)
            for field in ('passer_player_id','rusher_player_id'):
                pid=p.get(field)
                if isinstance(pid,str) and pid.startswith('00-'):identity.add((gid,t,pid))
    profiles={}
    for (gid,t),pp in off.items():
        dp=deff.get((gid,t));s=schedule[gid]
        if not dp:continue
        h=t==team(s['home_team'])
        profiles[(gid,t)]={'points_for':float(s['home_score'] if h else s['away_score']),'points_against':float(s['away_score'] if h else s['home_score']),
            'epa':avg(p['epa'] for p in pp),'success':avg(p.get('success') for p in pp),'plays':len(pp),'pass_rate':sum(p['play_type']=='pass' for p in pp)/len(pp),
            'pass_epa':avg(p['epa'] for p in pp if p['play_type']=='pass'),'rush_epa':avg(p['epa'] for p in pp if p['play_type']=='run'),
            'def_epa':avg(p['epa'] for p in dp),'def_pass_epa':avg(p['epa'] for p in dp if p['play_type']=='pass'),'def_rush_epa':avg(p['epa'] for p in dp if p['play_type']=='run'),
            'redzone':sum((v:=number(p.get('yardline_100'))) is not None and v<=20 for p in pp)/len(pp),'cpoe':avg(p.get('cpoe') for p in pp)}
    # Match each qualifying QB on exact NFLverse game, stable GSIS, team, opponent, week and ESPN game ID.
    qby=defaultdict(list);seen={}
    for r in qbr:
        gid=r.get('nflverse_game_id');s=schedule.get(gid);t=team(r.get('team_abb'));pid=r.get('gsis_id')
        if s is None or r.get('season_type')!='Regular' or not yes(r.get('qualified')) or (gid,t,pid) not in identity:continue
        h,a=team(s['home_team']),team(s['away_team'])
        if number(r.get('season'))!=season or number(r.get('week_num'))!=number(s.get('week')) or t not in (h,a) or team(r.get('opp_abb'))!=(a if t==h else h):continue
        if s.get('espn') is not None and clean_id(s.get('espn'))!=clean_id(r.get('game_id')):continue
        vals=tuple(number(r.get(k)) for k in ('qb_plays','qbr_total','qbr_raw','pts_added'))
        if any(v is None for v in vals) or vals[0]<10:continue
        key=(gid,t,pid)
        if key not in seen:seen[key]=vals
        elif seen[key]!=vals:seen[key]=None # conflicting duplicate is not evidence
    for (gid,t,pid),v in seen.items():
        if v is not None:qby[(gid,t)].append(v)
    qr={}
    for key,rows in qby.items():
        plays_n=sum(r[0] for r in rows)
        qr[key]={'qb_plays':plays_n,'qbr_total':sum(r[0]*r[1] for r in rows)/plays_n,'qbr_raw':sum(r[0]*r[2] for r in rows)/plays_n,
                 'pts_added_per_play':sum(r[3] for r in rows)/plays_n,'qualifier_dominance':max(r[0] for r in rows)/plays_n}
    for (gid,t),profile in profiles.items():
        s=schedule[gid];op=team(s['away_team']) if t==team(s['home_team']) else team(s['home_team'])
        profile.update(qr.get((gid,t),{}));profile.update({'opp_'+k:v for k,v in qr.get((gid,op),{}).items() if k!='qualifier_dominance'})
    return profiles

def context(target,schedules,profiles,require_latest=True):
    """Build same prior-5 feature vector as the replay. Prospective mode also requires
    most recent scheduled prior game to be final and have valid QBR/PBP on both sides.
    Returns (vector, evidence) or (None, reason); never zero-fill missing data."""
    season=int(target['season']);week=int(target['week']);base=[float(week)];qb=[];evidence={}
    for t in (team(target['home_team']),team(target['away_team'])):
        prior=sorted([s for s in schedules if target_prior(s,season,week) and t in (team(s['home_team']),team(s['away_team']))],key=lambda s:(int(s['week']),str(s['game_id'])))
        if len({s['game_id'] for s in prior})!=len(prior):return None,'ambiguous_schedule'
        if not prior:return None,'prior_schedule_missing'
        last=prior[-1];available=[(s,profiles[(s['game_id'],t)]) for s in prior if completed(s) and (s['game_id'],t) in profiles][-5:]
        if len(available)<3:return None,'insufficient_completed_history'
        if require_latest and (available[-1][0]['game_id']!=last['game_id'] or any(number(available[-1][1].get(k)) is None for k in (*BASE_NAMES,*QBR_NAMES))):
            return None,'latest_completed_source_missing'
        for names,dest in ((BASE_NAMES,base),(QBR_NAMES,qb)):
            for key in names:
                valid=[v for _,row in available if (v:=number(row.get(key))) is not None]
                if len(valid)<3:return None,'insufficient_qualified_metric'
                dest.append(sum(valid)/len(valid))
        evidence[t]={'prior_game_ids':[s['game_id'] for s,_ in available],'latest_game_id':available[-1][0]['game_id']}
    return base+qb,evidence

def predict_delta(artifact,vector,season):
    """Pure stdlib Ridge inference, no runtime training or model replacement."""
    if artifact.get('schema')!=SCHEMA or artifact.get('target_season')!=season or len(vector)!=45 or any(number(v) is None for v in vector):return None
    predictions={}
    for key,width in (('base',27),('qbr',45)):
        try:
            model=artifact['models'][key];mean,scale,coef=model['mean'],model['scale'],model['coefs']
            if not len(mean)==len(scale)==len(coef)==width or not all(number(v) is not None for v in (*mean,*scale,*coef)) or min(scale)<=0:return None
            intercept=number(model['intercept'])
            if intercept is None:return None
            predictions[key]=intercept+sum((x-m)/s*c for x,m,s,c in zip(vector[:width],mean,scale,coef))
        except (TypeError,ValueError,KeyError):return None
    return {**predictions,'delta':predictions['qbr']-predictions['base']}
