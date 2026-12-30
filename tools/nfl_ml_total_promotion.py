"""Weekly, prospective-only production score selection.

No historical replay can trigger a promotion. Direct probability stays in the Lab.
"""
from datetime import timedelta
from collections import defaultdict
from math import comb
from tools.nfl_ml_totals_lab import index,cutoff,signature,final_total,num,score_position,clock
from live.game_pregame_observations import dt
VERSION="nfl-total-guarded-promotion-v1"
METHODS=("base","points_per_play","advanced_scoring","combined_scoring","recent_combined","recent_bias")
DEFAULT="combined_scoring"
MIN_GAMES=24
MIN_WEEKS=2
RECENT_WEEKS=6
DECAY=.85
MAX_MAE_TOLERANCE=.25

def current(policy):
    return policy.get("method") if policy.get("version")==VERSION and policy.get("method") in METHODS else DEFAULT

def week_age(target,earlier):
    return (target[0]-earlier[0])*18+target[1]-earlier[1]-1

def candidate_total(r,method):
    if method=="base":return r.get("ml")
    return (r.get("candidates",{}).get(method) or {}).get("total")

def evaluate(previous,target,records,locks,finals,now,previous_week_complete):
    incumbent=current(previous)
    prior=previous.get("effective_week")
    if isinstance(prior,list) and tuple(prior)>=target:return previous
    scores={};eligible=[]
    l,f=index(locks),index(finals)
    for r in index(records).values():
        if not all(type(x) is int for x in cutoff(r)) or not 0<=week_age(target,cutoff(r))<RECENT_WEEKS:continue
        kick,freeze,grade=(dt(r.get(k)) for k in ("kickoff_utc","frozen_at","graded_at"))
        lock=l.get(r.get("game_id"))
        if (r.get("live_selected_method")!=incumbent or not lock or not all((kick,freeze,grade))
            or not freeze<kick<grade<=now or now<kick+timedelta(hours=8) or signature(lock)!=r.get("lock_sha256")
            or not num(r.get("actual")) or r["actual"]!=final_total(lock,f.get(r["game_id"]))
            or not num(r.get("live_selected_ml")) or not num(r.get("line"))):continue
        eligible.append(r)
    for method in METHODS:
        if method==incumbent:continue
        paired=[];no_picks=0;weeks=defaultdict(lambda:[0,0])
        for r in eligible:
            x=candidate_total(r,method);base=r["live_selected_ml"];line=r["line"];actual=r["actual"]
            if not num(x) or actual==line:continue
            old,new=score_position(base,line,actual),score_position(x,line,actual)
            if new=="no_pick" and old!="no_pick":no_picks+=1
            if old not in ("hit","miss") or new not in ("hit","miss"):continue
            oh,nh=old=="hit",new=="hit"
            paired.append((oh,nh,abs(base-actual),abs(x-actual),DECAY**week_age(target,cutoff(r))))
            weeks[cutoff(r)][0]+=oh;weeks[cutoff(r)][1]+=nh
        n=len(paired);wins=sum(b and not a for a,b,_,_,_ in paired);losses=sum(a and not b for a,b,_,_,_ in paired);discordant=wins+losses
        # A paired statistical diagnostic, not proof of profit or the promotion gate.
        p=sum(comb(discordant,k) for k in range(wins,discordant+1))/2**discordant if discordant and wins>losses else 1.0
        weight=sum(w for *_,w in paired)
        mae_old=sum(a*w for _,_,a,_,w in paired)/weight if n else None
        mae_new=sum(b*w for _,_,_,b,w in paired)/weight if n else None
        weighted_hit_gain=sum((int(b)-int(a))*w for a,b,_,_,w in paired)/weight if n else 0
        # Require the most recent tested week not to regress.
        latest=weeks[max(weeks)] if weeks else [0,0]
        passing=bool(previous_week_complete and n>=MIN_GAMES and len(weeks)>=MIN_WEEKS and no_picks==0 and wins>losses
                     and wins-losses>=2 and weighted_hit_gain>0 and mae_new is not None and mae_new<=mae_old+MAX_MAE_TOLERANCE
                     and latest[1]>=latest[0])
        scores[method]={"decisions":n,"weeks":len(weeks),"incumbent_hits":sum(a for a,_,_,_,_ in paired),
          "challenger_hits":sum(b for _,b,_,_,_ in paired),"gains":wins,"losses":losses,"p_value_diagnostic":round(p,8),"weighted_hit_gain":round(weighted_hit_gain,6),
          "incumbent_mae":round(mae_old,6) if n else None,"challenger_mae":round(mae_new,6) if n else None,"new_no_picks":no_picks,"qualifies":passing}
    winner=min((m for m,v in scores.items() if v["qualifies"]),key=lambda m:(-scores[m]["weighted_hit_gain"],scores[m]["challenger_mae"],m),default=incumbent)
    return {"version":VERSION,"effective_week":list(target),"method":winner,"previous_method":incumbent,
        "evaluated_at":now.isoformat(),"previous_week_complete":previous_week_complete,
        "automatic_promotion":True,"direct_probability":"lab_only",
        "promoted":winner!=incumbent,"comparisons":scores,"threshold":{"min_decisions":MIN_GAMES,"min_weeks":MIN_WEEKS,
        "lookback_weeks":RECENT_WEEKS,"weekly_decay":DECAY,"minimum_net_hit_gain":2,"max_weighted_mae_regression":MAX_MAE_TOLERANCE}}
