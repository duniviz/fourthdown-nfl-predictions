"""Publish transparent, pregame player yardage baselines (not betting picks).
Only completed prior weeks are used. No sportsbook odds or injury adjustments.
"""
import json
import math
import statistics
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from live.player_ml_runtime import load_runtime, use_projection
from live.advanced_player_ml import load_pair as load_advanced_ml_pair, candidate as advanced_ml_candidate
from live.qb_starter_eligibility import verified_qb_starter, unique_starter, same_player
try:
    import nflreadpy as nfl
except ModuleNotFoundError:  # lets pure projection helpers be unit tested locally
    nfl = None

METRICS = (
    ("passing_yards", "Passing yards", "attempts"),
    ("attempts", "Pass attempts", "attempts"),
    ("completions", "Pass completions", "attempts"),
    ("passing_tds", "Pass TDs", "attempts"),
    ("interceptions", "Interceptions", "attempts"),
    ("rushing_yards", "Rushing yards", "carries"),
    ("carries", "Rush attempts", "carries"),
    ("rushing_tds", "Rushing TDs", "carries"),
    ("receiving_yards", "Receiving yards", "targets"),
    ("receptions", "Receptions", "targets"),
    ("receiving_tds", "Receiving TDs", "targets"),
)

# Forecasting a stat and publishing a recommendation are deliberately separate.
# Count/TD forecasts remain research-only until their own archived calibration
# becomes available to the recommendation gate.
PRIOR_RATE = {
    "passing_yards": 6.6, "attempts": 1.0, "completions": .63,
    "passing_tds": .043, "interceptions": .022, "rushing_yards": 4.1,
    "carries": 1.0, "rushing_tds": .030, "receiving_yards": 7.0,
    "receptions": .64, "receiving_tds": .045,
}
PRIOR_OPPORTUNITIES = {
    "passing_yards": 70, "attempts": 70, "completions": 70,
    "passing_tds": 100, "interceptions": 100, "rushing_yards": 35,
    "carries": 35, "rushing_tds": 80, "receiving_yards": 25,
    "receptions": 25, "receiving_tds": 60,
}
MARKET_KEYS = {
    "passing_yards": "player_pass_yds", "attempts": "player_pass_attempts",
    "completions": "player_pass_completions", "passing_tds": "player_pass_tds",
    "interceptions": "player_pass_interceptions", "rushing_yards": "player_rush_yds",
    "carries": "player_rush_attempts", "rushing_tds": "player_rush_tds",
    "receiving_yards": "player_rec_yds", "receptions": "player_receptions",
    "receiving_tds": "player_rec_tds", "anytime_td": "player_anytime_td",
}
def load_verified_starters(season, week):
    """Load game-specific starter confirmations from sourced, pregame records."""
    try:
        payload=json.loads(Path("data/verified-starters.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    rows=payload.get("starters",[]) if isinstance(payload,dict) else []
    result={}
    allowed_positions={"QB","RB","WR","TE"}
    for row in rows:
        if not isinstance(row,dict) or str(row.get("status","")).lower() not in {"confirmed","projected"}:
            continue
        try:
            if int(row.get("season",-1))!=season or int(row.get("week",-1))!=week:
                continue
        except (TypeError,ValueError):
            continue
        team=str(row.get("team") or "").upper()
        game_id=str(row.get("game_id") or "")
        player=str(row.get("player") or "").strip()
        position=str(row.get("position") or "").upper()
        source_url=str(row.get("source_url") or "")
        if (not game_id or not team or not player or position not in allowed_positions or
                not source_url.startswith("https://")):
            continue
        result.setdefault((game_id,team,position),[]).append({**row,"team":team,"player":player,"position":position})
    return result


def current_roster_team(starters, player_name):
    """Return a unique current team from this slate's sourced depth chart."""
    name=str(player_name or "").strip().casefold()
    if not name:
        return None
    teams={team for (_,team,_), rows in starters.items()
           if any(same_player(row.get("player"),player_name) for row in rows)}
    return next(iter(teams)) if len(teams)==1 else None


def aggregate_player_history(history):
    """Merge each player's historical rows across former teams exactly once."""
    grouped=defaultdict(list)
    for (_,player_id),records in history.items():
        grouped[player_id].extend(records)
    for records in grouped.values():
        records.sort(key=lambda row:(int(row.get("week",0)),str(row.get("team") or "")))
    return grouped


def verified_game_starter(starters, game_id, team, position, player_name):
    key=(str(game_id),str(team).upper(),str(position or "").upper())
    return unique_starter(starters.get(key,[]),player_name)


def num(x):
    try: return float(x or 0)
    except (TypeError, ValueError): return 0.0


def clamp(value, low, high):
    return max(low, min(high, value))

def load_game_context():
    """Read this run's published team forecast without requiring it."""
    try:
        payload=json.loads(Path("data/live-v2.json").read_text(encoding="utf-8"))
        return {(str(g.get("home")),str(g.get("away"))):g for g in payload.get("games",[])}
    except (OSError, ValueError, TypeError):
        return {}

def load_calibration():
    """Use only a sufficiently large, archived forecast sample."""
    try:
        rows=json.loads(Path("data/player-calibration.json").read_text(encoding="utf-8")).get("markets",[])
        return {str(row.get("stat_key")):row for row in rows}
    except (OSError, ValueError, TypeError):
        return {}

def load_learned_weights():
    try:
        rows=json.loads(Path("data/player-weight-learning.json").read_text(encoding="utf-8")).get("weights",{})
        return {k:clamp(float(v.get("weight",0)),0,1) for k,v in rows.items()}
    except (OSError,ValueError,TypeError,AttributeError):
        return {}

def game_script_multiplier(metric, team_margin):
    """Small, capped volume adjustment from the team's published score forecast."""
    if not math.isfinite(team_margin):
        return 1.0
    if metric=="rushing_yards":
        return round(1+clamp(team_margin*0.008,-0.06,0.06),4)
    # Passing and receiving volume get a modest boost for projected trailing teams.
    return round(1-clamp(team_margin*0.005,-0.04,0.04),4)

def project_yards(stats, metric, volume):
    """Volume x efficiency with regression and an uncertainty estimate.

    Avoid chasing short-term yardage spikes. This is a research forecast,
    not a calibrated sportsbook edge or a probability of covering a line.
    """
    recent=stats[-8:]
    opportunities=[max(0.0,num(r.get(volume))) for r in recent]
    yards=[max(0.0,num(r.get(metric))) for r in recent]
    weights=[0.88**(len(recent)-1-i) for i in range(len(recent))]
    wsum=sum(weights)
    weighted_volume=sum(w*v for w,v in zip(weights,opportunities))/wsum
    total_opp=sum(w*v for w,v in zip(weights,opportunities))
    total_yards=sum(w*y for w,y in zip(weights,yards))
    # Regularization dampens explosive small-sample efficiency outliers.
    prior_rate=PRIOR_RATE[metric]
    prior_opportunities=PRIOR_OPPORTUNITIES[metric]
    rate=(total_yards+prior_rate*prior_opportunities)/(total_opp+prior_opportunities)
    # Player's own season-long workload anchors the more recent workload.
    season_volume=sum(max(0,num(x.get(volume))) for x in stats)/len(stats)
    expected_volume=0.65*weighted_volume+0.35*season_volume
    forecast=max(0,expected_volume*rate)
    # Conservative shrinkage to player's season yards/game mean.
    season_mean=sum(max(0,num(x.get(metric))) for x in stats)/len(stats)
    forecast=0.8*forecast+0.2*season_mean
    deviations=[y-forecast for y in yards]
    spread=math.sqrt(sum(d*d for d in deviations)/max(1,len(deviations)))
    # Descriptive uncertainty only, not a calibrated prediction interval.
    return round(forecast,1),round(spread,1),round(expected_volume,1),round(rate,2)

def replacement_qb_trial(current, prior, starter, enabled):
    """Experimental full-game conditional QB estimate; fail closed."""
    if not enabled or not starter or starter.get("status") not in ("confirmed", "projected") or not 1 <= len(current) <= 2:
        return None
    rows = sorted(prior + current, key=lambda r: (int(r.get("season", 0)), int(r.get("week", 0))))
    meaningful = [r for r in rows if num(r.get("attempts")) >= 20][-5:]
    if len(meaningful) < 3:
        return None
    attempts = sum(num(r.get("attempts")) for r in meaningful)
    yards = sum(max(0, num(r.get("passing_yards"))) for r in meaningful)
    if not math.isfinite(attempts) or not math.isfinite(yards) or attempts <= 0:
        return None
    volume = attempts / len(meaningful)
    rate = (yards + 660) / (attempts + 100)
    return {"projection": round(volume * rate, 1), "attempts": round(volume, 1), "games": len(meaningful)}


def trial_enabled(season, week):
    try:
        config = json.loads(Path("data/qb-replacement-trial.json").read_text())
        return (config.get("enabled") is True and
                (int(season), int(week)) >= (int(config["start_season"]), int(config["start_week"])))
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        return False


def starter_qb_workload(records):
    """Estimate starter-level pass volume from full QB appearances, not relief games.

    This is a workload proxy, NOT independent confirmation of the named starter.
    Do not infer a starter from DraftKings lines.
    """
    ordered=sorted(records,key=lambda r:int(r["week"]))
    full=[max(0.0,num(r.get("attempts"))) for r in ordered if num(r.get("attempts"))>=20]
    if not full:
        return None
    recent=full[-5:]
    # Blend recent and season full-game averages; exclude relief appearances.
    return clamp(0.7*(sum(recent[-3:])/len(recent[-3:]))+0.3*(sum(full)/len(full)),15,55)


def snap_share(record):
    """Return a normalized offensive-snap share when the source provides one."""
    for field in ("offense_pct", "offensive_snap_pct", "snap_pct"):
        value=record.get(field)
        if value not in (None, ""):
            share=num(value)
            return share/100 if share>1 else share
    return None


def established_return_workload(current_records, prior_records, volume, availability="unconfirmed"):
    """Conservative carry estimate for an established player returning to action.

    This is deliberately a workload-only adjustment.  It uses at most five
    completed, meaningful appearances available before the target game, keeps
    the player's efficiency estimate unchanged, and is disabled without both a
    limited current-season sample and established prior-season involvement.
    """
    current=sorted(current_records,key=lambda r:int(r.get("week",0)))
    if volume != "carries" or not current or len(current) >= 3:
        return None
    # A carry threshold avoids treating a one-play appearance as a full game.
    # A material snap share is accepted when a source supplies snap data.
    def meaningful(row):
        share=snap_share(row)
        return max(0.0,num(row.get(volume))) >= 6 or (share is not None and share >= .35)
    established=[r for r in prior_records if meaningful(r)]
    if len(established) < 3:
        return None
    full_games=(established+ [r for r in current if meaningful(r)])[-5:]
    if len(full_games) < 3:
        return None
    full_mean=sum(max(0.0,num(r.get(volume))) for r in full_games)/len(full_games)
    recent_mean=sum(max(0.0,num(r.get(volume))) for r in current)/len(current)
    shares=[snap_share(r) for r in current if snap_share(r) is not None]
    # When snap data are absent, do not manufacture a favorable snap signal.
    # A verified injury designation selects the more conservative role case.
    snap_factor=clamp(sum(shares)/len(shares), .45, 1.0) if shares else .75
    injury_limited=availability in {"questionable", "doubtful"}
    role_factor=min(snap_factor, .70 if injury_limited else .82)
    reduced_role=min(full_mean*role_factor, max(recent_mean*1.20, full_mean*.45))
    blended=.65*reduced_role+.35*full_mean
    return {
        "full_game_carries":round(full_mean,1),
        "recent_carries":round(recent_mean,1),
        "reduced_role_carries":round(reduced_role,1),
        "blended_carries":round(blended,1),
        "full_games_used":len(full_games),
        "snap_share_signal":round(sum(shares)/len(shares),3) if shares else None,
        "injury_limited":injury_limited,
    }

def generate():
    if nfl is None:
        raise RuntimeError("nflreadpy is required to generate player research")
    now=datetime.now(timezone.utc)
    season=now.year if now.month>=3 else now.year-1
    schedule=nfl.load_schedules([season]).to_dicts()
    from zoneinfo import ZoneInfo
    games=[]
    for g in schedule:
        if g.get("game_type")!="REG": continue
        try:
            dt=datetime.fromisoformat(str(g["gameday"])+"T"+str(g["gametime"])).replace(tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)
        except (ValueError, KeyError, TypeError): continue
        if dt>now: games.append((dt,g))
    games.sort(key=lambda x:x[0])
    if not games: raise ValueError("No upcoming games")
    week=int(games[0][1]["week"])
    games=[(dt,g) for dt,g in games if int(g["week"])==week]
    kickoff_by_game={str(g['game_id']):dt for dt,g in games}
    games=[g for dt,g in games]
    rows=nfl.load_player_stats([season],summary_level="week").to_dicts()
    # Prior-season rows are used only for established RB return-workload
    # handling below. They never enter current-season team or defense totals.
    prior_rows=nfl.load_player_stats([season-1],summary_level="week").to_dicts()
    prior_player_history=defaultdict(list)
    for r in prior_rows:
        if str(r.get("season_type","REG")).upper() in ("REG","2") and r.get("player_id"):
            prior_player_history[str(r["player_id"])].append(r)
    history=defaultdict(list)
    opponents=defaultdict(lambda:defaultdict(list))
    for r in rows:
        try: w=int(r["week"])
        except (KeyError,ValueError,TypeError): continue
        if w>=week or str(r.get("season_type","REG")).upper() not in ("REG","2"): continue
        team=str(r.get("team") or "")
        opp=str(r.get("opponent_team") or "")
        player=str(r.get("player_id") or "")
        if not team or not player: continue
        history[(team,player)].append(r)
        for metric,_,_ in METRICS:
            if opp: opponents[opp][metric].append(num(r.get(metric)))
    player_records=defaultdict(list)
    for (historical_team,player_id),records in history.items():
        player_records[player_id].extend(records)
    for records in player_records.values():
        records.sort(key=lambda row:(int(row.get("week",0)),str(row.get("team") or "")))

    # nflverse player registry maps GSIS player IDs in weekly stats to ESPN
    # athlete IDs used by ESPN's public headshot CDN. Fail open to initials.
    espn_ids={}
    try:
        registry=nfl.load_players().to_dicts()
        for athlete in registry:
            gsis=str(athlete.get("gsis_id") or athlete.get("player_id") or "").strip()
            espn=str(athlete.get("espn_id") or "").strip()
            if gsis and espn.isdigit():
                espn_ids[gsis]=espn
        print(f"Mapped {len(espn_ids)} player IDs to ESPN headshots")
    except Exception as exc:
        print(f"Player headshot lookup unavailable: {exc}")
    # Opponent adjustments use completed prior games only. Aggregate TEAM totals
    # rather than player appearances, and shrink small samples toward neutral.
    team_week=defaultdict(lambda:defaultdict(float))
    team_volume_week=defaultdict(lambda:defaultdict(float))
    defense_week=defaultdict(lambda:defaultdict(float))
    for (team,player),records in history.items():
        for record in records:
            key=(team,int(record["week"]))
            opp=str(record.get("opponent_team") or "")
            # Each opportunity column is counted once per player-game.
            # Several markets share attempts/carries/targets; counting each
            # market separately multiplies team workload and every projection.
            for volume in {volume for _,_,volume in METRICS}:
                team_volume_week[key][volume]+=max(0,num(record.get(volume)))
            for metric,_,_ in METRICS:
                team_week[key][metric]+=max(0,num(record.get(metric)))
                if opp:
                    defense_week[(opp,int(record["week"]))][metric]+=max(0,num(record.get(metric)))
    # Position-specific opponent totals, grouped by completed team-week.
    # Only three markets demonstrated lower MAE in both historical seasons.
    position_markets={("QB","passing_yards"),("RB","rushing_yards"),("RB","receiving_yards")}
    position_allowed=defaultdict(lambda:defaultdict(float))
    for (team,player),records in history.items():
        for record in records:
            pos=str(record.get("position") or "").upper()
            opp=str(record.get("opponent_team") or "")
            if not opp: continue
            for eligible_pos,metric in position_markets:
                if pos==eligible_pos:
                    position_allowed[(opp,int(record["week"]),pos)][metric]+=max(0,num(record.get(metric)))
    position_league={}
    position_defense={}
    for pos,metric in position_markets:
        values=[v[metric] for (opp,w,p),v in position_allowed.items() if p==pos]
        neutral=sum(values)/len(values) if values else 0
        position_league[(pos,metric)]=neutral
        for opponent in {k[0] for k in position_allowed}:
            samples=[v[metric] for (opp,w,p),v in sorted(position_allowed.items(),key=lambda item:item[0][1]) if opp==opponent and p==pos]
            position_defense[(opponent,pos,metric)]=samples[-5:] if samples else []

    # Descriptive position-by-market opponent ranks for explanations only.
    # These values never feed projection adjustments or recommendations.
    context_markets={
        ("QB","passing_yards"),("QB","rushing_yards"),
        ("RB","rushing_yards"),("RB","receiving_yards"),
        ("WR","receiving_yards"),("TE","receiving_yards"),
    }
    context_allowed=defaultdict(lambda:defaultdict(float))
    for (team,player),records in history.items():
        for record in records:
            position=str(record.get("position") or "").upper()
            opponent=str(record.get("opponent_team") or "")
            if not opponent: continue
            try: game_week=int(record["week"])
            except (KeyError,TypeError,ValueError): continue
            for pos,metric in context_markets:
                if position==pos:
                    context_allowed[(opponent,game_week,pos)][metric]+=max(0,num(record.get(metric)))
    completed_games=defaultdict(set)
    for scheduled in schedule:
        if str(scheduled.get("game_type") or "REG").upper()!="REG": continue
        try: game_week=int(scheduled.get("week"))
        except (TypeError,ValueError): continue
        if game_week>=week: continue
        home=str(scheduled.get("home_team") or "")
        away=str(scheduled.get("away_team") or "")
        if home and away:
            completed_games[home].add(game_week)
            completed_games[away].add(game_week)
    position_context={}
    for pos,metric in sorted(context_markets):
        by_team={}
        for defense,played_weeks in completed_games.items():
            samples=[(w,context_allowed[(defense,w,pos)][metric]) for w in sorted(played_weeks)]
            if len(samples)>=3:
                by_team[defense]=samples
        averages={team:sum(value for _,value in samples)/len(samples) for team,samples in by_team.items()}
        for defense,samples in by_team.items():
            average=averages[defense]
            rank=1+sum(value<average-1e-9 for value in averages.values())
            tie_count=sum(abs(value-average)<=1e-9 for value in averages.values())
            recent=samples[-5:]
            ranked_teams=len(averages)
            position_context[(defense,pos,metric)]={
                "rank":rank,"ranked_teams":ranked_teams,"tie_count":tie_count,
                "position":pos,"stat_key":metric,
                "season_allowed_per_game":round(average,1),
                "last_5_allowed_per_game":round(sum(v for _,v in recent)/len(recent),1),
                "games":len(samples),"last_5_games":len(recent),
                "basis":"completed regular-season game logs by opponent, position, and market; rank 1 allows fewest"
            }
    league_mean={}
    defense_mean={}
    for metric,_,_ in METRICS:
        league_values=[v[metric] for v in team_week.values() if v[metric]>0]
        league_mean[metric]=sum(league_values)/len(league_values) if league_values else 1
        for team in {key[0] for key in defense_week}:
            vals=[v[metric] for key,v in defense_week.items() if key[0]==team and v[metric]>0]
            defense_mean[(team,metric)]=(sum(vals)/len(vals),len(vals)) if vals else (league_mean[metric],0)
    # Descriptive opponent rankings: rank 1 allows the FEWEST yards.
    # Based solely on completed games preceding the forecast week.
    defense_context={}
    for metric in ("passing_yards","rushing_yards","receiving_yards"):
        by_team={}
        for defense in {k[0] for k in defense_week}:
            games_allowed=sorted(((w,vals[metric]) for (t,w),vals in defense_week.items() if t==defense),key=lambda x:x[0])
            if games_allowed:
                by_team[defense]=games_allowed
        ranking=sorted(by_team,key=lambda t:sum(v for _,v in by_team[t])/len(by_team[t]))
        for rank,defense in enumerate(ranking,1):
            samples=by_team[defense]
            season_avg=sum(v for _,v in samples)/len(samples)
            recent=samples[-3:]
            defense_context[(defense,metric)]={
                "rank":rank,"ranked_teams":len(ranking),
                "season_allowed_per_game":round(season_avg,1),
                "last_3_allowed_per_game":round(sum(v for _,v in recent)/len(recent),1),
                "last_3_games":len(recent),
                "basis":"opponent team total yards allowed, not position-specific"
            }
    learned_weights=load_learned_weights()
    # Current official statuses exclude confirmed absences. Questionable is not treated as out.
    overrides={}
    try:
        current_injuries=json.loads(Path("data/injuries.json").read_text(encoding="utf-8"))
        for injury_team,payload in current_injuries.get("teams",{}).items():
            for item in payload.get("players",[]):
                name=str(item.get("player") or "").casefold()
                status=str(item.get("status") or "").lower()
                if name and status:
                    overrides[(str(injury_team),name)]=status
    except (OSError, ValueError, TypeError):
        pass
    # Availability overrides apply only to the exact verified game/week.
    # Never infer that a player is active from a missing injury report.
    verified=Path("data/verified-week7-injuries.json")
    if verified.exists() and season==2026 and week==7:
        snap=json.loads(verified.read_text(encoding="utf-8"))
        if snap.get("season")==season and snap.get("week")==week:
            for team,rows in snap.get("teams",{}).items():
                for name,position,status in rows:
                    overrides[(team,name.casefold())]=status.lower()
            # Confirmed IR and starting-QB news, scoped to this matchup only.
            overrides[("PHI","jalen hurts")]="out"
            overrides[("PHI","will shipley")]="out"
            overrides[("PHI","carson steele")]="out"
    # These files are generated earlier in the same workflow. Missing files fail open.
    game_context=load_game_context()
    calibration=load_calibration()
    results=[]
    verified_starters=load_verified_starters(season,week)
    qb_trial_enabled=trial_enabled(season, week)
    player_ml_runtime=load_runtime()
    advanced_ml_runtime,advanced_ml_features=load_advanced_ml_pair()
    for game in games:
        context=game_context.get((str(game["home_team"]),str(game["away_team"])),{})
        home_score=num(context.get("projected_home_score"))
        away_score=num(context.get("projected_away_score"))
        for team,opp in ((game["home_team"],game["away_team"]),(game["away_team"],game["home_team"])):
            team_margin=(home_score-away_score) if team==game["home_team"] else (away_score-home_score)
            # Forecast team opportunity totals before allocating player workloads.
            # Blend recent team play volume with season history; no future games.
            team_keys=sorted((k for k in team_volume_week if k[0]==team),key=lambda k:k[1])
            team_targets={}
            for metric,_,volume in METRICS:
                series=[team_volume_week[k][volume] for k in team_keys if team_volume_week[k][volume]>0]
                if series:
                    recent=series[-4:]
                    team_targets[volume]=0.65*sum(recent)/len(recent)+0.35*sum(series)/len(series)
            # Fail closed if input aggregation or source schema creates
            # impossible per-game team workloads. Never publish false edges.
            hard_max={"attempts":80.0,"carries":65.0,"targets":85.0}
            for volume,cap in hard_max.items():
                if team_targets.get(volume,0)>cap:
                    raise ValueError(f"Implausible {team} team {volume}: {team_targets[volume]:.1f} > {cap}; refusing player projections")
            # Each player's raw expected share is reconciled to the team total.
            allocation={}
            for metric,_,volume in METRICS:
                eligible=[]
                for pid,records in player_records.items():
                    if len(records)<1: continue
                    player_name=str(records[-1].get("player_display_name") or records[-1].get("player_name") or "")
                    current_team=current_roster_team(verified_starters,player_name)
                    latest_team=str(records[-1].get("team") or "")
                    effective_team=current_team or latest_team
                    if effective_team!=team: continue
                    if overrides.get((team,player_name.casefold())) in ("out","inactive","ir"): continue
                    recent=sorted(records,key=lambda x:int(x["week"]))[-5:]
                    last_week=int(recent[-1]["week"])
                    player_name=records[-1].get("player_display_name") or records[-1].get("player_name")
                    position=str(records[-1].get("position") or "").upper()
                    if position=="QB":
                        confirmed_starter=verified_qb_starter(
                            verified_starters,game["game_id"],team,player_name)
                        # Do not split QB passing workloads across depth-chart backups.
                        if not confirmed_starter: continue
                    else:
                        confirmed_starter=verified_game_starter(
                            verified_starters,game["game_id"],team,position,player_name)
                    # Do not automatically reallocate to long-inactive players,
                    # except for a skill-position player confirmed for this exact game.
                    if week-last_week>2 and not confirmed_starter: continue
                    vol=[max(0,num(x.get(volume))) for x in recent]
                    raw=0.7*sum(vol[-3:])/len(vol[-3:])+0.3*sum(vol)/len(vol)
                    if raw>0: eligible.append((pid,raw))
                total=sum(v for _,v in eligible)
                target=team_targets.get(volume)
                for pid,raw in eligible:
                    allocation[(pid,metric)]=target*raw/total if total>0 and target is not None else raw
            for player,stats in player_records.items():
                if not stats: continue
                player_name=str(stats[-1].get("player_display_name") or stats[-1].get("player_name") or player)
                current_team=current_roster_team(verified_starters,player_name)
                latest_team=str(stats[-1].get("team") or "")
                effective_team=current_team or latest_team
                if effective_team!=team: continue
                position=str(stats[-1].get("position") or "").upper()
                if position=="QB":
                    confirmed_starter=verified_qb_starter(
                        verified_starters,game["game_id"],team,player_name)
                    if not confirmed_starter: continue
                else:
                    confirmed_starter=verified_game_starter(
                        verified_starters,game["game_id"],team,position,player_name)
                if week-int(stats[-1]["week"])>2 and not confirmed_starter: continue
                availability=overrides.get((team,player_name.casefold()),overrides.get((latest_team,player_name.casefold()),"unconfirmed"))
                if availability in ("out","inactive","ir"): continue
                for metric,label,volume in METRICS:
                    last=stats[-5:]
                    values=[num(x.get(metric)) for x in last]
                    avg=sum(values)/len(values)
                    # Eligibility follows meaningful recent opportunity, not a high yardage cutoff.\n                    # Include backups and secondary receivers while excluding zero-role players.\n                    if max(num(x.get(volume)) for x in last)<(8 if metric=="passing_yards" else 2): continue
                    v=[num(x.get(volume)) for x in last]
                    # Opponent allowed yards per player appearance is descriptive, not
                    # position-adjusted; do not use it as an unvalidated multiplier.
                    opp_values=opponents[opp][metric]
                    baseline,uncertainty,expected_volume,expected_rate=project_yards(stats,metric,volume)
                    # Team-consistent workload allocation; conservative defensive
                    # adjustment (capped ±10%, shrunk by observed games).
                    allocated=allocation.get((player,metric))
                    if allocated is None: continue
                    adjusted=0.75*allocated+0.25*expected_volume
                    # For a QB with established full-game passing volume, avoid
                    # splitting his starter workload with a backup's recent starts.
                    # Preserve every eligible player's record; never drop backups.
                    qb_full_game_volume=starter_qb_workload(stats) if str(stats[-1].get("position") or "").upper()=="QB" and volume=="attempts" else None
                    if qb_full_game_volume is not None:
                        adjusted=0.85*qb_full_game_volume+0.15*expected_volume
                    # A newly elevated player with fewer than three observed
                    # games cannot be assumed to absorb the entire missing
                    # teammate workload without an independently verified role.
                    # Cap extrapolation at 20% above their observed carry/target
                    # workload until at least three games establish the role.
                    limited_sample=len(stats)<3
                    if limited_sample:
                        observed=sum(max(0,num(x.get(volume))) for x in stats)/len(stats)
                        adjusted=min(adjusted,observed*1.20)
                    position=str(stats[-1].get("position") or "").upper()
                    confirmed_position_starters=verified_starters.get((str(game["game_id"]),str(team).upper(),position),[])
                    # An established RB returning with only one or two current
                    # rows is not equivalent to a newly promoted backup. Blend
                    # up to five earlier meaningful games with a reduced-role
                    # scenario; retain the existing efficiency estimate.
                    return_workload=established_return_workload(
                        stats,prior_player_history.get(str(player),[]),volume,availability
                    ) if position=="RB" else None
                    if return_workload is not None:
                        adjusted=return_workload["blended_carries"]
                    defensive_avg,def_games=defense_mean.get((opp,metric),(league_mean[metric],0))
                    ratio=defensive_avg/max(1,league_mean[metric])
                    adjustment=1+min(0.10,max(-0.10,(ratio-1)*0.30*def_games/(def_games+6)))
                    if (position,metric) in position_markets:
                        samples=position_defense.get((opp,position,metric),[])
                        neutral=position_league.get((position,metric),0)
                        if len(samples)>=3 and neutral>0:
                            observed=sum(samples)/len(samples)
                            factor=(observed+5*neutral)/(6*neutral)
                            adjustment=clamp(factor,0.90,1.10)
                        else:
                            adjustment=1.0
                    # Full-game QB workload is an individual conditional starter
                    # forecast, not a simultaneous share of the team's passing.
                    # A value >1 signals competing QB scenarios or mismatched
                    # team baseline, not an impossible QB passing-yard forecast.
                    raw_role_share=adjusted/max(0.1,team_targets.get(volume,adjusted))
                    role_share=clamp(raw_role_share,0.0,1.0) if position=="QB" and volume=="attempts" and qb_full_game_volume is not None else raw_role_share
                    script_multiplier=game_script_multiplier(metric,team_margin)
                    calibrated=calibration.get(metric,{})
                    calibration_n=int(calibrated.get("sample_size",0) or 0)
                    # A bias correction is deliberately dormant until 40 archived forecasts
                    # establish a stable market-level direction.
                    calibration_bias=clamp(num(calibrated.get("mean_error")), -5.0, 5.0)*learned_weights.get(metric,0.0) if calibration_n>=40 else 0.0
                    baseline=round(max(0,baseline*adjusted/max(0.1,expected_volume)*adjustment*script_multiplier+calibration_bias),1)
                    qb_trial = None
                    if position == "QB" and metric == "passing_yards":
                        trial = replacement_qb_trial(stats, prior_player_history.get(str(player), []), confirmed_starter, qb_trial_enabled)
                        if trial is not None:
                            qb_trial = {"version": "qb-replacement-v1", "original_projection": baseline,
                                        "trial_projection": trial["projection"], "history_games": trial["games"]}
                            baseline = trial["projection"]
                            adjusted = trial["attempts"]
                            role_share = clamp(adjusted/max(0.1,team_targets.get(volume,adjusted)), 0.0, 1.0)
                    # V4 research-selected workload/matchup adjustment for yardage only.
                    # Coefficients frozen from 2024 tuning and evaluated on 2025/2026;
                    # other markets and QB passing forecasts remain unchanged.
                    # This operates after production game-script/calibration adjustments,
                    # so research MAE gains are not guaranteed in the live pipeline.
                    if metric in ("rushing_yards", "receiving_yards") and len(stats)>=3:
                        volumes=[max(0.0,num(x.get(volume))) for x in stats[-8:]]
                        recent_volume=sum(volumes[-3:])/len(volumes[-3:])
                        historical_volume=sum(volumes)/len(volumes)
                        usage_signal=clamp(recent_volume/max(1.0,historical_volume)-1.0,-0.35,0.35)
                        defense_signal=clamp(ratio-1.0,-0.35,0.35)*def_games/(def_games+6)
                        if metric=="rushing_yards":
                            factor=1-0.15*usage_signal+0.30*defense_signal+0.80*usage_signal*defense_signal-0.50*usage_signal*abs(usage_signal)
                        else:
                            factor=1-0.50*usage_signal-0.15*defense_signal
                        baseline=round(max(0.0,baseline*clamp(factor,0.70,1.30)),1)
                    # Explicit RB workload scenarios when a listed starting RB
                    # is questionable. Never treat "questionable" as "out".
                    scenario=None
                    if metric=="rushing_yards" and team=="PHI" and player_name.casefold()=="dameon pierce" and overrides.get(("PHI","saquon barkley"))=="questionable":
                        # Barkley fully active: backup gets only a modest
                        # fraction of recent carries. Limited: intermediate.
                        # Out: reallocated carries, but still cap speculative
                        # workload growth for a player with <3 observations.
                        recent_carries=sum(max(0,num(x.get("carries"))) for x in stats[-3:])/min(3,len(stats))
                        full_carries=min(adjusted,recent_carries*0.45)
                        limited_carries=min(adjusted,recent_carries*0.80)
                        out_carries=adjusted
                        yard_per_carry=baseline/max(0.1,adjusted)
                        scenario={
                            "trigger_player":"Saquon Barkley",
                            "trigger_status":"questionable",
                            "note":"Conditional research scenarios, not verified snap-share forecasts. Do not rank as a confirmed betting edge until starter availability and role are verified.",
                            "full_go":{"carries":round(full_carries,1),"projection":round(full_carries*yard_per_carry,1)},
                            "limited":{"carries":round(limited_carries,1),"projection":round(limited_carries*yard_per_carry,1)},
                            "out":{"carries":round(out_carries,1),"projection":round(out_carries*yard_per_carry,1)}
                        }
                        # Default to the conservative active-starter scenario
                        # until a verified inactive designation arrives.
                        adjusted=full_carries
                        baseline=scenario["full_go"]["projection"]
                    ml_shadow=None
                    if metric in ("passing_yards", "rushing_yards", "receiving_yards"):
                        baseline, ml_shadow=use_projection(player_ml_runtime, metric, baseline, season, week)
                        # Display the best historical advanced-data *research* estimate
                        # on the ML card, but never replace production projections.
                        # Exactly the same lagged inputs/feature ordering as training.
                        recent_yards=sum(values)/len(values)
                        old_projection=0.55*sum(values[-3:])/len(values[-3:])+0.45*sum(values)/len(values)
                        advanced_shadow=advanced_ml_candidate(
                            advanced_ml_runtime,advanced_ml_features,metric,player,
                            season,week,baseline,old_projection,len(stats),
                            sum(v)/len(v),recent_yards,team_targets.get(volume,0),ratio,opponent=opp)
                        if advanced_shadow is not None and not (ml_shadow or {}).get("active"):
                            ml_shadow=advanced_shadow
                    results.append({
                        "game_id":str(game["game_id"]),"team":team,"opponent":opp,
                        "player_id":player,
                        "espn_athlete_id":espn_ids.get(player),
                        "player":stats[-1].get("player_display_name") or stats[-1].get("player_name") or player,
                        "position":stats[-1].get("position"),
                        "starter_status":(("confirmed_starter" if confirmed_starter.get("status")=="confirmed" else "projected_starter") if confirmed_starter else ("not_starting" if position=="QB" and confirmed_position_starters else ("unconfirmed" if position in {"QB","RB","WR","TE"} else None))),
                        "starter_source":confirmed_starter.get("source") if confirmed_starter else None,
                        "starter_source_url":confirmed_starter.get("source_url") if confirmed_starter else None,
                        "market":label,"stat_key":metric,"market_key":MARKET_KEYS[metric],"games_used":len(stats),
                        "sample_warning":("Experimental replacement QB estimate; compare with original model" if qb_trial else "Limited current-season games; established return workload blends five prior meaningful games with a reduced-role scenario" if return_workload is not None else ("Limited current-season games; projected workload capped at 120% of observed opportunities" if len(stats)<3 else None)),
                        "bet_recommendation":False,
                        "last_5":[round(x,1) for x in values],
                        "last_5_avg":round(avg,1),
                        "last_3_avg":round(sum(values[-3:])/min(3,len(values)),1),
                        "last_5_opportunities_avg":round(sum(v)/len(v),1),
                        "opportunity_type":volume,
                        "opponent_player_appearance_avg":round(sum(opp_values)/len(opp_values),1) if len(opp_values)>=10 else None,
                        "projection":baseline,
                        "qb_replacement_trial":qb_trial,
                        "player_ml_shadow":ml_shadow,
                        "injury_scenarios":scenario,
                        "uncertainty_yards":uncertainty,
                        "uncertainty":uncertainty,
                        "expected_opportunities":round(adjusted,1),
                        "established_return_workload":return_workload,
                        "qb_full_game_workload":round(qb_full_game_volume,1) if qb_full_game_volume is not None else None,
                        "qb_raw_team_share":round(raw_role_share,3) if qb_full_game_volume is not None else None,
                        "qb_workload_method":"established_full_game_appearances_not_verified_starter" if qb_full_game_volume is not None else None,
                        "opponent_adjustment":round(adjustment,3),
                        "opponent_adjustment_basis":"position_market" if (position,metric) in position_markets else "team_market",
                        "opponent_defense_context":defense_context.get((opp,metric)),
                        "opponent_position_context":position_context.get((opp,position,metric)),
                        "game_script_adjustment":script_multiplier,
                        "calibration_bias_yards":round(calibration_bias,2),
                        "learned_bias_weight":learned_weights.get(metric,0.0),
                        "calibration_sample_size":calibration_n,
                        "role_share":round(role_share,3),
                        "committee_risk":"high" if metric=="rushing_yards" and role_share<0.30 else ("moderate" if metric=="rushing_yards" and role_share<0.48 else "low"),
                        "availability_status":availability,
                        "team_opportunity_allocation":True,
                        "expected_yards_per_opportunity":expected_rate,
                        "method":"Team-volume and teammate-share allocation, recency-weighted player efficiency, season shrinkage, capped opponent and game-script adjustments; calibration bias applies only after 40 archived forecasts",
                        "bet_recommendation":False,
                    })
    # A player's anytime-TD chance is derived only from this model's rushing
    # and receiving TD rate forecasts.  It is a probability research field,
    # not an invented O/U line, and is matched only to a verified DK anytime
    # market by the client.
    touchdown_rates={}
    for row in results:
        if row["stat_key"] in ("rushing_tds", "receiving_tds"):
            key=(row["game_id"],row["player_id"])
            touchdown_rates.setdefault(key, []).append(row)
    for pair, rows_for_player in touchdown_rates.items():
        rate=sum(max(0,float(x["projection"])) for x in rows_for_player)
        probability=1-math.exp(-rate)
        source=rows_for_player[0]
        results.append({
            "game_id":source["game_id"],"team":source["team"],"opponent":source["opponent"],
            "player_id":source["player_id"],"espn_athlete_id":source["espn_athlete_id"],
            "player":source["player"],"position":source["position"],"market":"Anytime TD",
            "stat_key":"anytime_td","market_key":MARKET_KEYS["anytime_td"],"games_used":source["games_used"],
            "projection":round(probability*100,1),"projection_probability":round(probability,4),
            "last_5":None,"last_5_avg":None,"last_3_avg":None,"injury_scenarios":None,
            "availability_status":source["availability_status"],"bet_recommendation":False,
            "method":"Derived from the model's rushing and receiving TD-rate forecasts; independent-event approximation; research only.",
        })
    # Score context is a separately versioned Regular-only player adjustment.
    # Run before rotation and simulation so they see identical point inputs.
    from live.team_score_context import preview_forecast, build_factors, apply_rows
    context_now=datetime.now(timezone.utc)
    try:
        score_forecast,score_locks=preview_forecast(Path("data"),context_now)
        factors=build_factors(schedule,rows,score_forecast,score_locks,season,week,context_now)
    except (OSError,ValueError,TypeError,KeyError,AttributeError) as exc:
        print(f"::warning::Team-score context unavailable ({type(exc).__name__}); retaining baseline")
        factors={}
    print("Team-score context: adjusted",apply_rows(results,factors),"eligible Regular player rows")
    results.sort(key=lambda x:(x["game_id"],x["team"],x["market"],-x["projection"]))
    # Validate before writing either the current feed or the immutable archive.
    from live.validate_props import validate
    validate(results)
    out={"generated_at_utc":now.isoformat(),"season":season,"week":week,"status":"research_only_no_market_odds","players":results}
    p=Path("data/player-research.json");p.parent.mkdir(exist_ok=True)
    # History is locked only after DK odds are matched in lock_pregame_props.
    # Do not overwrite the last published pregame card with a research-only row.
    p.write_text(json.dumps(out,indent=2)+"\n",encoding="utf-8")
    print(f"Published {len(results)} player baselines across {len(games)} games for week {week}")

if __name__=="__main__": generate()
