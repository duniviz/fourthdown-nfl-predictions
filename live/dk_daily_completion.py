"""Prove daily refresh completion from actual observed quotes, not process exit.
No network calls. Never edits odds, schedules or official locks. The cache
receipt can be rechecked against later published observations of the same slate.
"""
import argparse
from collections import defaultdict
from datetime import datetime, timezone, timedelta
import hashlib
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

from live.dk_identity import canonical_player, finite, market, player_suffix, team, CONTRACT
from live.game_pregame_observations import dt

CENTRAL=ZoneInfo("America/Chicago")
FIELDS=("home_spread","total","home_moneyline_price","away_moneyline_price")
SUPPORTED=set(CONTRACT["markets"])
BASELINE=Path(".daily-dk-refresh-baseline.json")
RECEIPT=Path(".daily-dk-complete")

def read(path):
    try:
        data= json.loads(path.read_text())
        return data if isinstance(data,dict) else {}
    except (OSError,ValueError):
        return {}

def output(**values):
    path=os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path,"a",encoding="utf-8") as f:
            for k,v in values.items(): f.write(f"{k}={v}\n")

def central_day(now):
    return now.astimezone(CENTRAL).date().isoformat()

def game_key(away,home,kick):
    return (team(away),team(home),kick)

def current_slate(slate, now):
    """Require unambiguous exact schedule identity; never infer missing teams."""
    goods={}
    seen=set()
    season,week=slate.get("season"),slate.get("week")
    generated=dt(slate.get("generated_at_utc"))
    if (type(season) is not int or type(week) is not int or not generated or generated>now or now-generated>timedelta(hours=36)
            or not isinstance(slate.get("games"),list) or not slate["games"]):
        return None
    for r in slate["games"]:
        if not isinstance(r,dict): return None
        kick=dt(r.get("kickoff_utc"))
        gid=r.get("game_id")
        k=game_key(r.get("away"),r.get("home"),kick)
        if not all(k) or k[0]==k[1] or not isinstance(gid,str) or not gid.startswith(f"{season}_{week:02d}_"):
            return None
        if k in goods or gid in seen:return None
        goods[k]=gid
        seen.add(gid)
    upcoming={k:gid for k,gid in goods.items() if k[2]>now}
    # Fingerprint the eligible slate, not the generation timestamp or scores.
    signature=hashlib.sha256(json.dumps(sorted((gid,a,h,k.isoformat()) for (a,h,k),gid in upcoming.items())).encode()).hexdigest()[:20]
    return signature,upcoming

def game_rows(doc, upcoming, now):
    out=defaultdict(list)
    if doc.get("bookmaker")!="draftkings":return {}
    for r in doc.get("games",[]) if isinstance(doc.get("games"),list) else []:
        if not isinstance(r,dict) or r.get("bookmaker") not in (None,"draftkings"):continue
        k=game_key(r.get("away"),r.get("home"),dt(r.get("commence_time")))
        if not all(k) or k not in upcoming:continue
        # When descriptive names exist, they must agree with the exact team codes.
        if r.get("home_team") and team(r["home_team"])!=k[1]:continue
        if r.get("away_team") and team(r["away_team"])!=k[0]:continue
        for field in FIELDS:
            # A primary retrieval timestamp can be used for display, but it
            # cannot prove provider-verified completion. Mixed backup rows
            # need explicit per-market provenance; row-level backup provenance
            # alone is sufficient only on a pure backup row without primary
            # timestamp fields (the backup parser requires valid timestamps).
            backup = (r.get(field+"_source_provider")=="SportsGameOdds" or
                      (r.get("source_provider")=="SportsGameOdds" and
                       "quote_timestamp_source" not in r and "provider_timestamp_status" not in r))
            provider=dt(r.get("provider_updated_at_utc"))
            primary=(r.get("quote_timestamp_source")=="provider" and
                     r.get("provider_timestamp_status")=="valid" and provider and provider<=now<k[2])
            if not (backup or primary):continue
            n=finite(r.get(field))
            observed=dt(r.get(field+"_observed_at_utc"))
            verified=dt(r.get(field+"_last_verified_at_utc"))
            if n is None or not observed or not verified or not verified<=observed<=now<k[2]:continue
            if field=="total" and n<=0:continue
            if field.endswith("moneyline_price") and abs(n)<100:continue
            out[(upcoming[k],field)].append((observed,n))
    return newest(out)

def newest(rows):
    result={}
    for k,values in rows.items():
        latest=max(t for t,_ in values)
        if len({n for t,n in values if t==latest})==1:result[k]=latest
    return result

def prop_rows(doc, upcoming, now):
    out=defaultdict(list)
    suffixes=defaultdict(set)
    if doc.get("bookmaker")!="draftkings":return {}
    for r in doc.get("rows",[]) if isinstance(doc.get("rows"),list) else []:
        if not isinstance(r,dict) or r.get("bookmaker") not in (None,"draftkings"):continue
        k=game_key(r.get("away_team"),r.get("home_team"),dt(r.get("commence_time")))
        mk=market(r.get("market_key"))
        name=canonical_player(r.get("player"))
        n=finite(r.get("line"))
        observed=dt(r.get("observed_at_utc"))
        provider=dt(r.get("last_update"))
        if not all(k) or k not in upcoming or mk not in SUPPORTED or not name or n is None or n<=0:continue
        if not observed or not provider or not provider<=observed<=now<k[2]:continue
        identity=(upcoming[k],mk,name)
        suffix=player_suffix(r.get("player"))
        if suffix:suffixes[identity].add(suffix)
        out[identity].append((observed,n))
    for k,variants in suffixes.items():
        if len(variants)>1:out.pop(k,None)
    return newest(out)

def assess(slate, games, props, since, now):
    expected=current_slate(slate,now)
    if not expected:return {"status":"invalid_slate","complete":False}
    signature,upcoming=expected
    if not upcoming:return {"status":"no_upcoming_games","complete":False,"slate":signature}
    if not since or since>now or central_day(since)!=central_day(now):
        return {"status":"invalid_refresh_window","complete":False,"slate":signature}
    gr=game_rows(games,upcoming,now)
    pr=prop_rows(props,upcoming,now)
    gids=set(upcoming.values())
    fresh_games={k for k,t in gr.items() if t>=since}
    missing_games={gid:[f for f in FIELDS if (gid,f) not in fresh_games] for gid in sorted(gids)}
    missing_games={k:v for k,v in missing_games.items() if v}
    fresh_props={k for k,t in pr.items() if t>=since}
    current_families={k[:2] for k in pr}
    fresh_families={k[:2] for k in fresh_props}
    stale_families=current_families-fresh_families
    # No player-market coverage is assumed to exist in DraftKings. Entirely
    # absent offers are not failures. A market family that survives in the
    # published feed only as stale rows is a partial refresh worth a retry.
    # A mix of fresh and stale rows within a family is reported separately.
    complete=not missing_games and bool(fresh_props) and not stale_families
    return {"status":"complete" if complete else "partial" if fresh_games or fresh_props else "no_verified_refresh",
            "complete":complete,"slate":signature,"scheduled_games":len(gids),
            "fresh_game_markets":len(fresh_games),"required_game_markets":len(gids)*len(FIELDS),
            "missing_game_markets":missing_games,
            "fresh_prop_quotes":len(fresh_props),"retained_stale_prop_quotes":len(set(pr)-fresh_props),
            "fresh_prop_families":len(fresh_families),"stale_only_prop_families":sorted([list(k) for k in stale_families]),
            "games_without_any_props":sorted(gids-{k[0] for k in pr})}

def report(message):
    s=json.dumps(message,sort_keys=True)
    print("Daily DraftKings refresh verification: "+s)
    summary=os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary,"a",encoding="utf-8") as out:
            out.write("\n### Daily DraftKings refresh verification\n```json\n"+s+"\n```\n")
    if not message.get("complete"):
        print("::warning::Daily DK completion not recorded: "+message["status"]+
              ". Existing verified quotes remain intact; the next scheduled retry remains eligible.")
    elif message.get("retained_stale_prop_quotes") or message.get("games_without_any_props"):
        print("::warning::Daily DK refresh verified, but prop coverage is partial. No missing or stale quote is treated as fresh.")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("prepare","cached","verify"))
    args=p.parse_args()
    now=datetime.now(timezone.utc)
    slate=read(Path("data/live-v2.json"))
    active=current_slate(slate,now)
    if args.mode=="prepare":
        signature=active[0] if active else "unverified"
        BASELINE.write_text(json.dumps({"since":now.isoformat(),"date":central_day(now),"slate":signature})+"\n")
        output(slate=signature,eligible=str(bool(active and active[1])).lower())
        if not active or not active[1]:
            report({"status":"invalid_slate" if not active else "no_upcoming_games","complete":False})
        return
    baseline=read(BASELINE)
    if args.mode=="cached":
        saved=read(RECEIPT)
        since=dt(saved.get("since"))
        outcome=assess(slate,read(Path("data/dk-game-odds.json")),read(Path("data/dk-odds.json")),since,now)
        complete=(saved.get("version")==2 and saved.get("date")==central_day(now)
                  and saved.get("slate")==baseline.get("slate")==outcome.get("slate") and outcome.get("complete"))
        output(complete=str(bool(complete)).lower())
        if complete:
            print("Verified cached daily DK completion; no new requests required.")
        else:
            print("No verified cached DK completion; the existing refresh cadence may retry.")
        return
    since=dt(baseline.get("since"))
    outcome=assess(slate,read(Path("data/dk-game-odds.json")),read(Path("data/dk-odds.json")),since,now)
    if baseline.get("slate")!=outcome.get("slate") or baseline.get("date")!=central_day(now):
        outcome={**outcome,"complete":False,"status":"slate_changed_during_refresh"}
    report(outcome)
    output(complete=str(bool(outcome.get("complete"))).lower())
    if outcome.get("complete"):
        RECEIPT.write_text(json.dumps({"version":2,"date":central_day(now),"slate":outcome["slate"],
                                       "since":since.isoformat(),"verified_at":now.isoformat()})+"\n")

if __name__=="__main__":
    main()
