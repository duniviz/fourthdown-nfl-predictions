"""Build display-only scoreline counts from completed 2016–25 NFLverse regular games."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path

if __name__ == "__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--games",type=Path,required=True)
    cli.add_argument("--output",type=Path,required=True)
    args=cli.parse_args()
    pairs=Counter()
    points=Counter()
    game_ids=set()
    for row in csv.DictReader(args.games.open(newline="")):
        if row["game_type"]!="REG" or not 2016<=int(row["season"])<=2025:
            continue
        try: scores=int(row["home_score"]),int(row["away_score"])
        except (TypeError,ValueError): continue
        game=row["game_id"]
        if min(scores)<0 or not game or game in game_ids:raise ValueError(f"Invalid or duplicate final: {game}")
        game_ids.add(game)
        pairs[tuple(sorted(scores))]+=1
        points.update(scores)
    if len(game_ids)<2500:raise ValueError("Incomplete 2016–25 regular season history")
    data={"games":len(game_ids),"source_sha256":hashlib.sha256(args.games.read_bytes()).hexdigest(),
          "points":dict(sorted(points.items())),"pairs":[[a,b,n] for (a,b),n in sorted(pairs.items())]}
    wrapper="""/* Generated from nflverse schedules, 2016–25 completed regular-season games. */
(function(root,factory){
  if(typeof module==='object'&&module.exports)module.exports=factory();
  else root.FDNFLScorelineCounts=factory();
})(typeof globalThis!=='undefined'?globalThis:this,function(){return DATA;});
"""
    args.output.write_text(wrapper.replace("DATA",json.dumps(data,separators=(",",":"))))
