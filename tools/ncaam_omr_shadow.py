"""Research-only opponent/shot matchup/recent NCAAM ML shadow.

Uses only guarded prior completed ESPN game/box observations. Does not mutate
incumbent forecasts, capture receipts, or the independently versioned Torvik
challenger. Run manually: python -m tools.ncaam_omr_shadow
"""
import csv
import io
import math
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from college import market_trial as trial
from college_basketball import project as m
from tools.ncaa_opponent_study import opponent_rows
from tools.ncaam_torvik_shadow import captures, preserve, summarize

NAME = "ncaam-omr-ml-v1"
ROOT = Path("research/ncaa/live/college-basketball")
OUT = Path("lab/data/ncaam-omr-shadow.json")


def raw_boxes(text):
    rows, bad = {}, set()
    for r in csv.DictReader(io.StringIO(text)):
        k = (r.get("game_id"), r.get("team_id"))
        if not all(k):
            continue
        if k in rows and rows[k] != r:
            bad.add(k)
        rows[k] = r
    return {k: r for k, r in rows.items() if k not in bad}


def timed_schedule(text, season):
    """Reject unknown or timezone-naive original clocks, not fabricated times."""
    source = csv.DictReader(io.StringIO(text))
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=source.fieldnames or ())
    writer.writeheader()
    for row in source:
        try:
            t = datetime.fromisoformat(
                (row.get("start_date") or row.get("date") or "").replace("Z", "+00:00")
            )
            if t.tzinfo is None or str(row.get("time_valid")).lower() != "true":
                continue
        except (TypeError, ValueError):
            continue
        writer.writerow(row)
    return m.current_schedule(out.getvalue(), season)


def profile(row, advanced, opponent_id, score):
    if not row or not advanced or row.get("opponent_team_id") != opponent_id:
        return None

    def val(k):
        n = float(row[k])
        if not math.isfinite(n) or n < 0:
            raise ValueError(k)
        return n

    try:
        fga, fgm, pa, pm, fa, fm, orb, drb, pts = (
            val(k) for k in (
                "field_goals_attempted", "field_goals_made",
                "three_point_field_goals_attempted", "three_point_field_goals_made",
                "free_throws_attempted", "free_throws_made", "offensive_rebounds",
                "defensive_rebounds", "team_score",
            )
        )
        turns = row.get("total_turnovers") or row.get("team_turnovers")
        if turns is None or not math.isfinite(float(turns)) or float(turns) < 0:
            return None
        if not (
            pts == score and 40 <= fga <= 110 and 0 <= pm <= pa <= fga
            and pm <= fgm <= fga and fgm - pm <= fga - pa and fm <= fa
            and 2 * fgm + pm + fm == pts and len(advanced) == 7
            and all(math.isfinite(v) for v in advanced) and 45 <= advanced[6] <= 115
        ):
            return None
        return np.array([
            pa/fga, pm/max(pa, 1), (fgm-pm)/max(fga-pa, 1), fa/fga,
            fm/max(fa, 1), advanced[2], advanced[3], advanced[4],
            advanced[0], advanced[6],
        ])
    except (ValueError, TypeError, KeyError, OverflowError):
        return None


def packed(games, now, advanced, raw):
    ordered = sorted(games, key=lambda g: (g.date, g.id))
    if now.tzinfo is None or any(g.date.tzinfo is None for g in ordered):
        raise ValueError("naive cutoff or schedule")
    if len({g.id for g in ordered}) != len(ordered):
        raise ValueError("duplicate schedule ID")
    done = [g for g in ordered if g.scores and g.date + m.GUARD <= now]
    # Validate BOTH team boxes against completed schedule before any feature
    # builder can consume them. Neither row enters any history if mismatched.
    profiles, verified = {}, {}
    for p in done:
        h = profile(raw.get((p.id, p.home_id)), advanced.get((p.id, p.home_id)),
                    p.away_id, p.scores[0])
        a = profile(raw.get((p.id, p.away_id)), advanced.get((p.id, p.away_id)),
                    p.home_id, p.scores[1])
        if h is not None and a is not None:
            profiles[p.id] = h, a
            verified[p.id, p.home_id] = advanced[p.id, p.home_id]
            verified[p.id, p.away_id] = advanced[p.id, p.away_id]

    history = defaultdict(lambda: deque(maxlen=10))
    j = 0
    for (g, x, b), (same, o, _, __) in zip(
        m.feature_rows(ordered, now, verified),
        opponent_rows(ordered, now, "basketball", verified), strict=True,
    ):
        if g is not same:
            raise ValueError("unmatched features")
        while j < len(done) and done[j].date + m.GUARD <= min(now, g.date):
            p = done[j]
            j += 1
            if p.id in profiles:
                h, a = profiles[p.id]
                history[p.season, p.home_id].append(np.r_[h, a])
                history[p.season, p.away_id].append(np.r_[a, h])
        hh, aa = history[g.season, g.home_id], history[g.season, g.away_id]
        if min(len(hh), len(aa)) < 5:
            continue
        h, a = np.array(hh), np.array(aa)
        hm, am = h.mean(axis=0), a.mean(axis=0)
        match = np.r_[
            hm[:8] - am[10:18], am[:8] - hm[10:18],
            (hm[:8] + am[10:18])/2, (am[:8] + hm[10:18])/2,
        ]
        cols, v = [0, 5, 6, 7, 8, 9, 18], [8, 9, 18]
        recent = np.r_[
            (h[-3:].mean(axis=0)-hm)[cols], (a[-3:].mean(axis=0)-am)[cols],
            h.std(axis=0)[v], a.std(axis=0)[v],
            (h[:, 8]-h[:, 18]).std(), (a[:, 8]-a[:, 18]).std(),
        ]
        extra = [*o, *match.tolist(), *recent.tolist()]
        if len(extra) != 71 or not all(math.isfinite(v) for v in extra):
            continue
        yield g, [*x, *extra], b


def candidate(now, season, wanted):
    years = range(max(2023, season-4), season+1)
    jobs = [(y, k) for y in years for k in ("schedule", "box")]

    def fetch(job):
        y, k = job
        return job, m.get((m.SCHEDULE_URL if k == "schedule" else m.TEAM_BOX_URL).format(season=y))

    with ThreadPoolExecutor(max_workers=8) as pool:
        files = dict(pool.map(fetch, jobs))
    games, advanced, raw = [], {}, {}
    for y in years:
        games.extend(timed_schedule(files[y, "schedule"], y))
        text = files[y, "box"]
        advanced.update(m.current_box_advanced(text))
        raw.update(raw_boxes(text))

    training, upcoming = [], []
    for row in packed(games, now, advanced, raw):
        g, _, _ = row
        if g.scores and g.date + m.GUARD <= now:
            training.append(row)
        elif g.season == season and g.id in wanted and g.scores is None and now < g.date:
            upcoming.append(row)
    if not upcoming:
        return {}
    if len(training) < 200:
        raise ValueError("insufficient matched training")
    return {
        g.id: (g, [m.scores(v)["home_margin"], m.scores(v)["total"]])
        for (g, _, _), v in zip(upcoming, m.predict(m.fit(training), upcoming), strict=True)
    }


def main():
    clock = lambda: datetime.now(timezone.utc)
    now = clock()
    season = now.year + (now.month >= 9)
    official = trial.read(ROOT / f"{season}.json").get("records", {})
    prior = trial.read(OUT)
    if prior and prior.get("model") != NAME:
        raise ValueError("existing sidecar has an unknown model version")
    saved = prior.get("records", {}) if prior.get("season") == season else {}
    wanted = captures(official, saved, now)
    if wanted:
        try:
            predictions = candidate(now, season, wanted)
            # Time is re-read after training, so a late completion cannot
            # backfill an otherwise valid lock. Incumbent evidence is immutable.
            preserve(official, saved, predictions, clock())
        except (OSError, ValueError, KeyError) as err:
            print("OMR challenger unavailable; no fallbacks:", type(err).__name__)
    result = {"model": NAME, "season": season, "records": saved,
              "markets": summarize(official, saved)}
    if result != prior:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        trial.write(OUT, result)
    print("OMR research only", result["markets"])


if __name__ == "__main__":
    main()
