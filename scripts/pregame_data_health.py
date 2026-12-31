"""Read-only pregame feed health, separate from live refresh/locking."""
import json
import math
import os
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from live.parlay_budget import HOLD_UNTIL, hold

DATA = Path(__file__).resolve().parents[1] / "data"
FILES = {
    "nfl": "live-v2.json", "nfl_dk": "dk-game-odds.json",
    "nfl_schedule": "espn-scoreboard-backup.json", "nfl_ml": "ml-card-rotation.json",
    "nfl_players": "player-research.json", "nfl_counts": "count-projections.json",
    "nfl_prop_desk": "research-prop-desk.json", "nfl_prop_dk": "dk-odds.json",
    "fbs": "college-football.json", "ncaam": "college-basketball.json",
}
# Existing NFL published slate abbreviations vs ESPN aliases.
NFL_ALIASES = {"LAR": "LA", "WSH": "WAS", "JAC": "JAX", "OAK": "LV", "SD": "LAC"}
HORIZON = timedelta(days=7)
NEAR = timedelta(hours=6)
QUOTE_AGE = timedelta(hours=2)
FEED_AGE = timedelta(hours=36)


def obj(value):
    return value if isinstance(value, dict) else {}


def ts(value):
    try:
        d = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return d.astimezone(timezone.utc) if d.tzinfo else None
    except (ValueError, AttributeError, TypeError):
        return None


def finite(v):
    return isinstance(v, (float, int)) and not isinstance(v, bool) and math.isfinite(v)


def team(v):
    return NFL_ALIASES.get(str(v or "").upper(), str(v or "").upper())


def same_game(a, b, tolerance=timedelta(0)):
    return a[0:2] == b[0:2] and a[2] is not None and b[2] is not None and abs(a[2]-b[2]) <= tolerance


def issue(report, kind, label, detail):
    report["issues"].append({"kind": kind, "game": label, "detail": detail})


def rows(doc, key, report):
    data = obj(doc).get(key)
    if not isinstance(data, list):
        issue(report, "invalid_feed", key, "missing or invalid data array")
        return []
    if any(not isinstance(g, dict) for g in data):
        issue(report, "invalid_feed", key, "malformed row")
    return [g for g in data if isinstance(g, dict)]


def fresh(report, label, stamp, now, age=FEED_AGE):
    d = ts(stamp)
    if not d or d > now or now-d > age:
        issue(report, "stale_feed", label, "missing, future-dated or too-old generation timestamp")


def planned_odds_pause(report, label):
    issue(report, "odds_budget_hold", label,
          f"ParlayAPI intentionally paused until {HOLD_UNTIL.isoformat()}; "
          "no fresh verified quote is implied")


def stale_paused_snapshot(feed, stamp, now):
    # Only dated, known primary snapshots are excused during the actual pause.
    # Malformed/missing/future-dated feeds, other providers and post-reset
    # staleness retain the normal diagnostics.
    d = ts(stamp)
    return (hold(now) and obj(feed).get("source") == "ParlayAPI"
            and d is not None and now-d > FEED_AGE)


def projection_valid(values, names):
    return all(finite(values.get(k)) for k in names)


def valid_quote(value, observed, quoted, now, kick):
    o, q = ts(observed), ts(quoted)
    return finite(value) and o is not None and q is not None and q <= o <= now < kick and o-q <= QUOTE_AGE


def market_status(report, label, now, kick, checks, observed):
    # A missing quote or a display-only quote is not evidence of a failed match.
    valid = [ts(o or observed) for v,q,o in checks if valid_quote(v, o or observed, q, now, kick)]
    count = len(valid)
    report["counts"]["verified_markets"] += count
    if count:
        report["counts"]["games_with_verified_markets"] += 1
    if count < len(checks):
        report["counts"]["partial_or_unverified"] += 1
    if kick-now <= NEAR:
        if count and any(now-o > QUOTE_AGE for o in valid):
            issue(report, "stale_odds", label, "last verified observation is over 2 hours old")
        if count < len(checks) and any(finite(v) for v, _, _ in checks):
            issue(report, "unverified_market", label, "market absent or timestamp not verified; do not treat as a lock")


def upcoming(doc, key, kick_key, report, now):
    seen = set()
    for g in rows(doc, key, report):
        kick = ts(g.get(kick_key))
        if not kick:
            issue(report, "invalid_identity", str(g.get("game_id", g.get("id"))), "invalid kickoff")
            continue
        if not now < kick <= now + HORIZON:
            continue
        label = str(g.get("game_id") or g.get("id") or "")
        if not label or not g.get("home") or not g.get("away") or g["home"] == g["away"] or label in seen:
            issue(report, "invalid_identity", label or "unknown", "missing or duplicate game identity")
            continue
        seen.add(label)
        report["counts"]["upcoming"] += 1
        yield g, kick, label


def inspect_nfl(slate, dk, schedule, ml, now, report):
    live = list(upcoming(slate, "games", "kickoff_utc", report, now))
    quotes = rows(dk, "games", report)
    events = rows(schedule, "events", report)
    rotation = obj(ml).get("candidates", [])
    if not isinstance(rotation,list) or not all(isinstance(r,dict) for r in rotation):
        rotation=[]
        issue(report,"rotation_unavailable","NFL ML","comparison feed malformed; checking published fallback")
    sf = ts(obj(slate).get("generated_at_utc"))
    # Scoreboard is an independent published schedule, not a live API request.
    expected = []
    for event in events:
        k = ts(event.get("date"))
        if not k or not now < k <= now+HORIZON or obj(obj(event.get("status")).get("type")).get("state") not in (None, "pre"):
            continue
        comps = event.get("competitions") or []
        competitors = obj(comps[0]).get("competitors", []) if comps else []
        teams = {c.get("homeAway"): team(obj(c.get("team")).get("abbreviation")) for c in competitors if isinstance(c, dict)}
        if not teams.get("home") or not teams.get("away"):
            issue(report, "invalid_identity", str(event.get("id")), "schedule teams not identifiable")
            continue
        expected.append((teams["home"], teams["away"], k))
    if live or expected:
        fresh(report, "NFL projections", obj(slate).get("generated_at_utc"), now)
        if stale_paused_snapshot(dk, obj(dk).get("snapshot_date_utc"), now):
            planned_odds_pause(report, "NFL odds")
        else:
            fresh(report, "NFL odds", obj(dk).get("snapshot_date_utc"), now)
        fresh(report, "NFL scoreboard", obj(schedule).get("updated_at_utc"), now)
    if live and not expected:
        issue(report, "schedule_unavailable", "NFL scoreboard", "no independent upcoming games; cannot verify slate completeness")
    for h,a,k in expected:
        matches = [g for g,k2,_ in live if same_game((h,a,k),(team(g["home"]),team(g["away"]),k2),timedelta(minutes=15))]
        if len(matches) != 1:
            issue(report, "missing_projection", a+" @ "+h, "schedule game has no unique forecast")
    eligible_quotes = []
    for q in quotes:
        k = ts(q.get("commence_time"))
        if k and now < k <= now+HORIZON and str(q.get("bookmaker","")).lower()=="draftkings":
            eligible_quotes.append((q,(team(q.get("home")),team(q.get("away")),k)))
    for q,identity in eligible_quotes:
        if not any(same_game(identity,(team(g["home"]),team(g["away"]),k)) for g,k,_ in live):
            issue(report, "unmatched_odds", str(q.get("game_id")), "DraftKings event has no matching future projection")
    for g,k,label in live:
        ident = team(g["home"]),team(g["away"]),k
        if not sf or not sf <= now < k or not projection_valid(g, ("projected_home_score","projected_away_score","projected_total","projected_margin_home")):
            issue(report,"missing_projection",label,"incomplete or invalid regular pregame projection")
        for market in ("game_margin_home","game_total"):
            matched = [r for r in rotation if str(r.get("game_id"))==label and r.get("market")==market and r.get("player_id")=="GAME"
                       and ts(r.get("kickoff_utc"))==k and ts(r.get("source_forecast_at_utc"))==sf and sf is not None
                       and ts(r.get("generated_at_utc")) is not None and sf <= ts(r.get("generated_at_utc")) <= now < k
                       and finite(obj(r.get("predictions")).get(obj(r.get("selected")).get("model")))]
            if len(matched)!=1:
                fallback=obj(obj(obj(g.get("game_ml_shadow")).get("markets")).get(market))
                season,week=obj(slate).get("season"),obj(slate).get("week")
                trained_season,trained_week=fallback.get("trained_season"),fallback.get("trained_week")
                current=all(type(v) is int for v in (season,week,trained_season,trained_week)) and (
                    (trained_season==season and trained_week<week<=trained_week+2) or
                    (trained_season==season-1 and trained_week>=17 and week<=2))
                if len(matched)==0 and current and finite(fallback.get("candidate")):
                    report["counts"]["ml_fallback_markets"] = report["counts"].get("ml_fallback_markets",0)+1
                else:
                    issue(report,"missing_ml",label,market+": no unique current selected or valid fallback ML estimate")
        matched = [q for q,i in eligible_quotes if same_game(ident,i)]
        if not matched:
            report["counts"]["no_quote"]+=1
            if k-now<=NEAR: issue(report,"no_quote",label,"no matched DraftKings quote available; not a verified line")
            continue
        if len(matched)!=1:
            issue(report,"ambiguous_odds",label,"multiple DraftKings events match same forecast")
            continue
        q=matched[0]
        if q.get("provider_timestamp_status") != "valid":
            report["counts"]["partial_or_unverified"]+=1
            if k-now<=NEAR: issue(report,"unverified_market",label,"provider timestamp not valid")
            continue
        def stamp(field): return q.get(field+"_last_verified_at_utc")
        def seen(field): return q.get(field+"_observed_at_utc")
        # Require both moneyline sides to be verified individually; do not infer a timestamp.
        ml_ok=all(valid_quote(q.get(f),seen(f),stamp(f),now,k) for f in ("home_moneyline_price","away_moneyline_price"))
        checks=[(q.get("home_spread"),stamp("home_spread"),seen("home_spread") or ""),
                (q.get("total"),stamp("total"),seen("total") or ""),
                (q.get("home_moneyline_price") if ml_ok else None,stamp("home_moneyline_price"),seen("home_moneyline_price") or "")]
        market_status(report,label,now,k,checks,None)
    report["counts"]["independent_schedule_games"]=len(expected)


def inspect_college(doc, now, report):
    live=list(upcoming(doc,"upcoming","kickoff",report,now))
    generated=ts(obj(doc).get("generated_at"))
    coverage=obj(obj(doc).get("odds_coverage"))
    if live:
        fresh(report,"college projections",obj(doc).get("generated_at"),now)
        odds_state = obj(doc).get("odds_state") or coverage.get("status")
        if odds_state == "budget_skipped" and hold(now):
            planned_odds_pause(report, "college odds")
        elif odds_state != "checked":
            issue(report,"unchecked_odds","college odds","last forecast generation did not check odds; inspect actual saved quote ages")
    if finite(coverage.get("unmatched_events")) and coverage["unmatched_events"]>0:
        issue(report,"unmatched_odds","provider coverage",f'{coverage["unmatched_events"]} provider events unmatched across published source; individual identities not available')
    used=Counter(str(obj(g.get("lines")).get("event_id")) for g,_,_ in live if obj(g.get("lines")).get("event_id"))
    for g,k,label in live:
        for kind in ("regular","ml"):
            if not generated or not generated<=now<k or not projection_valid(obj(g.get(kind)),("home_margin","total","home_points","away_points")):
                issue(report,"missing_ml" if kind=="ml" else "missing_projection",label,kind+": invalid or absent pregame forecast")
        line=obj(g.get("lines"))
        if not line:
            if obj(g.get("display_lines")).get("display_only") is True:
                report["counts"]["display_only"]+=1
            else:
                report["counts"]["no_quote"]+=1
            continue
        if line.get("display_only") is True or "ESPN" in str(line.get("source")):
            report["counts"]["display_only"]+=1
            continue
        if line.get("source")!="DraftKings via ParlayAPI" or not line.get("event_id"):
            report["counts"]["partial_or_unverified"]+=1
            if k-now<=NEAR: issue(report,"unverified_market",label,"line not verified DraftKings provider evidence")
            continue
        if used[str(line["event_id"])]>1:
            issue(report,"ambiguous_odds",label,"provider event ID reused by another scheduled game")
            continue
        checks=[(line.get("home_spread"),line.get("home_spread_updated_at"),None),(line.get("total"),line.get("total_updated_at"),None),
                (line.get("home_moneyline") if finite(line.get("away_moneyline")) else None,line.get("moneyline_updated_at"),None)]
        market_status(report,label,now,k,checks,line.get("observed_at"))
    report["coverage_limit"]="College schedule is the embedded upcoming list; report cannot identify a game absent from both source and feed."


def inspect_nfl_props(data, now, report):
    slate=obj(data.get("nfl"))
    valid_ids={g.get("game_id") for g in obj(slate).get("games",[]) if isinstance(g,dict)
               and ts(g.get("kickoff_utc")) and now<ts(g["kickoff_utc"])<=now+HORIZON}
    if not valid_ids:
        return
    for key, label in (("nfl_players","NFL player projections"),("nfl_counts","NFL count projections"),
                       ("nfl_prop_desk","NFL research prop desk")):
        feed=obj(data.get(key));stamp=ts(feed.get("generated_at_utc"))
        if (feed.get("season"),feed.get("week"))!=(slate.get("season"),slate.get("week")) or not stamp or stamp>now or now-stamp>FEED_AGE:
            issue(report,"stale_player_feed",label,"missing, stale, or mismatched week; do not show as current")
            continue
        if key!="nfl_prop_desk":
            projections=feed.get("players")
            if not isinstance(projections,list):
                issue(report,"missing_player_feed",label,"invalid player array")
                continue
            covered={r.get("game_id") for r in projections if isinstance(r,dict)
                     and finite(r.get("projection"))}
            report["counts"][key+"_games"]=len(valid_ids & covered)
            missing=valid_ids-covered
            if missing:issue(report,"missing_player_projection",label,f"{len(missing)} future games lack a projection row")
    odds=obj(data.get("nfl_prop_dk"))
    stamp=ts(odds.get("generated_at_utc"))
    if odds.get("bookmaker") == "draftkings" and stale_paused_snapshot(odds, odds.get("generated_at_utc"), now):
        planned_odds_pause(report, "NFL prop odds")
    elif not stamp or stamp>now or now-stamp>FEED_AGE or odds.get("bookmaker")!="draftkings":
        issue(report,"stale_player_feed","NFL prop odds","missing or stale verified DraftKings snapshot")


def inspect(data, now):
    report={}
    for sport in ("NFL","NCAAF","NCAAM"):
        r={"counts":dict.fromkeys(("upcoming","games_with_verified_markets","verified_markets","partial_or_unverified","no_quote","display_only"),0),"issues":[]}
        if sport=="NFL":
            inspect_nfl(*(data.get(k) for k in ("nfl","nfl_dk","nfl_schedule","nfl_ml")),now,r)
            inspect_nfl_props(data,now,r)
        else: inspect_college(data.get("fbs" if sport=="NCAAF" else "ncaam"),now,r)
        report[sport]=r
    return report


def blocking_issues(report):
    return any(i["kind"] in ("invalid_feed","invalid_identity","missing_projection","missing_ml","stale_feed")
               for r in report.values() for i in r["issues"])


def main():
    docs={}
    for key,path in FILES.items():
        try:
            docs[key]=json.loads((DATA/path).read_text(encoding="utf-8"))
        except (OSError,ValueError):
            docs[key]=None
    report=inspect(docs,datetime.now(timezone.utc))
    print(json.dumps(report,indent=2))
    summary=os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary,"a",encoding="utf-8") as f:
            f.write("## Pregame data health (next seven days)\n")
            for sport,r in report.items():
                f.write(f'\n### {sport}\n'+", ".join(f"{k}: {v}" for k,v in r["counts"].items())+"\n")
                if r.get("coverage_limit"): f.write(r["coverage_limit"]+"\n")
                for i in r["issues"]:
                    f.write(f'- **{i["kind"]}** {i["game"]}: {i["detail"]}\n')
    for sport,r in report.items():
        for i in r["issues"]:
            level = "notice" if i["kind"] == "odds_budget_hold" else "warning"
            print(f'::{level}::{sport} {i["kind"]} {i["game"]}: {i["detail"]}')
    # Flag genuinely broken forecast/feed/identity checks; market absence is informational.
    return int(blocking_issues(report))


if __name__=="__main__":
    raise SystemExit(main())
