"""Publish a separate verified NFL expanded-margin comparison, never live feeds."""
import argparse,collections,datetime as dt,json,re
from pathlib import Path
from research.nfl_game_context_shadow import EFFICIENCY,MIN_TRAIN,PROSPECTIVE_LEAD,UTC,num,stamp

MAX_AGE=dt.timedelta(hours=72)

def validated(preview, live, now, *, selection_lead=PROSPECTIVE_LEAD):
    """Only exact current-slate, pregame, rich receipts remain eligible."""
    if (preview.get("schema_version")!=1 or preview.get("status")!="verified_future_slate"
            or preview.get("model")!=EFFICIENCY or preview.get("minimum_lead_minutes")!=30
            or preview.get("target_season")!=live.get("season") or preview.get("target_week")!=live.get("week")
            or not re.fullmatch(r"[0-9a-f]{40}",str(preview.get("source_commit")))):
        return None
    generated=stamp(preview.get("generated_at_utc"));source=stamp(preview.get("source_forecast_at_utc"))
    latest=stamp(live.get("generated_at_utc"))
    if not generated or not source or not latest or not source<=latest<=now or not source<=generated<=now or now-source>MAX_AGE:
        return None
    byid=collections.defaultdict(list)
    for g in live.get("games",[]):byid[str(g.get("game_id"))].append(g)
    counts=collections.Counter(str(g.get("game_id")) for g in preview.get("games",[]))
    output=[]
    for g in preview.get("games",[]):
        gid=str(g.get("game_id"));matches=byid[gid]
        if len(matches)!=1 or counts[gid]!=1:continue
        current=matches[0]
        kickoff=stamp(g.get("kickoff_utc"));recorded=stamp(g.get("forecast_at_utc"))
        if (not kickoff or not recorded or kickoff!=stamp(current.get("kickoff_utc"))
                or not source<=recorded<=generated<=min(now,kickoff-PROSPECTIVE_LEAD)
                or now>kickoff-selection_lead
                or (g.get("home"),g.get("away"))!=(current.get("home"),current.get("away"))
                or not all(g.get(f) for f in ("game_id","home","away"))
                or num(g.get("projected_margin_home")) is None
                or (num(g.get("pbp_prior_coverage")) or 0)<.6
                or (num(g.get("training_rows")) or 0)<MIN_TRAIN
                or len(g.get("latest_pbp_game_ids",[]))!=2 or not all(g["latest_pbp_game_ids"])):
            continue
        output.append(g)
    if not output:return None
    return dict(preview,games=output)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview",type=Path,required=True)
    args=parser.parse_args()
    if not args.preview.is_file():
        print("No verified preview artifact; existing sidecar is left unchanged.");return
    live=json.loads(Path("data/live-v2.json").read_text())
    preview=json.loads(args.preview.read_text())
    result=validated(preview,live,dt.datetime.now(UTC))
    if not result:
        print("Expanded ML preview rejected for current slate; previous sidecar remains unchanged.");return
    target=Path("data/nfl-expanded-ml-margin.json")
    if target.is_file():
        previous=json.loads(target.read_text())
        old_time=stamp(previous.get("generated_at_utc"));new_time=stamp(result.get("generated_at_utc"))
        if (previous.get("target_season"),previous.get("target_week"))==(result["target_season"],result["target_week"]) and old_time and new_time<=old_time:
            print("Existing sidecar is at least as recent; refusing stale overwrite.");return
    target.write_text(json.dumps(result,separators=(",",":"))+"\n")
    print("Published separate expanded margin preview:",len(result["games"]),"games")

if __name__=="__main__":main()
