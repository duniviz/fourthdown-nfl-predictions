"""Prior-week archive-size tests for NFL deployable yardage calibration."""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import json
from pathlib import Path
import sys
from types import SimpleNamespace

# The adapter supplies recorded CSV weekly stats to the existing backtester.
sys.modules.setdefault("nflreadpy", SimpleNamespace())
from live import backtest_players as backtest
from tools.train_deployable_player_ml import train, MARKETS, eligible_training_rows

WINDOWS = ("all-1999", "current-2016", "last-10", "last-5")


def start(window, season):
    return {"all-1999":1999, "current-2016":2016, "last-10":season-10,
            "last-5":season-5}[window]


def read_csv(path):
    with (gzip.open if path.suffix==".gz" else open)(path, "rt", newline="") as fd:
        return list(csv.DictReader(fd))


def older_rows(source):
    schedules = read_csv(source/"games.csv")
    finals = {x["game_id"] for x in schedules if x["game_type"]=="REG"
              and x["home_score"] and x["away_score"]}
    class Source:
        def load_player_stats(self, years, summary_level):
            if len(years)!=1 or summary_level!="week":
                raise ValueError("Expected one weekly season")
            y=years[0]
            raw=read_csv(source/f"stats_player_week_{y}.csv")
            rows=[r for r in raw if r["game_id"] in finals and r["season"]==str(y)]
            if not rows:
                raise ValueError(f"No completed player-game rows for {y}")
            return SimpleNamespace(to_dicts=lambda: rows)
    backtest.nfl=Source()
    return backtest.backtest(range(1999,2016))


def evaluate(rows):
    keyed=Counter((int(r["season"]),int(r["week"]),r["player_id"],r["market"]) for r in rows)
    clean=[r for r in rows if r["player_id"] and r["market"] in MARKETS and
           keyed[int(r["season"]),int(r["week"]),r["player_id"],r["market"]]==1]
    by_week=defaultdict(list)
    for r in clean:
        key=int(r["season"]), int(r["week"])
        if key[0]>=2022:
            by_week[key].append(r)
    sums=defaultdict(lambda:[0,0.,0])
    for (year,week), targets in sorted(by_week.items()):
        prior=eligible_training_rows(clean,year,week)
        assert all((int(r["season"]),int(r["week"]))<(year,week) for r in prior)
        fits={w:train([r for r in prior if int(r["season"])>=start(w,year)]) for w in WINDOWS}
        for row in targets:
            m=row["market"]
            if any(m not in fits[w] for w in WINDOWS):
                continue
            for w in WINDOWS:
                f=fits[w][m]
                assert (f["trained_season"],f["trained_week"])<(year,week)
                c0,c1=f["coefficients"]
                base=float(row["new"])
                p=max(0.,f["intercept"]+c0*base+c1*week)
                p=min(base*1.25,max(base*.75,p))
                t=sums[year,m,w]; t[0]+=1
                t[1]+=abs(p-float(row["actual"])); t[2]=max(t[2],f["training_rows"])
    data={}
    for (year,m,w),(n,total,train_rows) in sorted(sums.items()):
        data.setdefault(str(year),{}).setdefault(m,{})[w]={
            "n":n, "mae":round(total/n,6), "max_prior_training_rows":train_rows}
    return data


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input",type=Path,required=True)
    p.add_argument("--recent",type=Path,default=Path("data/ml-card-training.csv.gz"))
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    cache=a.input/"prior-only-1999-2015.json"
    if cache.exists():
        older=json.loads(cache.read_text())
    else:
        older=older_rows(a.input)
        cache.write_text(json.dumps(older))
    full=older+read_csv(a.recent)
    if not all(any(int(r["season"])==y for r in full) for y in range(1999,2027)):
        raise ValueError("Incomplete seasons")
    result={"mode":"research only; no DraftKings props grading", "holdouts":evaluate(full)}
    a.output.write_text(json.dumps(result,indent=2)+"\n")
