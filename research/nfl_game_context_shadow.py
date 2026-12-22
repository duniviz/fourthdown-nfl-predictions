"""Research-only frozen NFL game context and efficiency challengers.

Independent of the public model-selection namespace. Every feature is built from
earlier-numbered completed games, with an eight-hour completion guard. Missing
PBP values have explicit observed coverage, never silently substitute actual zero.
"""
import collections
import datetime as dt
import json
import math
from pathlib import Path
from zoneinfo import ZoneInfo

UTC = dt.timezone.utc
ET = ZoneInfo("America/New_York")
GUARD = dt.timedelta(hours=8)
MIN_TRAIN = 150
PROSPECTIVE_LEAD = dt.timedelta(minutes=30)
FIRST_YEAR = 2022
MARKETS = ("game_margin_home", "game_total")
BASE = "research_score_ridge_v1"
CONTEXT = "research_context_ridge_v1"
EFFICIENCY = "research_efficiency_ridge_v1"
BOOST = "research_efficiency_boost_v1"
METRICS = ("epa", "success", "plays", "pass_share", "pass_epa", "rush_epa",
           "redzone_share", "redzone_epa", "turnover_rate", "sack_rate",
           "explosive_rate", "cpoe", "epa_allowed", "success_allowed",
           "defensive_sack_rate", "pass_epa_allowed", "rush_epa_allowed",
           "redzone_epa_allowed", "opponent_adjusted_epa", "opponent_adjusted_def_epa")
PBP_COLUMNS = ("game_id", "play_id", "posteam", "defteam", "play_type",
               "epa", "success", "yardline_100", "interception", "fumble_lost",
               "sack", "qb_dropback", "yards_gained", "cpoe")

def num(x):
    try:
        z = float(x)
        return z if math.isfinite(z) else None
    except (TypeError, ValueError):
        return None

def stamp(x):
    try:
        v = dt.datetime.fromisoformat(str(x).replace("Z", "+00:00"))
        return v.astimezone(UTC) if v.tzinfo else None
    except (TypeError, ValueError):
        return None

def mean(xs):
    values = [v for v in xs if v is not None]
    return sum(values) / len(values) if values else None

def schedule_rows(schedule):
    out, duplicates = {}, set()
    for r in schedule:
        try:
            if not r.get("game_id") or not r.get("home_team") or not r.get("away_team"):
                continue
            gid, home, away = str(r["game_id"]), str(r["home_team"]), str(r["away_team"])
            key = int(r["season"]), int(r["week"])
            kick = dt.datetime.fromisoformat(str(r["gameday"])+"T"+str(r["gametime"])).replace(tzinfo=ET).astimezone(UTC)
            if not gid or not home or not away or home == away or r.get("game_type") != "REG":
                continue
            if gid in out:
                duplicates.add(gid)
                continue
            hs, aws = num(r.get("home_score")), num(r.get("away_score"))
            final = (hs, aws) if hs is not None and aws is not None and min(hs, aws)>=0 else None
            out[gid] = dict(id=gid, key=key, home=home, away=away, kickoff=kick,
                            final=final, neutral=str(r.get("location", "")).lower()=="neutral",
                            division=num(r.get("div_game")))
        except (KeyError, TypeError, ValueError):
            continue
    return {k:v for k,v in out.items() if k not in duplicates}

def game_metrics(plays, schedule, asof):
    """Strictly match unique play IDs and schedule-side teams. No target outcomes in inputs."""
    sides = collections.defaultdict(list)
    seen, duplicates = set(), set()
    for p in plays:
        gid = str(p.get("game_id", ""))
        g = schedule.get(gid)
        if not g or not g["final"] or g["kickoff"] + GUARD > asof:
            continue
        offense, defense = p.get("posteam"), p.get("defteam")
        if not offense or not defense or offense == defense or {offense, defense}!={g["home"],g["away"]}:
            continue
        if p.get("play_type") not in ("run", "pass"):
            continue
        pid = num(p.get("play_id"))
        if pid is None:
            continue
        key = gid,pid
        if key in seen:
            duplicates.add(gid)
        seen.add(key)
        sides[gid,offense].append(p)
    out = {}
    for gid,g in schedule.items():
        if gid in duplicates:
            continue
        h,a = sides[gid,g["home"]],sides[gid,g["away"]]
        if min(sum(num(p.get("epa")) is not None for p in h),sum(num(p.get("epa")) is not None for p in a))<25:
            continue
        def offense(rows):
            by = lambda subset,col: mean(num(p.get(col)) for p in subset)
            runs=[p for p in rows if p["play_type"]=="run"]
            passes=[p for p in rows if p["play_type"]=="pass"]
            rz=[p for p in rows if num(p.get("yardline_100")) is not None and num(p["yardline_100"])<=20]
            drops=[p for p in rows if num(p.get("qb_dropback"))==1]
            turnover=mean(max(num(p.get("interception")), num(p.get("fumble_lost")))
                          if num(p.get("interception")) is not None and num(p.get("fumble_lost")) is not None else None for p in rows)
            explosive=mean(float(y >= (20 if p["play_type"]=="pass" else 10))
                           if (y:=num(p.get("yards_gained"))) is not None else None for p in rows)
            zones=[p for p in rows if num(p.get("yardline_100")) is not None]
            return dict(epa=by(rows,"epa"),success=by(rows,"success"),plays=float(len(rows)),
                        pass_share=len(passes)/len(rows),pass_epa=by(passes,"epa"),
                        rush_epa=by(runs,"epa"),redzone_share=len(rz)/len(zones) if zones else None,
                        redzone_epa=by(rz,"epa"),turnover_rate=turnover,sack_rate=by(drops,"sack"),
                        explosive_rate=explosive,cpoe=by(passes,"cpoe"))
        for team,rows,opp in ((g["home"],h,a),(g["away"],a,h)):
            v=offense(rows);other=offense(opp)
            v.update(epa_allowed=other["epa"],success_allowed=other["success"],
                     defensive_sack_rate=other["sack_rate"],pass_epa_allowed=other["pass_epa"],
                     rush_epa_allowed=other["rush_epa"],redzone_epa_allowed=other["redzone_epa"])
            out[gid,team]=v
    return out

def eligible(history, key, cutoff):
    return [r for r in history if r["key"] < key and r["kickoff"]+GUARD<=cutoff]

def lagged(rows, field):
    # Average of at most five previous completed NFL games. Fraction
    # observed is an explicit feature, including zero when wholly missing.
    values = [v.get("metrics",{}).get(field) for v in rows[-5:]]
    good = [x for x in values if x is not None]
    return (mean(good), len(good)/len(values) if values else 0.)

def rating(history, key, cutoff):
    ratings = collections.defaultdict(lambda:1500.)
    year = None
    for r in sorted(eligible(history,key,cutoff),key=lambda r:r["kickoff"]):
        if year is not None and r["key"][0]!=year:
            for t in list(ratings):
                ratings[t]=1500+2/3*(ratings[t]-1500)
        year=r["key"][0]
        h,a=r["home"],r["away"]
        margin=r["final"][0]-r["final"][1]
        expected=1/(1+10**(-(ratings[h]-ratings[a]+(0 if r["neutral"] else 65))/400))
        update=20*((1 if margin>0 else 0 if margin<0 else .5)-expected)
        ratings[h]+=update;ratings[a]-=update
    if year is not None and year<key[0]:
        for t in list(ratings):
            ratings[t]=1500+2/3*(ratings[t]-1500)
    return ratings

def build(schedule, metrics, asof, target):
    games=sorted(schedule.values(),key=lambda g:(g["key"],g["kickoff"],g["id"]))
    groups=collections.defaultdict(list)
    scheduled_by_team=collections.defaultdict(list)
    for g in games:
        if g["key"]<=target:
            groups[g["key"]].append(g)
            for team in (g["home"],g["away"]):scheduled_by_team[team].append(g)
    all_prior=[]; team_prior=collections.defaultdict(list); samples=[]; upcoming={}
    for key,slate in sorted(groups.items()):
        cutoff=min(asof,min(g["kickoff"] for g in slate))
        ratings=rating(all_prior,key,cutoff)
        snapshots={};latest_pbp={}
        for team in {g[t] for g in slate for t in ("home","away")}:
            past=eligible(team_prior[team],key,cutoff)
            season=[r for r in past if r["key"][0]==key[0]]
            recent=season[-5:]
            rest=min(21,(cutoff-past[-1]["kickoff"]).total_seconds()/86400) if past else None
            m={metric:lagged(recent,metric) for metric in METRICS}
            snapshots[team]=(recent,rest,m)
            # Prospectively reject stale PBP even when three older games remain.
            # The latest scheduled prior game at least eight hours old must have
            # a verified final AND matching two-sided PBP; a bye has no game.
            expected=[g for g in scheduled_by_team[team] if g["key"][0]==key[0] and g["key"]<key and g["kickoff"]+GUARD<=cutoff]
            last=max(expected,key=lambda g:g["kickoff"],default=None)
            latest_pbp[team]=last["id"] if (last and last["final"] is not None and recent
                and recent[-1]["id"]==last["id"] and (last["id"],team) in metrics
                and metrics[last["id"],team].get("epa") is not None) else None
        # Construct all feature vectors first, then append this week's results.
        for g in slate:
            h,a=g["home"],g["away"]
            hh,hr,hm=snapshots[h];aa,ar,am=snapshots[a]
            if min(len(hh),len(aa))<3:
                continue
            pf=lambda rows,field: mean(r[field] for r in rows)
            base=[pf(hh,"pf"),pf(hh,"pa"),pf(aa,"pf"),pf(aa,"pa"),float(key[1])]
            div=g["division"]
            context=base+[float(len(hh)),float(len(aa)),(hr or 0),(ar or 0),float(hr is not None),float(ar is not None),
                          float(g["neutral"]),div or 0.,float(div is not None),ratings[h]-ratings[a]]
            rich=context+[v for side in (hm,am) for metric in METRICS for v in (side[metric][0] or 0.,side[metric][1])]
            # Exclude rich candidate when either side lacks sufficient EPA history.
            coverage=min(hm["epa"][1],am["epa"][1])
            item=dict(id=g["id"],key=key,base=base,context=context,rich=rich,coverage=coverage,
                      latest_pbp_game_ids=[latest_pbp[h],latest_pbp[a]])
            if key<target and g["final"] and g["kickoff"]+GUARD<=asof:
                hp,ap=g["final"];item["target"]=(hp-ap,hp+ap);samples.append(item)
            elif key==target and g["kickoff"]>asof:
                upcoming[g["id"]]=item
        for g in slate:
            if not g["final"] or g["kickoff"]+GUARD>asof:
                continue
            all_prior.append(g)
            for team,opp,i in ((g["home"],g["away"],0),(g["away"],g["home"],1)):
                raw=dict(metrics.get((g["id"],team),{}))
                if raw:
                    opp_prior=snapshots[opp][2]
                    # Residual relative to opponent's earlier defensive/offensive
                    # efficiency, never opponent's full-season postgame rating.
                    od=opp_prior["epa_allowed"][0];oo=opp_prior["epa"][0]
                    raw["opponent_adjusted_epa"]=raw["epa"]-od if od is not None else None
                    raw["opponent_adjusted_def_epa"]=raw["epa_allowed"]-oo if oo is not None else None
                team_prior[team].append(dict(g,pf=g["final"][i],pa=g["final"][1-i],metrics=raw))
    return samples,upcoming

def predict(samples, upcoming, min_train=MIN_TRAIN, margin_only=False, include_boost=True,
            require_latest_pbp=False):
    if len(samples)<min_train:
        return collections.defaultdict(dict)
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.ensemble import HistGradientBoostingRegressor
    import numpy as np
    out=collections.defaultdict(dict)
    eligible_rich=[r for r in samples if r["coverage"]>=.6]
    specs=[(BASE,"base",samples,False),(CONTEXT,"context",samples,False)]
    if len(eligible_rich)>=min_train:
        specs.append((EFFICIENCY,"rich",eligible_rich,False))
        if include_boost:
            specs.append((BOOST,"rich",eligible_rich,True))
    for model,field,rows,boost in specs:
        valid=[(gid,r) for gid,r in upcoming.items() if field!="rich" or (r["coverage"]>=.6 and
               (not require_latest_pbp or (len(r.get("latest_pbp_game_ids",[]))==2 and all(r["latest_pbp_game_ids"]))))]
        if not valid:continue
        x=np.asarray([r[field] for r in rows]);xt=np.asarray([r[field] for gid,r in valid])
        y=np.asarray([r["target"] for r in rows])
        for i,market in enumerate(MARKETS):
            if margin_only and i!=0:continue
            estimator=HistGradientBoostingRegressor(max_iter=80,max_leaf_nodes=9,min_samples_leaf=20,l2_regularization=20,random_state=42) if boost else make_pipeline(StandardScaler(),Ridge(alpha=100))
            vals=estimator.fit(x,y[:,i]).predict(xt)
            for (gid,r),v in zip(valid,vals,strict=True):
                v=float(v)
                if math.isfinite(v):
                    out[gid][market,model]=(max(0,v) if i else v,len(rows),r["coverage"])
    return out

def prospective_games(schedule, live, now):
    """Exact schedule identity, unplayed, and at least 30 minutes to kickoff."""
    target=int(live["season"]),int(live["week"])
    created=stamp(live.get("generated_at_utc"))
    if not created or created>now:
        return {}
    counts=collections.Counter(str(game.get("game_id")) for game in live.get("games",[]))
    eligible={}
    for game in live.get("games",[]):
        gid=str(game.get("game_id"));g=schedule.get(gid)
        kickoff=stamp(game.get("kickoff_utc"))
        if (counts[gid]!=1 or not g or not kickoff or g["kickoff"]!=kickoff
                or g["key"]!=target or g["final"] is not None
                or (g["home"],g["away"])!=(game.get("home"),game.get("away"))
                or not created<kickoff or kickoff-now<PROSPECTIVE_LEAD):
            continue
        eligible[gid]=g
    return eligible

def latest_required_ids(schedule,g,cutoff):
    """Latest prior-week schedule identities as of actual forecast time (bye-aware)."""
    result=[]
    for team in (g["home"],g["away"]):
        games=[r for r in schedule.values() if r["key"][0]==g["key"][0] and r["key"]<g["key"]
               and team in (r["home"],r["away"]) and r["kickoff"]+GUARD<=cutoff]
        latest=max(games,key=lambda r:r["kickoff"],default=None)
        result.append(latest["id"] if latest and latest["final"] is not None else None)
    return result

def freeze(schedule, metrics, live, archive, now, clock=None, min_train=MIN_TRAIN,
           margin_only=False, freeze_only=False):
    """Append eligible prospective receipts only; no automatic promotion."""
    created=stamp(live.get("generated_at_utc"))
    target=int(live["season"]),int(live["week"])
    out=[r for r in archive if not margin_only or r.get("stat_key")=="game_margin_home"]
    valid=prospective_games(schedule,live,now)
    if not valid:return out,0
    clock=clock or (lambda:dt.datetime.now(UTC))
    rows,upcoming=build(schedule,metrics,created,target)
    lookup={(str(r["game_id"]),str(r["player_id"]),str(r["stat_key"]),str(r["model"])) for r in out}
    model_preds=predict(rows,{gid:r for gid,r in upcoming.items() if gid in valid},
                        min_train,margin_only=margin_only,include_boost=not(freeze_only and margin_only),
                        require_latest_pbp=freeze_only and margin_only)
    added=0
    for gid,g in valid.items():
        kickoff=g["kickoff"]
        for (market,model),(prediction,n,coverage) in model_preds.get(gid,{}).items():
            key=(gid,"GAME",market,model)
            recorded=clock()
            if key in lookup or not created<=recorded<=kickoff-PROSPECTIVE_LEAD:continue
            if freeze_only and margin_only and model==EFFICIENCY:
                required=latest_required_ids(schedule,g,recorded)
                if not all(required) or required!=upcoming[gid]["latest_pbp_game_ids"]:continue
            lookup.add(key);added+=1
            out.append(dict(game_id=gid,player_id="GAME",stat_key=market,model=model,
                        season=target[0],week=target[1],home=g["home"],away=g["away"],
                        projection=round(prediction,4),dk_line=None,kickoff_utc=kickoff.isoformat(),
                        predicted_at_utc=recorded.isoformat(),source_forecast_at_utc=created.isoformat(),
                        source="research-only NFL game context / prior completed efficiency, version 1",
                        training_rows=n,pbp_prior_coverage=round(coverage,3),
                        minimum_lead_minutes=30,latest_pbp_game_ids=upcoming[gid]["latest_pbp_game_ids"],actual=None))
    return out,added

def historical_replay(samples, min_train=MIN_TRAIN):
    """Forward-season holdouts; compare every candidate on the same rows.

    Historical market quotes are not supplied here. No claim about ATS or O/U.
    A context-only comparison includes all score-eligible games; the rich
    comparison excludes games with insufficient verified PBP history from every
    contender, including the baseline.
    """
    result={}
    seasons=sorted({r["key"][0] for r in samples})
    for season in seasons[1:]:
        result[str(season)]={}
        for kind in ("context","rich"):
            eligible_rows=[r for r in samples if kind=="context" or r["coverage"]>=.6]
            train=[r for r in eligible_rows if r["key"][0]<season]
            test=[r for r in eligible_rows if r["key"][0]==season]
            if len(train)<min_train or not test:continue
            if kind=="context":
                # Context-only cohort must not accidentally make PBP comparisons.
                train=[dict(r,coverage=0.) for r in train]
                test=[dict(r,coverage=0.) for r in test]
            preds=predict(train,{r["id"]:r for r in test},min_train)
            report={}
            names=(BASE,CONTEXT) if kind=="context" else (BASE,CONTEXT,EFFICIENCY,BOOST)
            for i,market in enumerate(MARKETS):
                matched=[r for r in test if all((market,m) in preds[r["id"]] for m in names)]
                for model in names:
                    pairs=[(preds[r["id"]][market,model][0],r["target"][i]) for r in matched]
                    if not pairs:continue
                    errors=[abs(p-a) for p,a in pairs]
                    item=dict(n=len(pairs),mae=round(mean(errors),4),
                              close=sum(e<=(7 if i==0 else 10) for e in errors))
                    if i==0:
                        common=[r for r in matched if r["target"][i]!=0 and all(preds[r["id"]][market,m][0]!=0 for m in names)]
                        item.update(winner_hits=sum(preds[r["id"]][market,model][0]*r["target"][i]>0 for r in common),
                                    winner_decisions=len(common),
                                    tied_finals=sum(a==0 for p,a in pairs))
                    report.setdefault(market,{})[model]=item
            result[str(season)][kind]=report
    return result

def run(schedule, live, archived, asof, source_loader, min_train=MIN_TRAIN, clock=None,
        freeze_only=False, margin_only=False, expected_week=None):
    """Independent CLI; only artifact output. No shared pregame writer."""
    if margin_only and not freeze_only:
        raise ValueError("margin-only requires freeze-only")
    created=stamp(live.get("generated_at_utc"))
    if not created or created>asof:
        raise ValueError("Missing or future slate generation time")
    target=int(live["season"]),int(live["week"])
    parsed=schedule_rows(schedule)
    start=max(FIRST_YEAR,target[0]-4)
    parsed={gid:g for gid,g in parsed.items() if g["key"][0]>=start}
    coverage={};metric={}
    metadata={"research_only":True,"production_changed":False,"automatic_promotion":False,
              "feature_cutoff":created.isoformat(),"target_season":target[0],"target_week":target[1],
              "metric_fields":list(METRICS),"source_coverage":coverage,
              "freeze_only":freeze_only,"margin_only":margin_only,"minimum_lead_minutes":30,
              "report_schema":"nfl-game-context-shadow-v2","report_started_at_utc":asof.isoformat()}
    prior=[r for r in archived if not margin_only or r.get("stat_key")=="game_margin_home"]
    if freeze_only:
        # Do not train an old slate merely because its file still exists.
        future=[g for g in parsed.values() if g["final"] is None and g["kickoff"]>=asof+PROSPECTIVE_LEAD]
        closest=min(future,key=lambda g:g["kickoff"],default=None)
        reason=None
        if expected_week is not None and target[1]!=expected_week:reason="expected_week_mismatch"
        elif closest is None:reason="no_future_regular_game"
        elif closest["key"]!=target:reason="stale_live_slate"
        elif not prospective_games(parsed,live,asof):reason="no_eligible_matched_live_game"
        if reason:
            return dict(metadata,status=reason,historical_replay={},new_frozen_rows=0,rows=prior,
                        limitations=["Skipped optional data downloads: no verified upcoming slate."])
    for season in range(start,target[0]+1):
        subset={gid:g for gid,g in parsed.items() if g["key"][0]==season and g["key"]<target}
        if not subset:continue
        try:
            plays=source_loader(season,subset)
            metric.update(game_metrics(plays,subset,created))
            coverage[str(season)]={"matched_game_sides":sum(k[0] in subset for k in metric),"eligible_finals":sum(g["final"] is not None and g["kickoff"]+GUARD<=created for g in subset.values())}
        except Exception as exc:
            coverage[str(season)]={"source":"unavailable","error":type(exc).__name__}
    # Freeze-only avoids repeated historical season fits; record time is
    # still tested after data downloads and model fitting.
    report={} if freeze_only else historical_replay(build(parsed,metric,created,target)[0],min_train)
    rows,added=freeze(parsed,metric,live,prior,asof,clock,min_train,margin_only,freeze_only)
    return dict(metadata,status="frozen" if added else "no_new_eligible_receipts",
            historical_replay=report,new_frozen_rows=added,rows=rows,
            limitations=["Historical replay is not the live model and has no verified historical DraftKings lines.",
                           "No timestamp-verified historical QB availability, injury, weather, market or special-teams inputs.",
                           "Missing PBP source does not create a rich candidate; zero placeholders have explicit coverage."])

def preview_payload(report, now):
    """Only real, current rich-Ridge margin receipts become the live preview."""
    import re
    if not (report.get("freeze_only") and report.get("margin_only")
            and report.get("status")=="frozen" and report.get("new_frozen_rows",0)>0):
        return None
    created=stamp(report.get("feature_cutoff"));started=stamp(report.get("report_started_at_utc"))
    commit=report.get("source_commit")
    if not created or not started or not created<=started<=now or not re.fullmatch(r"[0-9a-f]{40}",str(commit)):
        return None
    coverage=report.get("source_coverage",{}).get(str(report["target_season"]),{})
    finals=num(coverage.get("eligible_finals"));sides=num(coverage.get("matched_game_sides"))
    if not finals or sides is None or sides/(2*finals)<.8:
        return None
    games=[]
    for row in report.get("rows",[]):
        if not (row.get("model")==EFFICIENCY and row.get("stat_key")==MARKETS[0]
                and row.get("season")==report["target_season"] and row.get("week")==report["target_week"]
                and row.get("source_forecast_at_utc")==report["feature_cutoff"]
                and (num(row.get("pbp_prior_coverage")) or 0)>=.6
                and (num(row.get("training_rows")) or 0)>=MIN_TRAIN
                and len(row.get("latest_pbp_game_ids",[]))==2 and all(row["latest_pbp_game_ids"])):
            continue
        recorded=stamp(row.get("predicted_at_utc"));kick=stamp(row.get("kickoff_utc"));margin=num(row.get("projection"))
        if not kick or not recorded or not started<=recorded<=now<=kick-PROSPECTIVE_LEAD or margin is None:
            continue
        if not all(row.get(k) for k in ("game_id","home","away")):continue
        games.append(dict(game_id=row["game_id"],home=row["home"],away=row["away"],kickoff_utc=row["kickoff_utc"],
                          projected_margin_home=round(margin,4),forecast_at_utc=row["predicted_at_utc"],
                          pbp_prior_coverage=row["pbp_prior_coverage"],training_rows=row["training_rows"],
                          latest_pbp_game_ids=row["latest_pbp_game_ids"]))
    if not games or len({g["game_id"] for g in games})!=len(games):return None
    return {"schema_version":1,"status":"verified_future_slate","target_season":report["target_season"],
            "target_week":report["target_week"],"generated_at_utc":now.isoformat(),
            "source_forecast_at_utc":report["feature_cutoff"],"source_commit":commit,
            "model":EFFICIENCY,"minimum_lead_minutes":30,"games":sorted(games,key=lambda x:x["kickoff_utc"])}

def main():
    import argparse
    import csv
    import os
    import nflreadpy as nfl
    import polars as pl
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schedule-csv",type=Path)
    parser.add_argument("--live",type=Path,default=Path("data/live-v2.json"))
    parser.add_argument("--prior-shadow",type=Path)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--freeze-only",action="store_true")
    parser.add_argument("--margin-only",action="store_true")
    parser.add_argument("--expected-week",type=int)
    parser.add_argument("--preview-output",type=Path)
    args=parser.parse_args()
    # Refuse to write any production or existing shared archive path; the
    # research workflow writes only its independently published artifact.
    path=args.output.resolve()
    if path.name in {"live-v2.json","weekly-shadow-forecasts.json","game-official-pregame-locks.json","game-official-results.json"} or "data" in path.parts:
        raise SystemExit("Research artifact output must be outside the data directory")
    if args.preview_output:
        preview_path=args.preview_output.resolve()
        if preview_path==path or preview_path.name in {"live-v2.json","weekly-shadow-forecasts.json","game-official-pregame-locks.json","game-official-results.json"} or "data" in preview_path.parts:
            raise SystemExit("Research preview artifact must be separate and outside data")
    live=json.loads(args.live.read_text())
    target=int(live["season"])
    if args.schedule_csv:
        with args.schedule_csv.open(newline="",encoding="utf-8-sig") as f:schedule=list(csv.DictReader(f))
    else:schedule=nfl.load_schedules(list(range(max(FIRST_YEAR,target-4),target+1))).to_dicts()
    archived=json.loads(args.prior_shadow.read_text()).get("rows",[]) if args.prior_shadow else []
    def source(season,subset):
        frame=nfl.load_pbp([season])
        cols=[c for c in PBP_COLUMNS if c in frame.columns]
        if not {"game_id","play_id","posteam","defteam","play_type","epa","success"}.issubset(cols):
            raise ValueError("PBP required schema missing")
        return frame.filter(pl.col("game_id").is_in(list(subset))).select(cols).to_dicts()
    result=run(schedule,live,archived,dt.datetime.now(UTC),source,
               freeze_only=args.freeze_only,margin_only=args.margin_only,expected_week=args.expected_week)
    result.update(source_commit=os.environ.get("GITHUB_SHA"),run_id=os.environ.get("GITHUB_RUN_ID"),
                  run_attempt=os.environ.get("GITHUB_RUN_ATTEMPT"),report_generated_at_utc=dt.datetime.now(UTC).isoformat())
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2)+"\n")
    if args.preview_output:
        preview=preview_payload(result,dt.datetime.now(UTC))
        if preview:
            args.preview_output.parent.mkdir(parents=True,exist_ok=True)
            args.preview_output.write_text(json.dumps(preview,separators=(",",":"))+"\n")
        else:
            print("Expanded ML preview withheld: insufficient verified rich forecast evidence")
    print("Research NFL game context:",result["target_week"],"frozen rows",result["new_frozen_rows"],"coverage",result["source_coverage"])

if __name__=="__main__":
    main()
