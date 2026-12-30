"""Bind future yardage ML batches to the exact pregame producer generation."""
import hashlib,json,re
from tools.weekly_card_comparison import stamp,batch_value,number
YARD_MARKETS={"player_pass_yds":"passing_yards","player_rush_yds":"rushing_yards","player_rec_yds":"receiving_yards"}
def identity(p,forecast_at):
    return hashlib.sha256(json.dumps({**{k:p.get(k) for k in ("game_id","player_id","team","opponent","stat_key")},
         "current":(p.get("player_ml_shadow") or {}).get("candidate"),"forecast_at":forecast_at},sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def yard_pair(row,batch):
    if not isinstance(batch,dict) or row.get("market") not in YARD_MARKETS:return None
    if batch.get("game_id")!=row.get("game_id") or batch.get("player_id")!=row.get("player_id") or batch.get("market")!=YARD_MARKETS[row["market"]]:return None
    digest=row.get("yard_source_sha256");source=stamp(batch.get("source_forecast_at_utc"));fore=stamp(row.get("captured_at"));saved=stamp(row.get("saved_at_utc"));kick=stamp(row.get("kickoff"))
    if (not re.fullmatch(r"[0-9a-f]{64}",str(digest)) or batch.get("yard_source_sha256")!=digest
        or not re.fullmatch(r"[0-9a-f]{40}",str(batch.get("source_commit"))) or not stamp(batch.get("published_at_utc"))
        or not all((source,fore,saved,kick)) or source!=fore or not fore<=saved<kick or stamp(batch.get("kickoff_utc"))!=kick):return None
    incumbent=number(row.get("yard_ml_current"))
    return batch_value(batch,incumbent,fore,saved,kick) if incumbent is not None else None
def newest(row,candidates):
    good=[b for b in candidates if yard_pair(row,b)]
    if not good:return None
    last=max(stamp(b["generated_at_utc"]) for b in good)
    matches=[b for b in good if stamp(b["generated_at_utc"])==last]
    return matches[0] if len({json.dumps([b["predictions"],b.get("selected")],sort_keys=True) for b in matches})==1 else None
