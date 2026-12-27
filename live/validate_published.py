"""Reject stale/mismatched simulation data before publishing the dashboard."""
import json
import math
from pathlib import Path
from datetime import datetime

def _stamp(value):
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return d if d.tzinfo else None
    except (ValueError, TypeError):
        return None


def validate_game_simulations(forecast, sim_data):
    """Fail closed if the generated 10K draws do not match the actual score feed."""
    f, source, created = (_stamp(forecast.get("generated_at_utc")),
                          _stamp(sim_data.get("forecast_generated_at_utc")),
                          _stamp(sim_data.get("generated_at_utc")))
    if f is None or f != source or created is None or created < f:
        raise ValueError("Game simulation forecast timestamp mismatch")
    games, draws = forecast.get("games"), sim_data.get("games")
    if not isinstance(games,list) or not games or not isinstance(draws,list) or sim_data.get("simulations") != 10000:
        raise ValueError("Missing game forecasts or 10,000-draw simulations")
    def index(rows):
        out = {}
        for row in rows:
            key = row.get("game_id") if isinstance(row,dict) else None
            if not isinstance(key,str) or not key or key in out:
                raise ValueError("Missing or duplicate game ID in forecast/simulation")
            out[key] = row
        return out
    games, draws = index(games), index(draws)
    if games.keys() != draws.keys():
        raise ValueError("Game projections and simulation slate differ")
    for key, game in games.items():
        draw = draws[key]
        points = [game.get("projected_home_score"),game.get("projected_away_score")]
        if (any(type(v) not in (int,float) or not math.isfinite(v) or v < 0 for v in points)
                or draw.get("forecast_points") != points
                or _stamp(game.get("kickoff_utc")) is None
                or _stamp(game.get("kickoff_utc")) != _stamp(draw.get("kickoff_utc"))
                or any(game.get(side) != draw.get(side) or not game.get(side) for side in ("home","away"))
                or draw.get("simulations") != 10000):
            raise ValueError(f"Game simulation source identity mismatch: {key}")
        raw = draw.get("raw_counts")
        if not isinstance(raw,dict):
            raise ValueError(f"Missing raw game counts: {key}")
        for market,keys,line in (("winner",("home","away","push"),None),
                                 ("spread",("home","away","push"),"dk_home_spread"),
                                 ("total",("over","under","push"),"dk_total")):
            if line and draw.get(line) is None and market not in raw:
                continue # No captured quote is not a failed prediction.
            counts=raw.get(market)
            if (not isinstance(counts,dict) or set(counts)!=set(keys)
                    or any(type(counts[k]) is not int or counts[k]<0 for k in keys)
                    or sum(counts.values())!=10000):
                raise ValueError(f"Invalid {market} simulation counts: {key}")
    return len(games)


def validate(player_data, sim_data):
    players=player_data.get("players",[])
    sims=sim_data.get("players",[])
    if not players or not sims:
        raise ValueError("Missing player projections or simulations")
    index={}
    for s in sims:
        key=(s.get("game_id"),s.get("player_id"),s.get("stat_key"))
        if key in index:
            raise ValueError(f"Duplicate simulated player market: {key}")
        index[key]=s
    for p in players:
        key=(p.get("game_id"),p.get("player_id"),p.get("stat_key"))
        s=index.get(key)
        if s is None:
            raise ValueError(f"Missing simulation for {key}")
        expected=float(p.get("projection",0))
        simulated=float(s.get("mean_projection",float("nan")))
        if not math.isfinite(simulated) or abs(expected-simulated)>0.11:
            raise ValueError(f"Simulation/model projection mismatch: {key}: {expected} vs {simulated}")
    return len(players)

if __name__=="__main__":
    p=json.loads(Path("data/player-research.json").read_text())
    s=json.loads(Path("data/simulations.json").read_text())
    f=json.loads(Path("data/live-v2.json").read_text())
    print(f"Validated {validate_game_simulations(f,s)} game simulation pairs and {validate(p,s)} player pairs")
