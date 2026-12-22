"""Exact identity for a DraftKings full-game quote, independent of provider IDs."""
import json
import math
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

from live.game_pregame_observations import dt

CONTRACT = json.loads((Path(__file__).resolve().parents[1] / "assets/dk-markets.json").read_text())
MARKETS = {alias: key for key, aliases in CONTRACT["markets"].items() for alias in [key, *aliases]}
TEAM_CODES = {name.lower(): key for key, names in CONTRACT["teams"].items() for name in [key, *names]}

def norm(value):
    text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode().lower()
    words = re.findall(r"[a-z0-9]+", text)
    if words and words[-1] in {"junior", "jr", "senior", "sr", "ii", "iii", "iv", "v"}:
        words.pop()
    return "".join(words)

# These aliases are for comparisons, not raw archived provider names. Retaining
# quote_key's original normalization avoids collapsing earlier saved rows.
PLAYER_ALIASES = {norm(v): norm(canonical) for canonical, names in CONTRACT.get("player_aliases", {}).items()
                  for v in [canonical, *names]}

def canonical_player(value):
    name = norm(value)
    return PLAYER_ALIASES.get(name, name)

def player_suffix(value):
    raw = str(value or "").strip().casefold()
    match = re.search(r"(?:[\s.,-]+)(jr|junior|sr|senior|ii|iii|iv|v)\.?$", raw)
    return {"junior": "jr", "senior": "sr"}.get(match[1], match[1]) if match else ""


def team(value):
    return TEAM_CODES.get(str(value or "").strip().lower())

def market(value):
    return MARKETS.get(value, value)

def finite(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None

def quote_key(q):
    return (norm(q.get("player")), market(q.get("market_key")), team(q.get("away_team")),
            team(q.get("home_team")), dt(q.get("commence_time")))

class QuoteIndex:
    def __init__(self, quotes, now):
        self.rows = defaultdict(list)
        for q in quotes:
            if q.get("bookmaker", "draftkings") != "draftkings":
                continue
            name, mk, away, home, kick = quote_key(q)
            stamp = dt(q.get("observed_at_utc") or q.get("last_update"))
            line = finite(q.get("line"))
            if not all((name, mk, away, home, kick, stamp)) or home == away:
                continue
            if line is None or line <= 0 or stamp > now or stamp >= kick:
                continue
            self.rows[(canonical_player(q.get("player")), mk, frozenset((away, home)), kick)].append((stamp, q, kick, line))

    def find(self, p, kickoff):
        key = (canonical_player(p.get("player")), market(p.get("market_key") or p.get("market")),
               frozenset((team(p.get("team")), team(p.get("opponent")))), kickoff)
        requested = player_suffix(p.get("player"))
        matches = [r for r in self.rows.get(key, [])
                   if not requested or not player_suffix(r[1].get("player"))
                   or requested == player_suffix(r[1].get("player"))]
        # An unsuffixed projection cannot choose between conflicting explicit
        # identities, even if one quote happened to be observed later.
        if not requested and len({player_suffix(r[1].get("player")) for r in matches
                                  if player_suffix(r[1].get("player"))}) > 1:
            return None
        if not matches:
            return None
        latest = max(row[0] for row in matches)
        best = [row for row in matches if row[0] == latest]
        if len({row[3] for row in best}) == 1:
            return best[0]
        return None
