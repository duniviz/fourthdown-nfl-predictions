"""Select the approved richer model in the existing NFL ML card only.

The independently refreshed PBP receipt is optional: the incumbent remains
available if coverage/identity/timing or the paired total cannot be verified.
No Regular forecasts, props, total candidates, or official locks are written.
"""
import collections
import datetime as dt
import json
import math
import re
from pathlib import Path
from research.nfl_game_context_shadow import EFFICIENCY, MIN_TRAIN, UTC, stamp
from research.publish_nfl_expanded_preview import validated

MARKET = "game_margin_home"
TOTAL = "game_total"
REASON = "approved_expanded_margin"


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def valid_selection(row):
    """Validate the archived expanded selection independently of the mutable sidecar."""
    proof = row.get("expanded_margin_source") or {}
    sel = row.get("selected") or {}
    value = (row.get("predictions") or {}).get(EFFICIENCY)
    source, recorded, generated, batch, kick, forecast = (
        stamp(x) for x in (proof.get("source_forecast_at_utc"), proof.get("forecast_at_utc"),
            proof.get("generated_at_utc"), row.get("generated_at_utc"), row.get("kickoff_utc"),
            row.get("source_forecast_at_utc")))
    return (row.get("player_id") == "GAME" and row.get("market") == MARKET
            and sel.get("model") == EFFICIENCY and sel.get("reason") == REASON
            and type(sel.get("samples")) is int and sel["samples"] >= MIN_TRAIN
            and sel["samples"] == proof.get("training_rows")
            and re.fullmatch(r"[0-9a-f]{40}", str(proof.get("source_commit"))) is not None
            and all((source, recorded, generated, batch, kick, forecast))
            and source <= recorded <= generated <= min(batch, kick - dt.timedelta(minutes=30))
            and batch <= kick - dt.timedelta(minutes=15)
            and source <= forecast <= batch and batch-source <= dt.timedelta(hours=72)
            and proof.get("game_id") == row.get("game_id")
            and stamp(proof.get("kickoff_utc")) == kick
            and number(value) and value == proof.get("projected_margin_home")
            and number(proof.get("pbp_prior_coverage")) and .6 <= proof["pbp_prior_coverage"] <= 1
            and len(proof.get("latest_pbp_game_ids") or []) == 2 and all(proof["latest_pbp_game_ids"]))


def apply(candidates, live, preview, locked, now):
    """Return candidates with only eligible existing margin rows changed."""
    if not preview or not isinstance(locked, list):
        return candidates
    eligible = validated(preview, live, now, selection_lead=dt.timedelta(minutes=15))
    if not eligible:
        return candidates
    by_id = {r["game_id"]: r for r in eligible["games"]}
    blocked = {str(r.get("game_id")) for r in locked if isinstance(r, dict)}
    groups = collections.defaultdict(list)
    for row in candidates:
        if row.get("player_id") == "GAME":
            groups[row.get("game_id"), row.get("market")].append(row)
    out = []
    for row in candidates:
        gid = row.get("game_id")
        proof = by_id.get(gid)
        totals = groups[gid, TOTAL]
        if (row.get("player_id") != "GAME" or row.get("market") != MARKET or not proof or gid in blocked
                or (row.get("selected") or {}).get("selection_reason")=="verified-season-baseline-v1"
                or len(groups[gid, MARKET]) != 1 or len(totals) != 1
                or stamp(row.get("kickoff_utc")) != stamp(proof["kickoff_utc"])
                or stamp(row.get("source_forecast_at_utc")) != stamp(live["generated_at_utc"])):
            out.append(row)
            continue
        total_row = totals[0]
        choice = (total_row.get("selected") or {}).get("model", "current")
        total = (total_row.get("predictions") or {}).get(choice)
        margin = proof["projected_margin_home"]
        if (stamp(total_row.get("source_forecast_at_utc")) != stamp(live["generated_at_utc"])
                or stamp(total_row.get("kickoff_utc")) != stamp(proof["kickoff_utc"])
                or not number(total) or not number(margin) or total <= 0 or abs(margin) > total):
            out.append(row)
            continue
        updated = {**row, "generated_at_utc": now.isoformat(),
                   "predictions": {**row["predictions"], EFFICIENCY: margin},
                   "prior_selected": row.get("prior_selected", row.get("selected")),
                   "selected": {"model": EFFICIENCY, "reason": REASON, "samples": proof["training_rows"]},
                   "expanded_margin_source": {**proof, **{k: eligible[k] for k in
                        ("source_commit", "source_forecast_at_utc", "generated_at_utc")}}}
        if valid_selection(updated):
            out.append(updated)
        else:
            out.append(row)
    return out


def publish_existing(root=Path("data"), now=None):
    """Publish matching existing rotation and archives in the sidecar commit.

    Refuse mismatched feeds and keep all previous versions, so the exact card
    is recoverable by the normal pregame receipt grader.
    """
    now = now or dt.datetime.now(UTC)
    def read(name):
        return json.loads((root / name).read_text())
    live, rotation = read("live-v2.json"), read("ml-card-rotation.json")
    if (rotation.get("season"), rotation.get("week"), rotation.get("forecast_generated_at_utc")) != (
            live.get("season"), live.get("week"), live.get("generated_at_utc")):
        return 0
    preview = read("nfl-expanded-ml-margin.json")
    locks = read("game-official-pregame-locks.json").get("records")
    batch, history = read("ml-card-batches.json"), read("ml-card-batch-history.json")
    rows = rotation.get("candidates", [])
    updated = apply(rows, live, preview, locks, now)
    changes = [(old, new) for old, new in zip(rows, updated) if old != new]
    if not changes:
        return 0
    def key(r):
        return r.get("game_id"), r.get("player_id"), r.get("market")
    mapping = {key(old): (old, new) for old, new in changes}
    # Never overwrite a batch if it differs from the current published card.
    by_key = collections.defaultdict(list)
    for r in batch["rows"]:
        by_key[key(r)].append(r)
    if any(by_key[k] != [old] for k, (old, _) in mapping.items()):
        return 0
    batch["rows"] = [mapping[key(r)][1] if key(r) in mapping else r for r in batch["rows"]]
    rotation["candidates"] = updated
    rotation["generated_at_utc"] = now.isoformat()
    for old, new in changes:
        for r in (old, new):
            if r not in history["rows"]:
                history["rows"].append(r)
    for name, obj in (("ml-card-rotation.json", rotation), ("ml-card-batches.json", batch),
                      ("ml-card-batch-history.json", history)):
        path = root/name
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(obj, indent=2)+"\n")
        tmp.replace(path)
    return len(changes)


if __name__ == "__main__":
    print("Selected expanded margins for", publish_existing(), "existing NFL ML cards")
