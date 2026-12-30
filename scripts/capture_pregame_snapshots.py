#!/usr/bin/env python3
"""Persist latest strictly pre-kickoff player projections and verified DK quotes.
Uses only published source timestamps; never backfills post-kickoff estimates.
"""
import json, pathlib, datetime, urllib.request, sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from live.dk_identity import QuoteIndex, market as canonical_market, finite
from live.game_pregame_observations import committed_cards, dt
from live.td_receipts import capture as capture_td_receipts
from tools.count_prop_lineage import COUNT_MARKETS, count_row_hash
from tools.weekly_card_comparison import verified_count_card
from tools.yard_prop_lineage import YARD_MARKETS,identity as yard_identity,newest as newest_yard
from tools.weather_adjustment_template import scenario, adjusted_projection
from tools.player_simulation_median_review import evidence as simulation_research_evidence
ROOT=pathlib.Path(__file__).resolve().parents[1]
DATA=ROOT/"data"
def read(name):
 path=DATA/name
 return json.loads(path.read_text()) if path.exists() else {}

def capture(existing,projections,quotes,games,now,weather_feed=None,count_batches=()):
 records={tuple(str(r.get(k,"")) for k in ("game_id","player_id","market")):r for r in existing}
 index=QuoteIndex(quotes,now)
 from collections import defaultdict
 from live.dk_identity import canonical_player, team as team_code
 by_player=defaultdict(list)
 for batch in count_batches:
  by_player[(str(batch.get('game_id')),str(batch.get('player_id')),str(batch.get('market')))].append(batch)
 names=defaultdict(set)
 for item in projections:
  k=(canonical_player(item.get("player")),canonical_market(item.get("market_key")),frozenset((team_code(item.get("team")),team_code(item.get("opponent")))),str(item.get("game_id")))
  names[k].add(str(item.get("player_id")))
 legacy={}
 for q in quotes:
  stamp=dt(q.get("observed_at_utc") or q.get("captured_at") or q.get("updated_at_utc") or q.get("timestamp"))
  if stamp and q.get("player_id") and q.get("game_id") and q.get("bookmaker","draftkings")=="draftkings":
   legacy.setdefault((str(q["game_id"]),str(q["player_id"]),canonical_market(q.get("market_key") or q.get("market"))),[]).append((stamp,q))
 for p in projections:
  team=p.get("team","");opp=p.get("opponent","")
  kickoff=games.get(p.get("game_id")) or games.get((team,opp))
  generated=dt(p.get("generated_at_utc"))
  if not kickoff or not generated or generated>=kickoff or now>=kickoff or generated>now:continue
  market=p.get("market_key") or p.get("market")
  if not p.get("game_id") or not p.get("player_id") or not market:continue
  projection=finite(p.get("projection"))
  if projection is None:continue
  name_key=(canonical_player(p.get("player")),canonical_market(market),frozenset((team_code(team),team_code(opp))),str(p.get("game_id")))
  found=index.find(p,kickoff) if len(names[name_key])==1 else None
  matching=[(t,q) for t,q in legacy.get((str(p["game_id"]),str(p["player_id"]),canonical_market(market)),[])
            if t<=now and t<kickoff and finite(q.get("line",q.get("dk_line"))) is not None]
  if found:matching.append(found[:2])
  matching.sort(key=lambda x:x[0],reverse=True)
  quote=matching[0][1] if matching else {}
  line=finite(quote.get("line",quote.get("dk_line")))
  key=(str(p["game_id"]),str(p["player_id"]),str(market))
  wx=None
  if weather_feed:
   game_weather=weather_feed.get('games',{}).get(str(p['game_id']),{})
   weather_time=dt(weather_feed.get('generated_at_utc'))
   if (game_weather.get('status')=='forecast' and weather_time and weather_time<=now and weather_time<kickoff):
    try:
     import re
     wind=re.search(r'\d+(?:\.\d+)?',str(game_weather.get('wind_speed','')))
     temp=float(game_weather['temperature_f'])
     chance=float(game_weather['precipitation_probability'])
     conditions=str(game_weather.get('conditions','')).lower()
     heavy=chance>=60 and any(x in conditions for x in ('rain','snow','sleet','storm','shower'))
     wx=scenario(float(wind.group()) if wind else None,temp,heavy,'outdoor')
    except (TypeError,ValueError,KeyError,AttributeError):pass
  weather_projection=adjusted_projection(str(market),projection,wx) if wx else None
  digest=p.get("count_source_sha256")
  yard_digest=yard_identity(p,p.get("generated_at_utc")) if market in YARD_MARKETS and finite((p.get("player_ml_shadow") or {}).get("candidate")) is not None else None
  yard_current=(p.get("player_ml_shadow") or {}).get("candidate") if yard_digest else None
  score_context=p.get("team_scoring_context")
  rush_context=p.get("regular_rush_drive_context")
  previous=records.get(key)
  # Never regress a captured projection, even when the feed is stale.
  if previous:
   prev_time=dt(previous.get("captured_at"))
   prev_dk_time=dt(previous.get("dk_captured_at"))
   next_dk_time=matching[0][0] if matching else None
   provider_update=quote.get("last_update") if quote else None
   # Keep latest pregame projection and DK line independently.
   if prev_time and prev_time>=generated:
    projection=previous.get("projection")
    generated=prev_time
    digest=previous.get("count_source_sha256")
    # Same published generation can supply new provenance; never reuse a later source.
    if prev_time>dt(p.get("generated_at_utc")):
     yard_digest=previous.get("yard_source_sha256");yard_current=previous.get("yard_ml_current")
    score_context=previous.get("team_scoring_context")
    rush_context=previous.get("regular_rush_drive_context")
   if prev_dk_time and (not next_dk_time or prev_dk_time>=next_dk_time):
    line=previous.get("dk_line")
    next_dk_time=prev_dk_time
    provider_update=previous.get("dk_provider_updated_at_utc")
   dk_time=next_dk_time.isoformat() if next_dk_time else None
  else:
   dk_time=matching[0][0].isoformat() if matching else None
   provider_update=quote.get("last_update") if quote else None
  # Preserve the weather value from the most recent immutable pregame capture.
  if previous and prev_time and prev_time>=dt(p.get('generated_at_utc')):
   weather_projection=previous.get('weather_projection')
   wx=None
  records[key]={"game_id":p["game_id"],"player_id":p["player_id"],"player":p.get("player"),
    "team":team,"opponent":opp,"market":market,"projection":projection,"dk_line":line,
    "captured_at":generated.isoformat(),"dk_captured_at":dk_time,
    "dk_provider_updated_at_utc":provider_update,
    "weather_projection":weather_projection,
    "weather_version":"weather-template-v1" if weather_projection is not None else None,
    "kickoff":kickoff.isoformat(),"saved_at_utc":now.isoformat()}
  if (isinstance(score_context,dict) and score_context.get("version")=="team-score-link-v1"
      and score_context.get("adjusted_projection")==projection
      and dt(score_context.get("kickoff_utc"))==kickoff
      and dt(score_context.get("source_forecast_at_utc")) and dt(score_context["source_forecast_at_utc"])<=generated):
   records[key]["team_scoring_context"]=score_context
  if (isinstance(rush_context,dict) and rush_context.get("version")=="rushing-drive-context-v1"
      and rush_context.get("adjusted_projection")==projection
      and rush_context.get("game_id")==key[0] and rush_context.get("player_id")==key[1]
      and dt(rush_context.get("kickoff_utc"))==kickoff
      and dt(rush_context.get("source_forecast_at_utc"))==generated
      and dt(rush_context.get("checked_at_utc")) and generated<=dt(rush_context["checked_at_utc"])<=now<kickoff):
   records[key]["regular_rush_drive_context"]=rush_context
  if previous and previous.get("simulation_research_evidence"):
   proof=previous["simulation_research_evidence"]
   if all(proof.get(f)==records[key].get(f) for f in ("captured_at","dk_captured_at","dk_provider_updated_at_utc","dk_line","projection","kickoff")):
    records[key]["simulation_research_evidence"]=proof
  if yard_digest:
   row=records[key];row["yard_source_sha256"]=yard_digest;row["yard_ml_current"]=yard_current
   candidates=by_player[(key[0],key[1],YARD_MARKETS[market])]+([previous["yard_ml_card_evidence"]] if previous and previous.get("yard_ml_card_evidence") else [])
   proof=newest_yard(row,candidates)
   if proof:row["yard_ml_card_evidence"]=proof
  if digest:
   row=records[key]
   row['count_source_sha256']=digest
   evidence=verified_count_card(row, by_player[key]+([previous['count_ml_card_evidence']]
                             if previous and previous.get('count_ml_card_evidence') else []))
   if evidence:
    row['count_ml_card_evidence']=evidence
 return sorted(records.values(),key=lambda r:(str(r["game_id"]),str(r["player_id"]),str(r["market"])))
STATS = {"player_rec_yds":"receiving_yards","player_rush_yds":"rushing_yards","player_pass_yds":"passing_yards",
         "player_pass_attempts":"attempts","player_pass_completions":"completions","player_rush_attempts":"carries",
         "player_receptions":"receptions"}
LABELS = {"completions":"Pass completions","attempts":"Pass attempts","carries":"Rush attempts","receptions":"Receptions",
          "passing_yards":"Passing yards","rushing_yards":"Rushing yards","receiving_yards":"Receiving yards"}

def collect(data, now, game_ids=None):
 global DATA
 DATA=data
 game_rows={g["game_id"]:g for g in read("live-v2.json").get("games",[])
            if game_ids is None or g["game_id"] in game_ids}
 schedule={gid:dt(g.get("kickoff_utc")) for gid,g in game_rows.items()}
 if not schedule:raise ValueError("No scheduled games to capture")
 sources={}
 for filename in ("player-research.json","count-projections.json"):
  feed=read(filename)
  for p in feed.get("players",[]):
   mk=canonical_market(p.get("market_key"))
   if mk not in STATS or not p.get("player_id"):continue
   key=(p.get("game_id"),p["player_id"],mk)
   lineage={"count_source_sha256":count_row_hash(p)} if filename=="count-projections.json" and mk in COUNT_MARKETS else {}
   sources[key]={**p,**lineage,"market_key":mk,"stat_key":STATS[mk],"market":LABELS[STATS[mk]],"generated_at_utc":feed.get("generated_at_utc")}
 odds=read("dk-odds.json")
 quotes=odds.get("rows",[]) if odds.get("bookmaker")=="draftkings" else []
 snapshots=read("pregame-snapshots.json")
 old=snapshots.get("records",[])
 rows=capture(old,sources.values(),quotes,schedule,now,read("weather.json"), committed_cards(player_cards=True))
 if read("simulations.json").get("player_forecast_generated_at_utc"):
  simulation_research_evidence(rows,read("simulations.json"),read("player-research.json"),read("count-projections.json"),read("ml-card-rotation.json"),now,read("live-v2.json"))
 if len(rows)<len(old):raise ValueError("Refusing to discard frozen records")
 td_old=snapshots.get("td_research_receipts",[])
 td_rows=capture_td_receipts(td_old,read("player-research.json"),odds,game_rows,now)
 if rows!=old or td_rows!=td_old:
  payload={**snapshots,"schema_version":2,"records":rows}
  if td_rows or "td_research_receipts" in snapshots:payload["td_research_receipts"]=td_rows
  (data/"pregame-snapshots.json").write_text(json.dumps(payload,indent=2)+"\n")
 print(f"TD research receipts: {len(td_rows)}")
 history=read("player-history.json")
 old_players=history.get("players",[])
 def compact_record(source):
  row={
   "game_id":source.get("game_id"),
   "player_id":source.get("player_id"),
   "player":source.get("player"),
   "team":source.get("team"),
   "opponent":source.get("opponent"),
   "market":source.get("market"),
   "stat_key":source.get("stat_key"),
   "projection":source.get("projection"),
   "dk_line":source.get("dk_line"),
   "recommended_side":source.get("recommended_side"),
   "kickoff_utc":source.get("kickoff_utc") or source.get("kickoff"),
   "forecast_captured_at_utc":source.get("forecast_captured_at_utc") or source.get("captured_at"),
   "dk_quote_time":source.get("dk_quote_time") or source.get("dk_captured_at"),
   "dk_provider_updated_at_utc":source.get("dk_provider_updated_at_utc"),
   "saved_at_utc":source.get("saved_at_utc"),
  }
  for field in ("player_ml_shadow","qb_replacement_trial","team_scoring_context","regular_rush_drive_context"):
   if isinstance(source.get(field),dict):row[field]=source[field]
  return row
 def record_key(source):
  values=(source.get("game_id"),source.get("player_id"),source.get("stat_key"))
  return tuple(str(value or "") for value in values)
 def record_order(source):
  fields=("saved_at_utc","forecast_captured_at_utc","dk_quote_time")
  return tuple(dt(source.get(field)).timestamp() if dt(source.get(field)) else float("-inf")
               for field in fields)
 def material_values(source):
  return tuple(json.dumps(source.get(field),sort_keys=True,separators=(",",":"))
               for field in ("projection","dk_line","recommended_side","player_ml_shadow","qb_replacement_trial","team_scoring_context","regular_rush_drive_context"))
 latest={}
 for previous in old_players:
  if not isinstance(previous,dict):continue
  compact=compact_record(previous)
  identity=record_key(compact)
  if not all(identity) or compact.get("projection") is None:continue
  if identity not in latest or record_order(compact)>record_order(latest[identity]):
   latest[identity]=compact
 updated=0
 for row in rows:
  p=sources.get((row.get("game_id"),row.get("player_id"),row.get("market")))
  if not p:continue
  identity=(str(row.get("game_id") or ""),str(p.get("player_id") or ""),str(p.get("stat_key") or ""))
  if not all(identity) or schedule.get(identity[0])!=dt(row.get("kickoff")):continue
  if not now<dt(row.get("kickoff")) or dt(row.get("captured_at"))!=dt(p.get("generated_at_utc")):continue
  line=row.get("dk_line")
  side=None if line is None else ("OVER" if row["projection"]>line else "UNDER" if row["projection"]<line else "NO_PICK")
  candidate={
   "game_id":identity[0],"player_id":p["player_id"],"player":p.get("player"),
   "team":p.get("team"),"opponent":p.get("opponent"),"market":p.get("market"),
   "stat_key":identity[2],"projection":row.get("projection"),"dk_line":line,
   "recommended_side":side,"kickoff_utc":row.get("kickoff"),
   "forecast_captured_at_utc":row.get("captured_at"),"dk_quote_time":row.get("dk_captured_at"),
   "dk_provider_updated_at_utc":row.get("dk_provider_updated_at_utc"),
   "saved_at_utc":now.isoformat(),
  }
  for field in ("player_ml_shadow","qb_replacement_trial"):
   if isinstance(p.get(field),dict):candidate[field]=p[field]
  if isinstance(row.get("team_scoring_context"),dict):candidate["team_scoring_context"]=row["team_scoring_context"]
  if isinstance(row.get("regular_rush_drive_context"),dict):candidate["regular_rush_drive_context"]=row["regular_rush_drive_context"]
  previous=latest.get(identity)
  if previous:
   cutoff=dt(candidate["kickoff_utc"])-datetime.timedelta(minutes=15)
   previous_saved=dt(previous.get("saved_at_utc"))
   final_lock_refresh=bool(cutoff and now>=cutoff and (not previous_saved or previous_saved<cutoff))
   values_changed=material_values(candidate)!=material_values(previous)
   if record_order(candidate)<record_order(previous) or (not values_changed and not final_lock_refresh):
    continue
  latest[identity]=candidate
  updated+=1
 players=sorted(latest.values(),key=lambda item:(str(item.get("game_id")),str(item.get("player_id")),str(item.get("stat_key"))))
 if players!=old_players:
  (data/"player-history.json").write_text(json.dumps({**history,"players":players},indent=2)+"\n")
 print(f"Frozen player records: {len(rows)}, changed or finalized records: {updated}")
 return rows

def main():
 collect(DATA,datetime.datetime.now(datetime.timezone.utc))
if __name__=="__main__":main()

