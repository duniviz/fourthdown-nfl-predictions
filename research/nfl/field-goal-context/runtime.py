"""Standalone research FG residual runtime. Does not modify predictions or locks."""
from datetime import datetime,timezone
from math import isfinite
import re
def stamp(v):
    if not isinstance(v,str):raise ValueError("missing timestamp")
    d=datetime.fromisoformat(v.replace("Z","+00:00"))
    if d.tzinfo is None:raise ValueError("naive timestamp")
    return d.astimezone(timezone.utc)
def score(model,x):
    if not isinstance(x,list) or not all(isinstance(v,(int,float)) and not isinstance(v,bool) and isfinite(v) for v in x):raise ValueError("bad feature row")
    mean,scale,coef=[model[k] for k in ['mean','scale','coefficient']]
    if not all(isinstance(v,list) and len(v)==len(x) for v in [mean,scale,coef]):raise ValueError("feature schema mismatch")
    if not all(isinstance(v,(int,float)) and not isinstance(v,bool) and isfinite(v) for v in mean+scale+coef+[model['intercept']]) or any(v<=0 for v in scale):raise ValueError("bad coefficients")
    return float(model['intercept']+sum(c*(v-m)/s for c,v,m,s in zip(coef,x,mean,scale)))
def candidate_residual(artifact,game,now_utc,variant='opportunity',verified_kickers=None):
    """Return a research residual or a fail-closed reason; never updates production centers.

    Required trusted game identity: game_id, season, week, home, away, kickoff_utc;
    caller must explicitly supply is_locked=False from the lock registry.
    Kicker variant additionally requires a pregame, exact-team identity receipt per side.
    """
    try:
        now=stamp(now_utc);kick=stamp(game['kickoff_utc']);built=stamp(artifact['generated_at_utc'])
        if variant not in ['opportunity','recent_kicker']:raise ValueError("unsupported variant")
        if artifact.get('schema_version')!=1 or artifact.get('research_only') is not True or artifact.get('production_eligible') is not False:raise ValueError("research-only artifact required")
        if game.get('is_locked') is not False or not built<=now<kick or built>=kick:raise ValueError("after kickoff, locked, or stale identity")
        if artifact.get('previous_week_complete') is not True or artifact.get('training_games',0)<250 or artifact.get('previous_week_games',0)<8:raise ValueError("incomplete prior-week evidence")
        if artifact.get('season')!=game['season'] or artifact.get('week')!=game['week'] or artifact.get('training_through_season')!=game['season'] or artifact.get('training_through_week')!=game['week']-1:raise ValueError("week mismatch")
        if not re.fullmatch(r'[a-f0-9]{64}',artifact['source_schedule_sha256']) or not isinstance(artifact['sources_sha256'],dict) or set(artifact['sources_sha256'])!={f'pbp-{y}.parquet' for y in range(2018,game['season']+1)} or not all(re.fullmatch(r'[a-f0-9]{64}',v) for v in artifact['sources_sha256'].values()):raise ValueError("missing source provenance")
        rows=[r for r in artifact['games'] if r['game_id']==game['game_id']]
        if len(rows)!=1:raise ValueError("ambiguous game")
        r=rows[0]
        if any(r[k]!=game[k] for k in ['home','away','season','week']) or stamp(r['kickoff_utc'])!=kick:raise ValueError("game identity mismatch")
        if variant=='recent_kicker':
            if not isinstance(verified_kickers,dict):raise ValueError("no verified pregame kicker identities")
            for side in ['home','away']:
                v=verified_kickers[side]
                if v.get('verified') is not True or v.get('source') not in ['official_roster_and_depth_chart','official_starter_receipt']:raise ValueError("unverified kicker receipt")
                if v.get('team')!=r[side] or v.get('game_id')!=r['game_id'] or v.get('gsis_id')!=r['prior_kicker'][side] or not r['prior_kicker'][side]:raise ValueError("kicker changed or mismatched")
                if not stamp(v['captured_at_utc'])<=now<kick or stamp(v['kickoff_utc'])!=kick:raise ValueError("invalid kicker receipt time/game")
        vals={}
        for m in ['base',variant]:
            rows=r['features'][m]
            lengths={'base':20,'opportunity':26,'recent_kicker':35}
            if any(len(rows.get(side,[]))!=lengths[m] for side in ['home','away']):raise ValueError('unexpected feature schema')
            vals[m]=sum(score(artifact['models'][m],rows[side]) for side in ['home','away'])
        delta=vals[variant]-vals['base']
        if not isfinite(delta) or abs(delta)>8:raise ValueError("outlier residual")
        return {'eligible':True,'research_only':True,'variant':variant,'delta':round(delta,6),'baseline_research_total':round(vals['base'],6),'candidate_research_total':round(vals[variant],6),'generated_at_utc':artifact['generated_at_utc']}
    except (ValueError,TypeError,KeyError,IndexError,OverflowError,AttributeError) as e:
        return {'eligible':False,'research_only':True,'delta':None,'reason':str(e)}
