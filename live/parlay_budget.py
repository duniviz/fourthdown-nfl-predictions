"""Account-wide ParlayAPI credit reservation; never spend without a shared lease.

The provider charges three credits for one US/DK three-market board or one
NFL props board. Reserve conservatively before a call, even if it later fails.
"""
import base64
import json
import os
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from urllib.parse import urlparse, parse_qs
from zoneinfo import ZoneInfo

HOLD_UNTIL = datetime(2027, 1, 1, 6, tzinfo=timezone.utc)
NORMAL_LIMIT = 900
HARD_LIMIT = 990
COST = 3
CENTRAL = ZoneInfo("America/Chicago")
LEDGER_PATH = "data/parlay-credit-budget.json"
REPO = "duniviz/fourthdown-nfl-predictions"
SPORTS = ("nfl", "ncaaf", "ncaam")


class BudgetDenied(ValueError):
    """The request was intentionally not made."""


def utcnow():
    return datetime.now(timezone.utc)


def stamp(value):
    try:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return result.astimezone(timezone.utc) if result.tzinfo else None
    except (ValueError, TypeError):
        return None


def hold(now):
    return now < HOLD_UNTIL


def daily_slot(now):
    return "day:" + now.astimezone(CENTRAL).date().isoformat()


def group_slots(kickoffs, now):
    """A single full-sport request covers all simultaneously eligible groups."""
    return sorted({"kick:" + k.astimezone(timezone.utc).isoformat()
                   for k in kickoffs if now < k})


def college_slots(games, now, kickoff, records):
    upcoming = [g for g in games if g.scores is None and kickoff(g) > now]
    near = [kickoff(g) for g in upcoming if timedelta(minutes=10) <= kickoff(g)-now <= timedelta(minutes=55)
            and (stamp(records.get(g.id, {}).get("kickoff")) != kickoff(g)
                 or len(records.get(g.id, {}).get("markets", {})) < 3)]
    if near:
        return group_slots(near, now)
    if any(kickoff(g)-now <= timedelta(hours=36) for g in upcoming):
        return [daily_slot(now)]
    return []


def nfl_slots(now):
    # The pregame writer passes exact kickoff groups, not arbitrary refresh IDs.
    raw = os.environ.get("PARLAY_BUDGET_SLOTS")
    if raw is not None:
        try:
            values = json.loads(raw)
            if not isinstance(values, list):
                return []
            dates = [stamp(v) for v in values if not str(v).startswith("evening:")]
            groups = group_slots([v for v in dates if v and timedelta(minutes=5) <= v-now <= timedelta(minutes=60)], now)
            return groups or ([daily_slot(now)] if any(str(v).startswith("evening:") for v in values) else [])
        except (TypeError, ValueError):
            return []
    try:
        data = json.loads(Path("data/live-v2.json").read_text())
        upcoming = [stamp(g.get("kickoff_utc")) for g in data.get("games", [])]
    except (OSError, ValueError, TypeError):
        return []
    near=group_slots([k for k in upcoming if k and timedelta(minutes=5)<=k-now<=timedelta(minutes=60)],now)
    return near or ([daily_slot(now)] if any(k and now < k <= now+timedelta(days=7) for k in upcoming) else [])


def forecast_demand(now, state, paths=None):
    """Conservative cost of upcoming known kickoff windows through month-end.

    One credit reservation per exact group is an upper bound; overlapping
    45-minute college windows can be fulfilled together. Only existing dated
    schedules are used, not hard-coded sport seasons.
    """
    paths = paths or {"nfl": "data/live-v2.json", "ncaaf": "data/college-football.json",
                      "ncaam": "data/college-basketball.json"}
    claimed = set(state.get("slots", {}))
    month = now.strftime("%Y-%m")
    demand = {}
    for sport in SPORTS:
        try:
            data = json.loads(Path(paths[sport]).read_text())
            rows = data.get("games" if sport == "nfl" else "upcoming", [])
            times = {stamp(x.get("kickoff_utc" if sport == "nfl" else "kickoff")) for x in rows}
            groups = group_slots([k for k in times if k and k > now and k.strftime("%Y-%m") == month], now)
        except (OSError, ValueError, TypeError, KeyError):
            # Unknown future schedule is not evidence that a sport ended.
            demand[sport] = 30 if sport != "ncaam" else 60
            continue
        kinds = ("game", "props") if sport == "nfl" else ("game",)
        demand[sport] = COST * sum(f"{sport}:{kind}:{slot}" not in claimed
                                   for slot in groups for kind in kinds)
    return demand


def strict_int(value):
    if type(value) is int and value >= 0:
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    raise BudgetDenied("Provider credit count missing or invalid")


def normalized_state(data, month):
    if not isinstance(data, dict) or data.get("schema") != 1:
        raise BudgetDenied("Shared credit ledger invalid")
    if data.get("month") != month:
        return {"schema": 1, "month": month, "reservations": {}, "slots": {},
                "reserved_credits": 0, "by_sport": {s: 0 for s in SPORTS}}
    if (not isinstance(data.get("reservations"), dict) or not isinstance(data.get("slots"), dict)
            or not isinstance(data.get("by_sport"), dict)
            or strict_int(data.get("reserved_credits")) != sum(strict_int(v.get("cost")) for v in data["reservations"].values())):
        raise BudgetDenied("Shared credit ledger inconsistent")
    return data


def decide(state, sport, kind, slots, now, provider_used, remaining, demand):
    """Mutate a copy only after a verified accounting decision."""
    if sport not in SPORTS or kind not in ("game", "props") or (kind == "props" and sport != "nfl"):
        raise BudgetDenied("Unrecognized paid market family")
    if not slots:
        raise BudgetDenied("No eligible game or daily refresh")
    pregame = any(s.startswith("kick:") for s in slots)
    keys = [f"{sport}:{kind}:{s}" for s in slots]
    pending = [k for k in keys if k not in state["slots"]]
    if not pending:
        raise BudgetDenied("Already attempted this daily or kickoff group")
    if state.get("billing_anomaly"):
        raise BudgetDenied("Unexpected provider billing; no paid request until reviewed")
    unresolved = sum(v["cost"] for v in state["reservations"].values() if not v.get("finished"))
    observed_remaining=min(remaining,strict_int(state.get("provider_remaining_after",remaining)))
    spent = max(state["reserved_credits"], provider_used + unresolved, 1000-observed_remaining + unresolved)
    # Never spend the final ten credits; normal traffic cannot touch reserve.
    limit = HARD_LIMIT if pregame else NORMAL_LIMIT
    if observed_remaining < COST + (1000-limit) or spent+COST > limit:
        raise BudgetDenied("Monthly credit ceiling reached")
    # Nonessential dailies give way to future pregame groups. Basketball
    # cannot exhaust the allocation needed by scheduled football games.
    projected = sum(demand.values()) if not pregame else (
        demand.get("nfl", 0)+demand.get("ncaaf", 0) if sport == "ncaam" else 0)
    if spent+COST+projected > limit:
        raise BudgetDenied("Credits reserved for forthcoming pregame groups")
    ident = uuid.uuid4().hex
    # A pregame refresh also counts as today's ordinary board refresh. Daily
    # slots never prevent a distinct pregame group from requesting once.
    if pregame:
        pending.append(f"{sport}:{kind}:{daily_slot(now)}")
    for k in pending:
        state["slots"].setdefault(k, ident)
    state["reservations"][ident] = {"sport": sport, "kind": kind, "cost": COST,
                                     "reserved_at": now.isoformat(), "pregame": pregame}
    state["reserved_credits"] += COST
    state["by_sport"][sport] = strict_int(state["by_sport"].get(sport, 0)) + COST
    state["provider_remaining_before"] = remaining
    state["provider_observed_at"] = now.isoformat()
    return ident


class GithubLedger:
    """Compare-and-swap contents API. Never touch a local checked-out ledger."""
    def __init__(self):
        token = os.environ.get("PARLAY_BUDGET_TOKEN", "")
        if not token or os.environ.get("GITHUB_REPOSITORY") != REPO:
            raise BudgetDenied("Shared credit reservation unavailable; no paid request")
        self.url = f"https://api.github.com/repos/{REPO}/contents/{LEDGER_PATH}"
        self.headers = {"Authorization": "Bearer "+token, "Accept": "application/vnd.github+json",
                        "X-GitHub-Api-Version": "2022-11-28"}

    def read(self):
        with urlopen(Request(self.url+"?ref=main", headers=self.headers), timeout=12) as r:
            value = json.load(r)
        return json.loads(base64.b64decode(value["content"])), value["sha"]

    def write(self, state, sha):
        encoded = base64.b64encode((json.dumps(state, separators=(",", ":"))+"\n").encode()).decode()
        payload = json.dumps({"message": "Reserve or reconcile ParlayAPI credit budget",
                              "content": encoded, "sha": sha, "branch": "main"}).encode()
        with urlopen(Request(self.url, headers={**self.headers, "Content-Type": "application/json"},
                             data=payload, method="PUT"), timeout=15) as r:
            json.load(r)

    def change(self, func):
        for attempt in range(6):
            value, sha = self.read()
            result = func(value)
            try:
                self.write(value, sha)
            except HTTPError as exc:
                if exc.code not in (409, 422) or attempt == 5:
                    raise
                time.sleep(.2*(attempt+1))
                continue
            return result
        raise BudgetDenied("Shared credit reservation conflicted")


def provider_usage(key):
    """Documented zero-credit usage endpoint; omit personal fields from logs."""
    with urlopen(Request("https://parlay-api.com/v1/usage",
                         headers={"X-API-Key": key, "Accept": "application/json"}), timeout=12) as r:
        obj = json.load(r)
    return strict_int(obj.get("credits_used")), strict_int(obj.get("credits_remaining"))


def valid_paid_route(url, sport, kind):
    codes={"nfl":"americanfootball_nfl","ncaaf":"americanfootball_ncaaf","ncaam":"basketball_ncaab"}
    if sport not in codes or kind not in ("game","props") or (kind=="props" and sport!="nfl"):
        return False
    path=urlparse(url)
    route="odds" if kind=="game" else "props"
    if path.scheme!="https" or path.netloc!="parlay-api.com" or path.path!=f"/v1/sports/{codes[sport]}/{route}":
        return False
    q=parse_qs(path.query)
    if q.get("bookmakers")!=["draftkings"]:
        return False
    if kind=="game":
        return q.get("regions")==["us"] and len(q.get("markets",[]))==1 and set(q["markets"][0].split(","))=={"h2h","spreads","totals"}
    return q.get("limit")==["10000"]


def request_json(url, *, key, sport, kind, slots, timeout=35):
    now = utcnow()
    if hold(now):
        raise BudgetDenied("December credit hold until January 1 Central")
    if not key or not slots:
        raise BudgetDenied("No key or eligible refresh")
    if not valid_paid_route(url,sport,kind):
        raise BudgetDenied("Unapproved or differently priced odds route")
    try:
        ledger = GithubLedger()
        used, remaining = provider_usage(key)
        month = now.strftime("%Y-%m")
        def reserve(data):
            state = normalized_state(data, month)
            if state is not data:
                data.clear()
                data.update(state)
            return decide(data, sport, kind, slots, now, used, remaining, forecast_demand(now, data))
        ident = ledger.change(reserve)
    except BudgetDenied:
        raise
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise BudgetDenied("Could not verify/reserve credits; paid request skipped") from exc
    # The request is attempted exactly once after reservation. On uncertain
    # network/error result leave it reserved, never reclaim/retry the slot.
    with urlopen(Request(url, headers={"X-API-Key": key, "Accept": "application/json",
                                      "User-Agent": "FourthDown/1.0"}), timeout=timeout) as response:
        headers = response.headers
        payload = json.load(response)
    try:
        actual = strict_int(headers.get("x-requests-last"))
        left = strict_int(headers.get("x-requests-remaining"))
        def finish(data):
            if data.get("month") != month or ident not in data.get("reservations", {}):
                raise BudgetDenied("Reservation disappeared")
            entry = data["reservations"][ident]
            entry.update(finished=True, actual_credits=actual)
            if actual>COST:
                data["billing_anomaly"]=True
            data["provider_remaining_after"] = min(left, data.get("provider_remaining_after", left))
            data["provider_observed_at"] = utcnow().isoformat()
        ledger.change(finish)
        print(f"ParlayAPI budget: charged {actual}; provider credits remaining {left}")
    except (OSError,ValueError,TypeError,KeyError):
        print("::warning::Credit charge not reconciled; conservative reservation retained")
    return payload, headers
