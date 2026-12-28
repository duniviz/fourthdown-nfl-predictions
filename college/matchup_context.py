"""Display-only recent scoring facts from the same completed-game schedule.

No model inputs, predictions, grading or lock eligibility are changed.
"""
from collections import defaultdict
from math import isfinite


def recent_contexts(games, slate, now, guard, *, kickoff, source):
    """Use exact team IDs, current season and the existing final-score cutoff."""
    seasons = {g.season for g in slate}
    history = defaultdict(list)
    seen = set()
    for game in sorted(games, key=lambda g: (kickoff(g), g.id)):
        if (game.season not in seasons or game.id in seen or not game.scores
                or kickoff(game) + guard > now or not game.home_id
                or not game.away_id or game.home_id == game.away_id):
            continue
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool)
                   and isfinite(v) and v >= 0 and int(v) == v for v in game.scores):
            continue
        seen.add(game.id)
        for side, opponent, i in (("home", "away", 0), ("away", "home", 1)):
            history[(game.season, getattr(game, side + "_id"))].append({
                "id": game.id, "kickoff": kickoff(game).isoformat(),
                "opponent": getattr(game, opponent),
                "scored": int(game.scores[i]), "allowed": int(game.scores[1-i]),
            })
    output = {}
    for g in slate:
        if kickoff(g) <= now:
            continue
        entry = {"as_of": now.isoformat(), "source": source, "season": g.season,
                 "game_id": g.id, "kickoff": kickoff(g).isoformat()}
        for side in ("home", "away"):
            rows = [r for r in history.get((g.season, getattr(g, side + "_id")), [])
                    if r["id"] != g.id]
            if rows:
                entry[side] = {"team": getattr(g, side), "season_games": len(rows),
                               "last_games": rows[-5:]}
        if "home" in entry or "away" in entry:
            output[g.id] = entry
    return output
