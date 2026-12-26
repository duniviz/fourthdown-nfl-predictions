"""Temporal split and publication requirements for the research-only report."""
import math
import numpy as np

MARKETS = frozenset(("passing_yards","attempts","completions","passing_tds",
    "interceptions","rushing_yards","carries","rushing_tds","receiving_yards",
    "receptions","receiving_tds","anytime_td"))

def chronological_masks(seasons, weeks, target_year, target_week):
    s=np.asarray(seasons);w=np.asarray(weeks)
    prior=(s<target_year)|((s==target_year)&(w<target_week))
    target=(s==target_year)&(w==target_week)
    return prior,target

def validate_report(report):
    if report.get("research_only") is not True or report.get("production_changed") is not False or report.get("automatic_promotion") is not False:
        raise ValueError("Not a research-only report")
    if set(report.get("markets",{})) != MARKETS:
        raise ValueError("Incomplete market report")
    for market,item in report["markets"].items():
        for row in item.get("recent_weekly_refit",[]):
            if not isinstance(row.get("training_rows"),int) or row["training_rows"]<100 or not isinstance(row.get("paired_rows"),int) or row["paired_rows"]<=0:
                raise ValueError(f"Ineligible weekly sample: {market}")
            if len(row.get("scores",[]))!=3 or not all(math.isfinite(x) for x in row["scores"]):
                raise ValueError(f"Invalid weekly error: {market}")
    return report
