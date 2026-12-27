"""Research-only, prospective TD forecast receipts and final grading.

Stored separately inside the existing snapshot and results JSON documents so
the normal player calibration and published forecast are never changed.
"""
from collections import defaultdict, Counter
from datetime import timedelta
import hashlib
import json
import re
from live.dk_identity import canonical_player, player_suffix,team,finite
from live.game_pregame_observations import dt

MARKETS={
    "player_pass_tds":"passing_tds","player_passing_touchdowns":"passing_tds",
    "player_rush_tds":"rushing_tds","player_rushing_touchdowns":"rushing_tds",
    "player_rec_tds":"receiving_tds","player_receiving_touchdowns":"receiving_tds",
    "player_anytime_td":"anytime_td"}
COUNT=("passing_tds","rushing_tds","receiving_tds")
PBP_COLUMNS=["game_id","play_id","home_team","away_team","total_home_score","total_away_score","touchdown","td_player_id","td_team","play_type","two_point_attempt"]

def identity(r):
    return str(r.get("game_id") or ""),str(r.get("player_id") or ""),str(r.get("stat_key") or "")

def price(value):
    n=finite(value)
    return n if n is not None and abs(n)>=100 else None

def forecast_hash(p):
    return hashlib.sha256(json.dumps(p,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def receipt_valid(r):
    kick,fore,provider,obs,saved=[dt(r.get(k)) for k in ("kickoff","forecast_at","quote_updated_at","quote_observed_at","saved_at")]
    if not all((kick,fore,provider,obs,saved)) or not (fore<=saved<kick and provider<=obs<=saved):return False
    if not all(identity(r)) or r.get("stat_key") not in (*COUNT,"anytime_td"):return False
    if r.get("source")!="DraftKings" or not re.fullmatch(r"[a-f0-9]{64}",str(r.get("projection_hash") or "")):return False
    if r.get("projection_unit")!=("probability" if r["stat_key"]=="anytime_td" else "count"):return False
    if not all(team(r.get(x)) for x in ("team","opponent","home","away")) or {r["team"],r["opponent"]}!={r["home"],r["away"]}:return False
    if saved-fore>timedelta(hours=36) or saved-obs>timedelta(hours=12) or saved-provider>timedelta(hours=12):return False
    line=finite(r.get("line"));proj=finite(r.get("projection"))
    if line is None or line<=0 or proj is None or proj<0:return False
    if r["stat_key"]=="anytime_td":
        return line==.5 and proj<=1 and price(r.get("yes_price")) is not None
    return price(r.get("over_price")) is not None and price(r.get("under_price")) is not None

def capture(existing,feed,odds,schedule,now):
    """Exact game, player, full-game market and current quote only.

    Do not touch earlier completed receipts, never backfill. Counts and anytime
    probability have intentionally different units; no anytime bet is inferred.
    """
    old={identity(r):r for r in existing}
    if odds.get("bookmaker")!="draftkings":return existing
    ftime=dt(feed.get("generated_at_utc"))
    if not ftime or ftime>now or now-ftime>timedelta(hours=36):return existing
    quotes=defaultdict(list);names=defaultdict(set)
    for p in feed.get("players",[]):
        key=(str(p.get("game_id")),canonical_player(p.get("player")),p.get("stat_key"))
        names[key].add(str(p.get("player_id")))
    for q in odds.get("rows",[]):
        mk=MARKETS.get(q.get("market_key"))
        k=dt(q.get("commence_time"));updated=dt(q.get("last_update"));seen=dt(q.get("observed_at_utc"))
        h,a=team(q.get("home_team")),team(q.get("away_team"))
        if not all((mk,k,updated,seen,h,a)) or h==a or q.get("bookmaker","draftkings")!="draftkings":continue
        if not updated<=seen<=now<k or now-seen>timedelta(hours=12) or now-updated>timedelta(hours=12):continue
        line=finite(q.get("line"))
        if line is None or line<=0:continue
        if mk=="anytime_td":
            yes=price(q.get("yes_price") if q.get("yes_price") is not None else q.get("over_price"))
            no=price(q.get("no_price") if q.get("no_price") is not None else q.get("under_price"))
            if line!=.5 or yes is None:continue
            values={"line":line,"yes_price":yes,"no_price":no}
        else:
            op,up=price(q.get("over_price")),price(q.get("under_price"))
            if op is None or up is None:continue
            values={"line":line,"over_price":op,"under_price":up}
        key=(canonical_player(q.get("player")),mk,h,a,k)
        quotes[key].append((seen,updated,values,q.get("player")))
    for p in feed.get("players",[]):
        gid,pid,mk=identity(p)
        if not gid or not pid or mk not in (*COUNT,"anytime_td"):continue
        if not p.get("player") or p.get("availability_status") in ("out","inactive","ir","suspended"):continue
        if len(names[(gid,canonical_player(p.get("player")),mk)])!=1:continue
        g=schedule.get(gid)
        if not g:continue
        k=dt(g.get("kickoff_utc"));h,a=team(g.get("home")),team(g.get("away"))
        t,o=team(p.get("team")),team(p.get("opponent"))
        if not all((k,h,a,t,o)) or {t,o}!={h,a} or t==o or not ftime<=now<k:continue
        proj=finite(p.get("projection_probability" if mk=="anytime_td" else "projection"))
        if proj is None or proj<0 or (mk=="anytime_td" and proj>1):continue
        qkey=(canonical_player(p.get("player")),mk,h,a,k)
        candidates=quotes.get(qkey,[])
        suffix=player_suffix(p.get("player"))
        if suffix:candidates=[x for x in candidates if player_suffix(x[3]) in ("",suffix)]
        elif len({player_suffix(x[3]) for x in candidates if player_suffix(x[3])})>1:continue
        if not candidates:continue
        # Newest exact main-line quote may not select between competing
        # alternate lines or contradictory prices at the same observation.
        seen=max(x[0] for x in candidates)
        best=[x for x in candidates if x[0]==seen]
        if len({json.dumps(x[2],sort_keys=True) for x in best})!=1:continue
        obs,updated,values,_=max(best,key=lambda x:x[1])
        try:digest=forecast_hash(p)
        except (TypeError,ValueError):continue
        row={"game_id":gid,"player_id":pid,"player":p["player"],"team":t,"opponent":o,"home":h,"away":a,
             "stat_key":mk,"projection":proj,"projection_unit":"probability" if mk=="anytime_td" else "count",
             "kickoff":k.isoformat(),"forecast_at":ftime.isoformat(),"quote_updated_at":updated.isoformat(),
             "quote_observed_at":obs.isoformat(),"saved_at":now.isoformat(),"source":"DraftKings","projection_hash":digest,
             "availability_at_forecast":p.get("availability_status"),**values}
        score_context=p.get("team_scoring_context")
        if (isinstance(score_context,dict) and score_context.get("version")=="team-score-link-v1"
            and score_context.get("adjusted_projection")==p.get("projection")
            and dt(score_context.get("kickoff_utc"))==k
            and dt(score_context.get("source_forecast_at_utc")) and dt(score_context["source_forecast_at_utc"])<=ftime):
            row["team_scoring_context"]=score_context
        if not receipt_valid(row):continue
        ident=identity(row);prev=old.get(ident)
        if prev:
            prior_k=dt(prev.get("kickoff"))
            if not prior_k or prior_k!=k or now>=prior_k:continue
            prior_f,prior_q=dt(prev.get("forecast_at")),dt(prev.get("quote_observed_at"))
            if not prior_f or not prior_q or prior_f>ftime or prior_q>obs:continue
            if all(prev.get(x)==row.get(x) for x in row if x!="saved_at"):continue
        old[ident]=row
    return sorted(old.values(),key=identity)

def complete_scorers(plays,game):
    """Full PBP score progression must agree with independently final schedule.
    Never infer a zero from an incomplete scoring feed or unnamed scorer.
    """
    if not plays:return None
    byid={}
    for p in plays:
        ident=p.get("play_id")
        if ident is None or (ident in byid and byid[ident]!=p):return None
        byid[ident]=p
    h,a=team(game.get("home_team")),team(game.get("away_team"))
    final=(finite(game.get("home_score")),finite(game.get("away_score")))
    previous=(0,0);scorers=Counter()
    for p in sorted(byid.values(),key=lambda x:float(x["play_id"])):
        if team(p.get("home_team"))!=h or team(p.get("away_team"))!=a:return None
        # Nullified/administrative plays can carry a transient scoreboard
        # rollback; they are not scoring events, so ignore their intermediate
        # score while still requiring the final score progression to reconcile.
        if p.get("play_type")=="no_play":continue
        score=finite(p.get("total_home_score")),finite(p.get("total_away_score"))
        if None in score:continue
        delta=tuple(x-y for x,y in zip(score,previous))
        if min(delta)<0 or (delta[0]>0 and delta[1]>0):return None
        previous=score
        td=p.get("touchdown")==1 and p.get("play_type")!="no_play" and p.get("two_point_attempt")!=1
        if td:
            tid=team(p.get("td_team"));pid=str(p.get("td_player_id") or "")
            if not pid or tid not in (h,a) or not 6<=sum(delta)<=8 or delta[0 if tid==h else 1]<6:return None
            scorers[(tid,pid)]+=1
        elif sum(delta)>3:return None
    return scorers if previous==final else None

def grade(receipts,schedules,stats,pbp,previous=()):
    final={str(g.get("game_id")):g for g in schedules if g.get("game_id") and finite(g.get("home_score")) is not None and finite(g.get("away_score")) is not None}
    byplayer={}
    for s in stats:
        key=(str(s.get("game_id") or ""),str(s.get("player_id") or ""),team(s.get("team")))
        if not all(key):continue
        if key in byplayer and byplayer[key]!=s:byplayer[key]=None
        else:byplayer.setdefault(key,s)
    plays=defaultdict(list)
    for p in pbp:plays[str(p.get("game_id"))].append(p)
    scored={}
    prior={identity(r.get("receipt",{})):r for r in previous if r.get("status")=="graded"}
    out=[]
    for r in receipts:
        if not receipt_valid(r):continue
        gid,pid,mk=identity(r);res={"receipt":r,"status":"pending","actual":None,"result":"not_graded"}
        g=final.get(gid)
        if not g:
            old=prior.get(identity(r))
            out.append(old if old and old.get("receipt")==r else res);continue
        from datetime import datetime
        from zoneinfo import ZoneInfo
        kickoff=None
        try:
            kickoff=datetime.fromisoformat(str(g["gameday"])+"T"+str(g["gametime"])).replace(tzinfo=ZoneInfo("America/New_York"))
        except (KeyError,TypeError,ValueError):pass
        if kickoff!=dt(r["kickoff"]) or team(g.get("home_team"))!=r.get("home") or team(g.get("away_team"))!=r.get("away"):
            out.append({**res,"status":"identity_mismatch"});continue
        s=byplayer.get((gid,pid,r["team"]))
        if not s:
            old=prior.get(identity(r))
            if old and old.get("receipt")==r:out.append(old);continue
            # Absent official participant evidence is NOT a zero or automatic
            # inactive. The stats feed may not list inactive players.
            out.append({**res,"status":"participation_unverified"});continue
        if s.get("active") is False or s.get("status")=="inactive":
            out.append({**res,"status":"inactive"});continue
        if mk=="anytime_td":
            if gid not in scored:scored[gid]=complete_scorers(plays[gid],g)
            if scored[gid] is None:
                old=prior.get(identity(r))
                if old and old.get("receipt")==r:out.append(old);continue
                out.append({**res,"status":"scoring_feed_incomplete"});continue
            actual=int(scored[gid][(r["team"],pid)]>0)
            res.update(status="graded",actual=actual,result="scored" if actual else "did_not_score",
                       brier=(r["projection"]-actual)**2)
        else:
            actual=finite(s.get(mk))
            if actual is None or actual<0 or actual%1:
                old=prior.get(identity(r))
                out.append(old if old and old.get("receipt")==r else {**res,"status":"stat_missing"});continue
            pred,line=r["projection"],r["line"]
            result="push" if actual==line else "no_pick" if pred==line else "hit" if (pred>line)==(actual>line) else "miss"
            res.update(status="graded",actual=actual,result=result,absolute_error=abs(pred-actual))
        out.append(res)
    summary={}
    for market in (*COUNT,"anytime_td"):
        rows=[x for x in out if x["receipt"]["stat_key"]==market]
        good=[x for x in rows if x["status"]=="graded"]; counts=Counter(x["status"] for x in rows)
        results=Counter(x["result"] for x in good)
        summary[market]={"receipts":len(rows),"graded":len(good),"statuses":dict(counts),"results":dict(results)}
        if good:
            if market=="anytime_td":
                summary[market].update(brier=sum(x["brier"] for x in good)/len(good),
                  observed_scoring_rate=sum(x["actual"] for x in good)/len(good),
                  mean_probability=sum(x["receipt"]["projection"] for x in good)/len(good))
            else:summary[market]["mae"]=sum(x["absolute_error"] for x in good)/len(good)
    return {"research_only":True,"rows":out,"summary":summary,"note":"No TD calibration applied to live forecasts; anytime scorer probabilities graded as events, not passing-TD scores or recommended wagers."}
