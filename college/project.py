"""Independent FBS projections. Run: python -m college.project --help."""
import argparse
import csv
import io
import json
import math
import os
import re
import tempfile
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from collections import defaultdict, deque
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from live import parlay_budget as budget
from college import pace as fbs_pace
from college.matchup_context import recent_contexts
from college import market_trial as trial
from college import simulate as sim
from college.simulation_receipts import preserve as save_simulations

SCHEDULE = ("https://raw.githubusercontent.com/sportsdataverse/cfbfastR-data/"
            "main/schedules/csv/cfb_schedules_{season}.csv")
POSTSEASON_SCHEDULE = (
    "https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard"
    "?groups=80&limit=300&dates={season}&seasontype=3"
)
REGULAR_HORIZON = timedelta(days=10)
POSTSEASON_HORIZON = timedelta(days=60)
ODDS = "https://parlay-api.com/v1/sports/americanfootball_ncaaf/odds"
OUT = Path("data/college-football.json")
FIRST_SEASON = 2001
MODEL_VERSION = "fbs-v3-pregame-advanced"
ADVANCED_URL = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/cfb_matchup_features/cfb_matchup_features_{season}.csv"
HISTORY_HALF_LIFE = 7
DEFAULT_POINTS = 27.0
LOCK_START = timedelta(minutes=55)
LOCK_END = timedelta(minutes=10)
MAX_QUOTE_AGE = timedelta(hours=2)
FINAL_GUARD = timedelta(hours=8)
MARKETS = ("winner", "spread", "total")


def stamp(s):
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError):
        return None
    return d.astimezone(timezone.utc) if d.tzinfo else None


def number(s):
    if isinstance(s, bool):
        return None
    try:
        v = float(s)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True)
class Game:
    id: str
    season: int
    week: str
    stage: str
    time: datetime
    home_id: str
    away_id: str
    home: str
    away: str
    neutral: bool
    scores: tuple | None
    home_conference: str = ""
    away_conference: str = ""
    postseason_label: str = ""


def load_games(raw, season):
    games = {}
    for row in csv.DictReader(io.StringIO(raw)):
        if (row.get("home_division", "").lower(), row.get("away_division", "").lower()) != ("fbs", "fbs"):
            continue
        t = stamp(row.get("start_date"))
        if not t or row.get("start_time_tbd", "").lower() == "true":
            continue
        ids = [row[key].strip() for key in ("game_id", "home_id", "away_id")]
        if not all(x.isdecimal() for x in ids) or ids[1] == ids[2]:
            continue
        points = tuple(number(row[x+"_points"]) for x in ("home", "away"))
        scores = points if row["completed"].lower() == "true" and all(
            v is not None and 0 <= v <= 200 and v.is_integer() for v in points) else None
        g = Game(ids[0], season, row["week"], row["season_type"], t, ids[1], ids[2],
                 row["home_team"], row["away_team"], row["neutral_site"].lower() == "true", scores,
                 row.get("home_conference", "") or "", row.get("away_conference", "") or "")
        if g.id in games and games[g.id] != g:
            raise ValueError(f"Conflicting schedule records for {g.id}")
        games[g.id] = g
    return list(games.values())



def postseason(g):
    return g.stage in ("postseason", "post-season")


def on_slate(g, now):
    return g.scores is None and now < g.time <= now + (
        POSTSEASON_HORIZON if postseason(g) else REGULAR_HORIZON)


def espn_draftkings(competition, home, away, observed):
    """Display-only: ESPN exposes current pregame prices but not quote timestamps."""
    odds = [o for o in competition.get("odds", []) if str(o.get("provider", {}).get("id")) == "100"
            and o.get("provider", {}).get("name") == "DraftKings"]
    if len(odds) != 1:
        return {}
    quote = odds[0]
    if [str(quote.get(side+"TeamOdds", {}).get("team", {}).get("id")) for side in ("home", "away")] != [home, away]:
        return {}
    def get_market(market, side, key):
        return quote.get(market, {}).get(side, {}).get("close", {}).get(key)
    def line(value, prefix=""):
        if isinstance(value, str):
            value = value.strip()
            if prefix and value[:1].lower() == prefix:
                value = value[1:]
            if not prefix and value.upper() in ("PK","PICK","EVEN"):
                return 0.0
        return number(value)
    display = {}
    h,a = [line(get_market("pointSpread", side, "line")) for side in ("home","away")]
    if h is not None and a is not None and h == -a and abs(h) <= 100:
        display["home_spread"] = h
    o,u = [line(get_market("total", side, "line"), side[0]) for side in ("over","under")]
    if o is not None and u == o and 0 < o <= 200:
        display["total"] = o
    h,a = [line(get_market("moneyline", side, "odds")) for side in ("home","away")]
    if h is not None and a is not None and min(abs(h),abs(a)) >= 100:
        display.update(home_moneyline=h, away_moneyline=a)
    if display:
        display.update(source="DraftKings via ESPN", observed_at=observed.isoformat(), display_only=True)
    return display


def supplement_postseason(primary, payload, season, now):
    """Add announced, timed FBS postseason games; do not project hypothetical pairings."""
    if not isinstance(payload, dict) or not isinstance(payload.get("events"), list):
        raise ValueError("Unexpected ESPN FBS postseason payload")
    teams = {}
    result = {g.id:g for g in primary}
    for g in primary:
        for tid, team, conf in ((g.home_id,g.home,g.home_conference),(g.away_id,g.away,g.away_conference)):
            if tid not in teams or conf:
                teams[tid] = (team, conf)
    added, display = {}, {}
    conflicting = set()
    for event in payload["events"]:
        meta = event.get("season", {})
        comps = event.get("competitions", [])
        if str(meta.get("year")) != str(season) or str(meta.get("type")) != "3" or len(comps) != 1:
            continue
        c = comps[0]
        ident = str(event.get("id",""))
        at = stamp(c.get("date"))
        if not ident.isdecimal() or str(c.get("id")) != ident or not at or c.get("timeValid") is not True:
            continue
        if not datetime(season,12,1,tzinfo=timezone.utc) <= at < datetime(season+1,3,1,tzinfo=timezone.utc):
            continue
        if stamp(event.get("date")) != at or type(c.get("neutralSite")) is not bool:
            continue
        sides = c.get("competitors", [])
        if len(sides) != 2 or {r.get("homeAway") for r in sides} != {"home","away"}:
            continue
        side = {r["homeAway"]:r for r in sides}
        h,a = (str(side[k].get("team", {}).get("id","")) for k in ("home","away"))
        if h == a or not {h,a} <= teams.keys() or any(
                str(side[k].get("id")) != tid for k,tid in (("home",h),("away",a))):
            continue
        status = c.get("status", {}).get("type", {})
        state = status.get("state")
        scores = None
        if state == "post" and status.get("completed") is True and status.get("name") in ("STATUS_FINAL","STATUS_FINAL_OVERTIME"):
            points = [number(side[k].get("score")) for k in ("home","away")]
            if any(v is None or not v.is_integer() or not 0 <= v <= 200 for v in points) or points[0] == points[1] or not at < now:
                continue
            scores = tuple(points)
        elif state not in ("pre","in") or status.get("name") in ("STATUS_POSTPONED","STATUS_CANCELED","STATUS_CANCELLED","STATUS_TBD"):
            continue
        elif state == "in" and at > now:
            continue
        headline = next((n["headline"].strip()[:120] for n in c.get("notes", [])
                         if isinstance(n.get("headline"),str) and n["headline"].strip()), "Postseason")
        group = Game(ident,season,str(event.get("week",{}).get("number","")), "postseason", at,
                     h,a,teams[h][0],teams[a][0],c["neutralSite"],scores,teams[h][1],teams[a][1],headline)
        before = result.get(ident)
        if before:
            if not postseason(before) or (before.home_id,before.away_id,before.time) != (h,a,at):
                continue
            group = replace(before, scores=before.scores if before.scores is not None else scores,
                            postseason_label=headline)
        elif any({h,a} == {g.home_id,g.away_id} and abs(at-g.time) <= timedelta(hours=3) for g in primary):
            continue
        if ident in added and group != added[ident]:
            conflicting.add(ident)
            continue
        if ident in added and ident in display:
            # Duplicate event objects cannot establish an unambiguous line.
            conflicting.add(ident)
            continue
        added[ident] = group
        if state == "pre" and at > now:
            line = espn_draftkings(c,h,a,now)
            if line:
                display[ident] = line
    result.update({key:g for key,g in added.items() if key not in conflicting})
    return list(result.values()), {k:v for k,v in display.items() if k not in conflicting}

def get(url, headers=None):
    with urlopen(Request(url, headers=headers or {}), timeout=30) as res:
        return res.read().decode("utf-8-sig")


def schedule_text(year):
    """Retry transient errors on the free primary schedule, never use stale data."""
    url = SCHEDULE.format(season=year)
    for attempt in range(3):
        try:
            return get(url)
        except (HTTPError, URLError, TimeoutError) as exc:
            if isinstance(exc, HTTPError) and exc.code not in (500, 502, 503, 504):
                raise
            if attempt == 2:
                raise
            delay = (2, 5)[attempt]
            # Honor a short explicit retry delay. A longer or date-form
            # Retry-After is not safe inside the pregame capture window.
            retry_after = exc.headers.get("Retry-After") if isinstance(exc, HTTPError) and exc.headers else None
            if retry_after:
                try:
                    delay = max(delay, int(retry_after))
                except ValueError:
                    raise exc
                if delay > 15:
                    raise
            print(f"FBS schedule {year}: transient {type(exc).__name__}; retrying in {delay}s")
            time.sleep(delay)


def load_advanced(seasons):
    """Public SportsDataverse as-of team-game EPA and success-rate features (2014+)."""
    rows = {}
    def fetch(year):
        try:
            return year, get(ADVANCED_URL.format(season=year))
        except (OSError, ValueError) as exc:
            print(f"CFB advanced metrics unavailable for {year} ({type(exc).__name__})")
            return year, ""
    with ThreadPoolExecutor(max_workers=4) as pool:
        for year, raw in pool.map(fetch, seasons):
            if not raw:
                continue
            for item in csv.DictReader(io.StringIO(raw)):
                gid, tid = item.get("game_id"), item.get("team_id")
                if not gid or not tid:
                    continue
                rows[(str(gid), str(tid))] = {
                    key: number(item.get(column))
                    for key, column in (("off_epa", "off_epa"), ("def_epa", "def_epa"),
                                       ("off_success", "off_success_rate"),
                                       ("def_success", "def_success_rate"),
                                       ("pass_epa", "off_pass_epa"), ("rush_epa", "off_rush_epa"))
                }
    return rows


def features(games, now, advanced=None):
    """Only train on prior FBS games. Delay score availability conservatively by eight hours."""
    recent = defaultdict(lambda: deque(maxlen=10))
    elo = defaultdict(lambda: 1500.0)
    last = {}
    finished = sorted((g for g in games if g.scores is not None and g.time + FINAL_GUARD <= now),
                      key=lambda g: (g.time, g.id))
    j = 0
    for g in sorted(games, key=lambda g: (g.time, g.id)):
        cutoff = min(now, g.time)
        while j < len(finished) and finished[j].time + FINAL_GUARD <= cutoff:
            prev = finished[j]
            h, a = prev.home_id, prev.away_id
            hp, ap = prev.scores
            advantage = 0 if prev.neutral else 55
            expected = 1 / (1 + 10 ** ((elo[a] - elo[h] - advantage) / 400))
            change = 23 * ((hp > ap) + 0.5 * (hp == ap) - expected)
            elo[h] += change
            elo[a] -= change
            recent[h].append((hp, ap, prev.time))
            recent[a].append((ap, hp, prev.time))
            last[h] = last[a] = prev.time
            j += 1

        def form(team):
            records = recent[team]
            weights = [0.88 ** i * (0.60 if (cutoff - r[2]).days > 120 else 1)
                       for i, r in enumerate(reversed(records))]
            def mean(i):
                return (3 * DEFAULT_POINTS + sum(w*r[i] for w, r in zip(weights, reversed(records)))) / (3+sum(weights))
            rest = min(28, max(3, (g.time-last[team]).days)) if team in last else 14
            return mean(0), mean(1), len(records), rest

        ha, hd, hn, hr = form(g.home_id)
        aa, ad, an, ar = form(g.away_id)
        home_edge = 0 if g.neutral else 2.4
        strength = elo[g.home_id] - elo[g.away_id]
        regular_margin = 0.70 * ((ha+ad)-(aa+hd))/2 + 0.30*strength/20 + home_edge
        regular_total = (ha+ad+aa+hd)/2
        vector = [ha, hd, aa, ad, hn, an, hr, ar, strength, int(g.neutral),
                  regular_margin, regular_total]
        advanced = advanced or {}
        hm = advanced.get((g.id, g.home_id), {})
        am = advanced.get((g.id, g.away_id), {})
        metric_keys = ("off_epa", "def_epa", "off_success", "def_success",
                       "pass_epa", "rush_epa")
        for item in (hm, am):
            vector.extend(item.get(key) if item.get(key) is not None else 0.0 for key in metric_keys)
            vector.append(int(item.get("off_epa") is not None))
        yield g, vector, (regular_margin, regular_total)


def sign(n):
    return 1 if n > 0 else -1 if n < 0 else 0


def prediction(raw):
    m, t = raw
    t = round(max(0, float(t)), 2)
    m = round(max(-t, min(t, float(m))), 2)
    return {"home_margin": m, "total": t, "home_points": round((t+m)/2, 1),
            "away_points": round((t-m)/2, 1)}


def picks(p, lines):
    margin, total = p["home_margin"], p["total"]
    side = lambda n: "home" if n > 0 else "away" if n < 0 else None
    line, ou = lines.get("home_spread"), lines.get("total")
    return {"winner": side(margin), "spread": side(round(margin+line, 6)) if line is not None else None,
            "total": ("over" if total > ou else "under" if total < ou else None) if ou is not None else None}


def grade(p, lines, scores):
    hp, ap = scores
    margin, total = hp-ap, hp+ap
    line, ou = lines.get("home_spread"), lines.get("total")
    actual = [sign(margin), None if line is None else sign(margin+line),
              None if ou is None else sign(total-ou)]
    directions = picks(p, lines)
    return {market: ("unavailable" if outcome is None else "push" if outcome == 0 else
                     "no_pick" if directions[market] is None else
                     "hit" if (directions[market] in ("home", "over")) == (outcome > 0) else "miss")
            for market, outcome in zip(MARKETS, actual)}


def train(rows, half_life=HISTORY_HALF_LIFE):
    if len(rows) < 200:
        raise ValueError("Not enough prior completed FBS matchups to fit the ML model")
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from threadpoolctl import threadpool_limits

    xs = [x for _, x, _ in rows]
    newest = max(g.season for g,_,_ in rows)
    weights = [2 ** ((g.season-newest)/half_life) for g,_,_ in rows] if half_life else None
    margins = [g.scores[0]-g.scores[1] for g, _, _ in rows]
    totals = [sum(g.scores) for g, _, _ in rows]
    with threadpool_limits(limits=2):
        models = []
        for target in (margins, totals):
            ridge = make_pipeline(StandardScaler(), Ridge(alpha=35)).fit(xs, target, ridge__sample_weight=weights)
            boosted = HistGradientBoostingRegressor(max_iter=130, max_leaf_nodes=12,
                       min_samples_leaf=32, l2_regularization=10, learning_rate=.055,
                       random_state=26).fit(xs, target, sample_weight=weights)
            models.append((ridge, boosted))
    return models


def predict(models, rows):
    from threadpoolctl import threadpool_limits
    if not rows:
        return []
    xs = [x for _, x, _ in rows]
    with threadpool_limits(limits=2):
        return list(zip(*[(0.55*a.predict(xs)+0.45*b.predict(xs)).tolist() for a, b in models]))


def replay(rows, season, min_train_season=FIRST_SEASON, half_life=HISTORY_HALF_LIFE):
    """One forward-season holdout. No past DraftKings lines are fabricated."""
    start = [r for r in rows if min_train_season <= r[0].season < season and r[0].scores is not None]
    test = [r for r in rows if r[0].season == season and r[0].scores is not None]
    if len(start) < 200 or not test:
        return None
    report = {"season": season, "games": len(test), "training_games": len(start),
              "markets": "winner and score error only; no historical lines used"}
    for label, values in (("regular", [r[2] for r in test]), ("ml", predict(train(start, half_life), test))):
        g = [r[0] for r in test]
        ps = list(map(prediction, values))
        report[label] = {"winner_hits": sum(sign(p["home_margin"]) == sign(a.scores[0]-a.scores[1])
                                            and p["home_margin"] != 0 for p, a in zip(ps, g)),
                         "winner_decisions": sum(p["home_margin"] != 0 and a.scores[0] != a.scores[1]
                                                 for p, a in zip(ps, g)),
                         "margin_mae": round(sum(abs(p["home_margin"]-(a.scores[0]-a.scores[1]))
                                                 for p,a in zip(ps,g))/len(g), 2),
                         "total_mae": round(sum(abs(p["total"]-sum(a.scores))
                                                for p,a in zip(ps,g))/len(g), 2)}
    return report


def ascii_text(s):
    return unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()


def norm(s):
    return re.sub(r"[^a-z0-9]", "", ascii_text(s).replace("&", "and"))


ALIASES = {
    "miamioh": ["miami (ohio)", "miami ohio", "miami redhawks"],
    "miami": ["miami (fl)", "miami florida", "miami hurricanes"],
    "olemiss": ["mississippi rebels"], "lsu": ["louisiana state tigers"],
    "ohio": ["ohio bobcats"], "connecticut": ["uconn huskies", "uconn"],
    "utep": ["texas el paso miners"], "utsa": ["texas san antonio roadrunners"],
    "army": ["army west point black knights"], "pittsburgh": ["pitt panthers"],
    "massachusetts": ["umass minutemen", "umass"],
    "louisiana": ["louisiana lafayette ragin cajuns", "ul lafayette ragin cajuns"],
    "usc": ["southern california trojans"], "smu": ["southern methodist mustangs"],
    "california": ["california golden bears", "cal bears"],
    "hawaii": ["hawai'i rainbow warriors"],
}


# Exact school identities validated against ESPN schedule fields. They must
# not become generic prefixes: "Arizona St" is not "Arizona", and an unknown
# "Mississippi ..." school must not be relabeled as Ole Miss.
EXACT_SCHOOL_ALIASES = {
    "arizonastate": ["Arizona St"], "oklahomastate": ["Oklahoma St"],
    "oregonstate": ["Oregon St"], "texasstate": ["Texas St"], "boisestate": ["Boise St"],
    "centralmichigan": ["C Michigan"], "floridaatlantic": ["FAU"], "fresnostate": ["Fresno St"],
    "georgiasouthern": ["GA Southern"], "jacksonvillestate": ["Jax State"],
    "kennesawstate": ["Kennesaw St"], "middletennessee": ["MTSU"], "northdakotastate": ["N Dakota St"],
    "pittsburgh": ["Pitt"], "sandiegostate": ["San Diego St"], "westernmichigan": ["W Michigan"],
    "smu": ["Southern Methodist", "Southern Methodist University"],
    "usc": ["Southern California", "University of Southern California"],
    "olemiss": ["Mississippi", "University of Mississippi"],
}


def resolver(games):
    by_school = defaultdict(set)
    exact = defaultdict(set)
    reserved_aliases = {norm(alias) for values in EXACT_SCHOOL_ALIASES.values() for alias in values}
    for g in games:
        for name, ident in ((g.home,g.home_id),(g.away,g.away_id)):
            for value in [name, *ALIASES.get(norm(name), [])]:
                by_school[norm(value)].add(ident)
            for value in EXACT_SCHOOL_ALIASES.get(norm(name), []):
                exact[norm(value)].add(ident)

    def resolve(label):
        if not isinstance(label, str):
            return None
        full = norm(label)
        if full in reserved_aliases:
            matches = exact.get(full,set()) | by_school.get(full, set())
            return next(iter(matches)) if len(matches) == 1 else None
        tokens = re.findall(r"[a-z0-9]+|&", ascii_text(label))
        # School name is a complete word prefix, never an arbitrary substring.
        for i in range(len(tokens),0,-1):
            prefix = norm(" ".join(tokens[:i]))
            matches = by_school.get(prefix)
            if matches:
                # An exact-only alias with a different owner makes even the
                # otherwise-valid prefix ambiguous.
                matches = matches | exact.get(prefix,set())
                return next(iter(matches)) if len(matches)==1 else None
            if prefix in reserved_aliases:
                # Do not fall through to the shorter "Arizona", "Oregon", etc.
                return None
        return None
    return resolve


def line_for(g, events, identify, now):
    candidates = []
    for event in events:
        t = stamp(event.get("commence_time"))
        if not t or t - now <= timedelta(0) or abs(t-g.time) > timedelta(minutes=5):
            continue
        ids = (identify(event.get("home_team")), identify(event.get("away_team")))
        if not all(ids) or set(ids) != {g.home_id,g.away_id}:
            continue
        for book in event.get("bookmakers", []):
            if book.get("key") == "draftkings":
                candidates.append((event, book))
    if len(candidates) != 1:
        return {}
    event, book = candidates[0]
    if book.get("topped_up") or book.get("available") is False:
        return {}
    lines = {}
    for mk, field in (("spreads","home_spread"), ("totals","total"), ("h2h","moneyline")):
        markets = [m for m in book.get("markets", []) if m.get("key")==mk]
        if len(markets)!=1:
            continue
        m = markets[0]
        # The bookmaker heartbeat is not selection-level evidence.
        ts = stamp(m.get("last_update") or m.get("line_changed_at"))
        if not ts or not now-MAX_QUOTE_AGE <= ts <= now or m.get("available") is False or m.get("topped_up"):
            continue
        outcomes = m.get("outcomes", [])
        if len(outcomes)!=2 or any(o.get("available") is False or o.get("suspended") for o in outcomes):
            continue
        if mk == "totals":
            points = {o.get("name","").lower():number(o.get("point")) for o in outcomes}
            if points.keys() != {"over","under"} or points["over"] is None or not 0 < points["over"] <= 200 or points["over"]!=points["under"]:
                continue
            lines[field] = points["over"]
        else:
            vals = {identify(o.get("name")): number(o.get("price" if mk=="h2h" else "point")) for o in outcomes}
            if vals.keys() != {g.home_id,g.away_id} or any(v is None for v in vals.values()):
                continue
            h,a = vals[g.home_id],vals[g.away_id]
            if mk == "spreads":
                if h != -a or abs(h)>100:
                    continue
                lines[field]=h
            else:
                if abs(h)<100 or abs(a)<100:
                    continue
                lines.update(home_moneyline=h, away_moneyline=a)
        lines[field+"_updated_at"] = ts.isoformat()
    if lines:
        lines.update(source="DraftKings via ParlayAPI", observed_at=now.isoformat(), event_id=event.get("id"))
    return lines


def get_odds(key, slots=None):
    if not key:
        return []
    query = urlencode(dict(regions="us", bookmakers="draftkings", markets="h2h,spreads,totals",
                           oddsFormat="american", dateFormat="iso", include="normalized,verification"))
    raw, _ = budget.request_json(ODDS+"?"+query, key=key, sport="ncaaf", kind="game", slots=slots or [])
    if not isinstance(raw, list):
        raise ValueError("Unexpected ParlayAPI payload shape")
    return raw


def publish(games, now, season, old, markets, odds_state, allow_lock=True, advanced=None, drive_data=None, records=None, clock=None, display_lines=None):
    rows = list(features(games, now, advanced))
    finalized = [r for r in rows if r[0].scores is not None and r[0].time+FINAL_GUARD<=now]
    slate = [r for r in rows if r[0].season == season and on_slate(r[0],now)]
    past = {g.id:g for g,_,_ in rows if g.season==season}
    model = train(finalized)
    ml_default = {row[0].id: value for row, value in zip(slate, predict(model, slate), strict=True)}
    ml_pace = {}
    fallback = {}
    if drive_data is None:
        fallback = {g.id: "pace_input_not_loaded" for g, _, _ in slate}
    else:
        drives, drive_seasons = drive_data
        if season not in drive_seasons:
            fallback = {g.id: "pace_current_feed_missing" for g, _, _ in slate}
        elif not set(range(fbs_pace.PACE_START, season)).issubset(drive_seasons):
            fallback = {g.id: "pace_training_feed_incomplete" for g, _, _ in slate}
        else:
            signals = fbs_pace.pace_by_game(games, drives, now, FINAL_GUARD)
            slate_pace = []
            for item in slate:
                g = item[0]
                reason = fbs_pace.ineligible_reason(g, games, drives, signals, now, FINAL_GUARD)
                if reason:
                    fallback[g.id] = reason
                else:
                    slate_pace.append(item)
            if slate_pace:
                augmented = fbs_pace.extend(slate_pace, signals)
                values = predict(train(fbs_pace.extend(finalized, signals)), augmented)
                ml_pace = {row[0].id: value for row, value in zip(augmented, values, strict=True)}
    prior = old if old.get("season")==season else {}
    locks = {i:lock for i,lock in prior.get("locks",{}).items()
             if i in past and stamp(lock["kickoff"])==past[i].time and stamp(lock["locked_at"])<past[i].time}
    lookup = resolver([g for g in games if g.season == season])
    recent_scores = recent_contexts(games, [g for g, _, _ in slate], now, FINAL_GUARD,
                                    kickoff=lambda g: g.time, source="Completed FBS vs FBS schedule games")
    upcoming = []
    candidates = []
    for g, vector, reg in slate:
        ml = ml_pace.get(g.id, ml_default[g.id])
        lines = line_for(g, markets,lookup,now)
        versions = dict(regular=prediction(reg), ml=prediction(ml))
        row = {"id":g.id,"home":g.home,"away":g.away,"week":g.week,"stage":g.stage,
               "home_conference":g.home_conference,"away_conference":g.away_conference,
               "neutral":g.neutral,"kickoff":g.time.isoformat(),"lines":lines,**versions}
        row["ml_variant"] = "pace_v1" if g.id in ml_pace else "baseline"
        if g.id in fallback:
            row["ml_pace_fallback"] = fallback[g.id]
        row["advanced"] = {
            "home": {"off_epa":vector[12],"def_epa":vector[13],"off_success":vector[14],"def_success":vector[15],
                     "pass_epa":vector[16],"rush_epa":vector[17],"available":bool(vector[18])},
            "away": {"off_epa":vector[19],"def_epa":vector[20],"off_success":vector[21],"def_success":vector[22],
                     "pass_epa":vector[23],"rush_epa":vector[24],"available":bool(vector[25])}}
        if g.id in recent_scores:
            row["matchup_context"] = recent_scores[g.id]
        row["picks"] = {name:picks(p,lines) for name,p in versions.items()}
        if g.id not in locks and allow_lock and LOCK_END <= g.time-now <= LOCK_START:
            locks[g.id] = dict(row, locked_at=now.isoformat())
        upcoming.append(locks.get(g.id,row))
        candidates.append(row)
        active = dict(upcoming[-1])
        if g.postseason_label:
            active["postseason_label"] = g.postseason_label
        shown = (display_lines or {}).get(g.id, {})
        seen = stamp(shown.get("observed_at"))
        if not active["lines"] and shown.get("display_only") is True and seen and now-MAX_QUOTE_AGE <= seen <= now:
            active["display_lines"] = shown
            active["picks"] = {name:picks(active[name],shown) for name in ("regular","ml")}
        upcoming[-1] = active
    comparison = trial.capture(records if records is not None else {},candidates,list(past.values()),now,lambda g:g.time,clock) if allow_lock else {}
    for row in upcoming:
        if not row.get("lines") and not row.get("display_lines"):
            g=past[row["id"]]
            fallback=trial.saved_display_quote((records or {}).get(g.id),g,g.time,now)
            if fallback:
                row["display_lines"]=fallback
                row["picks"]={name:picks(row[name],fallback) for name in ("regular","ml")}
    results = []
    for k, lock in locks.items():
        g=past[k]
        if g.scores is None or g.time>=now:
            continue
        results.append(dict(lock, final={"home":g.scores[0],"away":g.scores[1]},
                            grades={m:grade(lock[m],lock["lines"],g.scores) for m in ("regular","ml")}))
    results.sort(key=lambda r:r["kickoff"],reverse=True)
    heldout = season - 1
    backtest = prior.get("backtest")
    if not backtest or backtest.get("season")!=heldout or prior.get("model_version")!=MODEL_VERSION:
        backtest = replay([(g,x,r) for g,x,r in rows if g.time+FINAL_GUARD<=now],heldout)
    training = {"first_season":min(g.season for g,_,_ in finalized),
                "latest_season":max(g.season for g,_,_ in finalized),
                "latest_completed_kickoff":max(g.time for g,_,_ in finalized).isoformat(),
                "current_season_games":sum(g.season==season for g,_,_ in finalized),
                "half_life_seasons":HISTORY_HALF_LIFE} if finalized else None
    return {"league":"FBS","model_version":MODEL_VERSION,"season":season,"generated_at":now.isoformat(),
            "training_games":len(finalized),"training":training,"odds_state":odds_state,"upcoming":upcoming,
            "locks":locks,"results":results,"backtest":backtest,"market_trial":comparison,
            "odds_coverage":{**trial.coverage(candidates,markets,odds_state),
                             "postseason_projections":sum(postseason(r[0]) for r in slate),
                             "espn_display_only":sum(g.get("display_lines",{}).get("source")=="DraftKings via ESPN" for g in upcoming),
                             "saved_display_only":sum(g.get("display_lines",{}).get("source")=="DraftKings last saved quote" for g in upcoming)}}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season",type=int,default=None)
    parser.add_argument("--input-dir", type=Path, help="Optional offline season CSV directory.")
    parser.add_argument("--output",type=Path,default=OUT)
    parser.add_argument("--no-odds",action="store_true")
    parser.add_argument("--no-lock",action="store_true")
    parser.add_argument("--check-odds",action="store_true",help="Force one NCAAF odds request for an audit.")
    parser.add_argument("--scheduled",action="store_true",help="Skip while no update is due.")
    args=parser.parse_args()
    started=datetime.now(timezone.utc)
    season=args.season or started.year-int(started.month<3)
    old=json.loads(args.output.read_text()) if args.output.exists() else {}
    archive=trial.archive(args.output,season,OUT)
    saved=trial.read(archive)
    records=saved.get("records",{})
    if old.get("season")==season and saved.get("season")==season:
        old.update(locks=saved.get("legacy_locks",old.get("locks",{})),
                   results=saved.get("legacy_results",old.get("results",[])))
    def season_games(year):
        raw=(args.input_dir/f"{year}.csv").read_text() if args.input_dir else schedule_text(year)
        block=load_games(raw,year)
        if not block:
            raise ValueError(f"Missing FBS games in schedule for {year}")
        return block

    current=season_games(season)
    display_lines={}
    if not args.input_dir and started.month in (12,1,2):
        try:
            support=json.loads(get(POSTSEASON_SCHEDULE.format(season=season)))
            old_length=len(current)
            current,display_lines=supplement_postseason(current,support,season,datetime.now(timezone.utc))
            print(f"ESPN FBS postseason: added {len(current)-old_length} named matchups; "
                  f"{len(display_lines)} DraftKings display-only lines")
        except (OSError,ValueError) as exc:
            print(f"ESPN postseason schedule unavailable ({type(exc).__name__}); using primary schedule")
        if args.no_odds:
            display_lines={}
    prior=old if old.get("season")==season else {}
    old_locks=prior.get("locks", {})
    soon=any(g.scores is None and (g.id not in old_locks or stamp(old_locks[g.id].get("kickoff"))!=g.time) and
             LOCK_END <= g.time-started <= LOCK_START for g in current)
    graded={x["id"] for x in prior.get("results", [])}
    new_final=any(g.id in old_locks and g.id not in graded and g.scores is not None for g in current)
    prev=stamp(prior.get("generated_at"))
    daily=prev is None or started-prev >= timedelta(hours=22)
    trial_due=trial.picks_due(current,records,started,lambda g:g.time,include_early=False)
    trial_final=trial.finals_due(current,records,lambda g:g.time)
    if args.scheduled and not (soon or new_final or daily or trial_due or trial_final):
        print("No college capture, final, or daily refresh due")
        return

    games=list(current)
    with ThreadPoolExecutor(max_workers=6) as pool:
        for block in pool.map(season_games, range(FIRST_SEASON, season)):
            games.extend(block)
    if len({g.id for g in games})!=len(games):
        raise ValueError("Duplicate game IDs across source seasons")
    key=os.environ.get("PARLAY_API_KEY")
    state="not_requested"
    odds=[]
    if key and not args.no_odds:
        # No extra paid calls for earlier quote research, model-only rebuilds
        # or final-result jobs. The shared budget deduplicates daily and
        # overlapping kickoff groups even when GitHub retries a run.
        slots=budget.college_slots(current,datetime.now(timezone.utc),lambda g:g.time,records)
        if slots:
            try:
                odds=get_odds(key,slots)
                state="checked"
                print(f"College odds response: {len(odds)} events (before matchup and DraftKings verification)")
            except budget.BudgetDenied as e:
                state="budget_skipped"
                print(f"College DraftKings refresh skipped: {e}")
            except (OSError, ValueError) as e:
                print(f"College DraftKings feed unavailable ({type(e).__name__}); no lines invented")
                state="unavailable"
    elif not args.no_odds:
        state="missing_key"
    observed=datetime.now(timezone.utc)
    advanced=load_advanced(range(2014, season+1))
    need_pace = any(g.season == season and on_slate(g,observed) for g in current)
    drive_data = fbs_pace.load_drives(games, observed, FINAL_GUARD, season) if need_pace and not args.input_dir else None
    result=publish(games,observed,season,old,odds,state,not args.no_lock,advanced,drive_data,
                   records,lambda:datetime.now(timezone.utc),display_lines)
    locks, results=result.pop("locks"),result.pop("results")
    # A transient schedule omission must not erase previously graded results.
    historical={r["id"]:r for r in saved.get("legacy_results",[])}
    historical.update((r["id"],r) for r in results)
    results=list(historical.values())
    result["record"]=trial.legacy_summary(results)
    sim.attach(result)
    if not args.no_lock and (records or locks or results or saved):
        save_simulations(result,records,observed,datetime.now(timezone.utc))
        trial.write(archive,{"season":season,"records":records,
                             "legacy_locks":saved.get("legacy_locks",{}) | locks,
                             "legacy_results":results})
    trial.write(args.output,result)
    coverage = {k:sum(k in g["lines"] for g in result["upcoming"])
                for k in ("home_moneyline","home_spread","total")}
    print(f"Generated {len(result['upcoming'])} FBS matchups, {len(locks)} pregame locks, "
          f"{len(results)} finals, trained on {result['training_games']} games; odds: {state}; "
          f"verified market coverage: {coverage}")


if __name__=="__main__":
    main()
