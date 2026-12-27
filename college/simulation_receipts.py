"""Archive simulation evidence from the same pregame snapshot as each lock."""
from college import market_trial as trial

DRAWS = 10000
KEYS = {"winner": ("home", "away", "push"), "spread": ("home", "away", "push"),
        "total": ("over", "under", "push")}


def exact_counts(value, market):
    keys = KEYS[market]
    if not isinstance(value, dict) or any(type(value.get(k)) is not int or value[k] < 0 for k in keys):
        return None
    counts = {k:value[k] for k in keys}
    return counts if sum(counts.values()) == DRAWS else None


def preserve(feed, records, started, simulated):
    """Only decorate a new lock with the simulation actually published for it."""
    for row in feed.get("upcoming", []):
        record = records.get(row.get("id"), {})
        tip = trial.timestamp(record.get("kickoff"))
        sim = row.get("simulation", {})
        if (not tip or trial.timestamp(row.get("kickoff")) != tip or not started <= simulated < tip
                or sim.get("draws") != DRAWS or sim.get("source") != "DraftKings via ParlayAPI"):
            continue
        for market, lock in record.get("markets", {}).items():
            at = trial.timestamp(lock.get("captured"))
            if market not in KEYS or "simulation" in lock or not at or not started <= at <= simulated:
                continue
            quote = trial.snapshot(row.get("lines", {}), market, tip, simulated)
            if not quote or quote != lock.get("quote"):
                continue
            if market != "winner":
                field = "home_spread" if market == "spread" else "total"
                if sim.get("line", {}).get(field) != quote["values"][0]:
                    continue
            models = {}
            summaries = {}
            for name in ("regular", "ml"):
                model = row.get(name, {})
                if [model.get("home_margin"), model.get("total")] != lock.get("models", {}).get(name):
                    continue
                value = exact_counts(sim.get("models", {}).get(name, {}).get(market), market)
                if value is not None:
                    models[name] = value
                    summary = sim.get("models", {}).get(name, {}).get("score_draw_summary")
                    if isinstance(summary, dict): summaries[name] = summary
            if models:
                lock["simulation"] = {
                    "draws":DRAWS, "method":sim.get("method"), "error_season":sim.get("error_season"),
                    "forecast_at":feed.get("generated_at"), "simulated_at":simulated.isoformat(),
                    "models":models, "score_draw_summaries":summaries,
                }
