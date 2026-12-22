
"""Research-only FBS feature enrichment, never a production selector."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import csv, io
from college import project as f

RICH=tuple(f"{side}_{k}" for side in ("off","def")
           for k in ("plays_per_game","3d_per_game","pass_epa","rush_epa","rroe",
                     "1st_down_rush_rate","scoring_opp_rate_oe","pts_per_scoring_opp",
                     "starting_fp","early_success_rate","late_success_rate","pass_success_rate",
                     "rush_success_rate","3rd_down_pct","sec_per_play_mean","sec_per_play_median")
           if (side,k) not in (("off","pass_epa"),("off","rush_epa")))
FPI_KEYS=("fpi","epaoffense","epadefense","epaspecialteams",
          "offefficiency","defefficiency","stefficiency","totefficiency")
FPI_URL=("https://github.com/sportsdataverse/sportsdataverse-data/releases/download/"
         "cfb_fpi_weekly/cfb_fpi_weekly_{season}.csv")

def parse_rich(raw, games):
    lookup={g.id:g for g in games}
    out, dup={}, set()
    for row in csv.DictReader(io.StringIO(raw)):
        gid,tid=(str(row.get(k,"")).strip() for k in ("game_id","team_id"))
        g=lookup.get(gid); key=gid,tid
        if not g or tid not in (g.home_id,g.away_id):
            continue
        if f.stamp(row.get("start_date"))!=g.time or str(g.season)!=row.get("season"):
            continue
        if key in dup or key in out:
            out.pop(key,None); dup.add(key); continue
        out[key]=tuple(f.number(row.get(k)) for k in RICH)
    return out

def parse_fpi(raw, season):
    editions=defaultdict(dict); bad=set()
    for row in csv.DictReader(io.StringIO(raw)):
        if row.get("season")!=str(season) or row.get("snapshot_is_contemporaneous","").lower()!="true" or row.get("snapshot_out_of_sequence","").lower()!="false":
            continue
        tid=str(row.get("team_id","")).strip(); seen=f.stamp(row.get("last_updated"))
        try:
            asof=datetime.strptime(row["run_date_time_key"],"%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
        except (KeyError,TypeError,ValueError):
            continue
        if not tid.isdecimal() or not seen or row.get("season_type") not in ("2","3") or not str(row.get("week","")).isdecimal() or abs(seen-asof)>timedelta(days=3):
            continue
        key=(max(seen,asof),row.get("season_type"),row.get("week"))
        v=tuple(f.number(row.get(k)) for k in FPI_KEYS)
        if v[0] is None:
            continue
        if tid in editions[key]:
            bad.add(key)
        editions[key][tid]=v
    valid=[(key[0],teams) for key,teams in editions.items() if key not in bad]
    counts=defaultdict(int)
    for stamp,_ in valid: counts[stamp]+=1
    return sorted((v for v in valid if counts[v[0]]==1),key=lambda v:v[0])

def fpi_game(game, editions, cutoff):
    """Same-edition only; last known publication at least eight hours before forecast cutoff."""
    possible=[team for stamp,team in editions if stamp+timedelta(hours=8)<=min(cutoff,game.time)
              and min(cutoff,game.time)-stamp<timedelta(days=21)
              and game.home_id in team and game.away_id in team]
    if not possible:
        return None
    teams=possible[-1]
    return tuple(teams[game.home_id])+tuple(teams[game.away_id])

def mask(vals):
    return [n for v in vals for n in (0. if v is None else v,float(v is not None))]

def append_features(rows,rich,editions,now,use_fpi=False):
    for g,x,reg in rows:
        raw=[]
        for tid in (g.home_id,g.away_id):
            raw.extend(rich.get((g.id,tid),(None,)*len(RICH)))
        if use_fpi:
            raw.extend(fpi_game(g,editions.get(g.season,[]),now) or (None,)*(2*len(FPI_KEYS)))
        yield g,[*x,*mask(raw)],reg
