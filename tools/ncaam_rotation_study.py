"""Lab-only NCAAM player rotation replay. Never imported by live forecasting.

Usage: python -m tools.ncaam_rotation_study
Optional: --seasons 2023 2024 2025 2026 (first season trains the next).
Downloads only public SportsDataverse ESPN boxscore parquet archives.
"""
import argparse
import concurrent.futures
import json

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

SOURCE = (
    "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/"
    "espn_mens_college_basketball_player_boxscores/player_box_{}.parquet"
)
STATS = ["minutes", "points", "rebounds", "assists",
         "field_goals_attempted", "free_throws_attempted"]
COLUMNS = ["game_id", "team_id", "athlete_id", "game_date", *STATS,
           "team_score", "opponent_team_score", "opponent_team_id"]
BASE = [f"{k}_{v}" for k in ("l5", "l10", "season") for v in STATS]
CONTEXT = BASE + [f"{k}_{v}" for k in ("l3", "last", "prev") for v in STATS] + [
    "played5", "abs1", "abs2", "selfmiss1", "selfmiss2"
]
RATE = [f"rate_{v}" for v in STATS[1:]]


def prior_features(prior):
    """Only completed earlier team games; target-game data is not accepted."""
    if prior.ndim != 3 or prior.shape[0] < 10 or prior.shape[2] != len(STATS):
        raise ValueError("Need ten earlier team games and six boxscore fields")
    a, b, c, h = (prior[-5:].mean(0), prior[-10:].mean(0),
                  prior.mean(0), prior[-3:].mean(0))
    eligible = (b[:, 0] >= 10) & ((prior[-10:, :, 0] > 0).sum(0) >= 3)
    old_minutes = prior[-10:-2, :, 0].mean(0)
    regular = old_minutes >= 15
    miss = (prior[-1, :, 0] == 0) & regular
    miss2 = (prior[-2:, :, 0].sum(0) == 0) & regular
    absence = old_minutes * miss
    absence2 = old_minutes * miss2
    rate = (prior[-10:].sum(0)[:, 1:] + np.array([10, 4, 2, 8, 4])) / (
        prior[-10:].sum(0)[:, 0, None] + 20
    )
    features = np.column_stack((a, b, c, h, prior[-1], prior[-2],
                                (prior[-5:, :, 0] > 0).sum(0),
                                absence.sum() - absence, absence2.sum() - absence2,
                                miss, miss2, rate))
    team_context = [float(absence.sum()), float(absence2.sum()),
                    float((a[:, 0] - b[:, 0]).std()),
                    float(np.sum(a[:, 1] * (~miss2)))]
    return eligible, features, regular, old_minutes, team_context


def build_rows(year, data):
    """Rows contain labels and prior features separately. Oracle is diagnostic only."""
    data = data.dropna(subset=["athlete_id", "minutes", "team_score",
                               "opponent_team_score"]).copy()
    data = data.drop_duplicates(["game_id", "athlete_id"], keep=False)
    data["game_date"] = pd.to_datetime(data.game_date)
    out, teamout = [], []
    for tid, z in data.groupby("team_id"):
        z = z.sort_values(["game_date", "game_id"])
        games = z[["game_id", "game_date", "team_score", "opponent_team_score",
                   "opponent_team_id"]].drop_duplicates("game_id")
        games = games[~games.game_date.duplicated(keep=False)]
        if len(games) < 12:
            continue
        z = z[z.game_id.isin(games.game_id)]
        pids = z.athlete_id.unique()
        x = np.stack([
            z.pivot(index="game_id", columns="athlete_id", values=stat)
             .reindex(index=games.game_id, columns=pids).fillna(0).values
            for stat in STATS
        ], axis=2)
        ok = (x[:, :, 0].sum(1) >= 190) & (x[:, :, 0].sum(1) <= 300)
        x, games = x[ok], games.iloc[np.flatnonzero(ok)]
        for j in range(10, len(x)):
            prior, cur = x[:j], x[j]
            eligible, features, regular, old_minutes, context = prior_features(prior)
            # Oracle target absences exist solely for retrospective diagnostics.
            # Neither predictive model can access this column.
            oracle = old_minutes * ((cur[:, 0] == 0) & regular)
            game = games.iloc[j]
            for k in np.flatnonzero(eligible):
                out.append((year, int(game.game_id), tid, pids[k], *cur[k],
                            *features[k], oracle.sum() - oracle[k]))
            teamout.append((year, int(game.game_id), tid, float(game.team_score),
                            float(game.opponent_team_score), game.opponent_team_id,
                            *[games.iloc[max(0, j-n):j].team_score.mean()
                              for n in (3, 5, 10, j)], *context))
    return (pd.DataFrame(out, columns=["season_year", "game", "team", "player",
                                        *STATS, *CONTEXT, *RATE, "oracle"]),
            pd.DataFrame(teamout, columns=["season", "game", "team", "score",
                                           "opp_score", "opp", "l3", "l5", "l10",
                                           "all", "abs1", "abs2", "rotation",
                                           "active_points"]))


def model(train, test, features, target, alpha=100):
    return make_pipeline(StandardScaler(), Ridge(alpha=alpha)).fit(
        train[features], train[target]).predict(test[features])


def evaluate(players, teams):
    report = []
    for year in sorted(players.season_year.unique())[1:]:
        train = players[players.season_year < year]
        test = players[players.season_year == year].copy()
        affected = test.abs1 > 0
        absent = test.oracle > 0
        metrics = {}
        for stat in STATS:
            selected = min(("l5", "l10", "season"),
                           key=lambda k: mean_absolute_error(train[stat], train[f"{k}_{stat}"]))
            p0 = np.maximum(model(train, test, BASE, stat), 0)
            p1 = np.maximum(model(train, test, CONTEXT, stat), 0)
            p2 = np.maximum(model(train, test, CONTEXT + ["oracle"], stat), 0)
            if stat == "minutes":
                test["pred_minutes"] = p1
            metric = {
                "best_simple_baseline": selected,
                "simple_mae": mean_absolute_error(test[stat], test[f"{selected}_{stat}"]),
                "baseline_mae": mean_absolute_error(test[stat], p0),
                "rotation_mae": mean_absolute_error(test[stat], p1),
                "oracle_absence_mae_not_pregame": mean_absolute_error(test[stat], p2),
                "affected_baseline_mae": mean_absolute_error(test.loc[affected, stat], p0[affected]),
                "affected_rotation_mae": mean_absolute_error(test.loc[affected, stat], p1[affected]),
            }
            if stat != "minutes":
                rate = test[f"rate_{stat}"]
                metric["projected_minutes_times_rate_mae"] = mean_absolute_error(
                    test[stat], test.pred_minutes * rate)
                metric["oracle_actual_minutes_times_rate_mae_not_pregame"] = mean_absolute_error(
                    test[stat], test.minutes * rate)
            metrics[stat] = metric
        tr, te = teams[teams.season < year], teams[teams.season == year].copy()
        basic = ["l3", "l5", "l10", "all"]
        new = basic + ["abs1", "abs2", "rotation", "active_points"]
        te["base"] = model(tr, te, basic, "score", alpha=30)
        te["new"] = model(tr, te, new, "score", alpha=30)
        g = te.groupby("game").agg(n=("team", "size"), actual=("score", "sum"),
                                    base=("base", "sum"), new=("new", "sum")).query("n==2")
        # Association only: realized target-game absence is unavailable in advance.
        def realized_association(mask):
            return {v: float((test.loc[mask, v] - test.loc[mask, f"l10_{v}"]).mean())
                    for v in STATS}
        report.append({
            "season": int(year), "player_forecasts": len(test),
            "games": int(test.game.nunique()), "teams": int(test.team.nunique()),
            "previous_rotation_absence_forecasts": int(affected.sum()),
            "actual_teammate_absence_forecasts_not_pregame": int(absent.sum()),
            "metrics": metrics,
            "realized_absent_association_not_pregame": realized_association(absent),
            "realized_not_absent_association_not_pregame": realized_association(~absent),
            "team_games": len(te), "paired_games": len(g),
            "team_score_baseline_mae": mean_absolute_error(te.score, te.base),
            "team_score_rotation_mae": mean_absolute_error(te.score, te.new),
            "total_baseline_mae": mean_absolute_error(g.actual, g.base),
            "total_rotation_mae": mean_absolute_error(g.actual, g.new),
        })
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", type=int, nargs="+", default=[2023, 2024, 2025, 2026])
    args = parser.parse_args()
    years = sorted(set(args.seasons))
    if len(years) < 2:
        parser.error("Need at least two seasons")
    def load(y):
        return y, pd.read_parquet(SOURCE.format(y), columns=COLUMNS)
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, len(years))) as pool:
        datasets = list(pool.map(load, years))
    results = [build_rows(y, data) for y, data in datasets]
    players = pd.concat([p for p, _ in results], ignore_index=True)
    teams = pd.concat([t for _, t in results], ignore_index=True)
    print(json.dumps({
        "source": SOURCE, "raw_rows": sum(len(d) for _, d in datasets),
        "qualified_player_forecasts": len(players),
        "seasons": evaluate(players, teams),
        "evidence": "historical prior-only reconstruction, not saved betting lines",
    }, indent=2))


if __name__ == "__main__":
    main()
