"""Build the optional college logo index from saved ESPN team directory responses.

Download /apis/site/v2/sports/football/college-football/teams?limit=1000 and
/apis/site/v2/sports/basketball/mens-college-basketball/teams?limit=1000 from
site.api.espn.com. Pass both JSON files to this script and send stdout to
assets/fd-college-logo-index.js. Unmatched names never get a guessed logo.
"""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re


def build(paths):
    names = defaultdict(set)
    has_logo = set()
    colors = defaultdict(set)
    for path in paths:
        payload = json.loads(path.read_text())
        for sport in payload["sports"]:
            for league in sport["leagues"]:
                for record in league["teams"]:
                    team = record["team"]
                    team_id = team.get("id", "")
                    if not isinstance(team_id, str) or not re.fullmatch(r"[1-9][0-9]{0,6}", team_id):
                        continue
                    official = f"https://a.espncdn.com/i/teamlogos/ncaa/500-dark/{team_id}.png"
                    if any(logo.get("href") == official for logo in team.get("logos", [])):
                        has_logo.add(team_id)
                        primary = team.get("color") or ""
                        alternate = team.get("alternateColor") or ""
                        # Nearly black primary colors need the school's alternate on a dark card.
                        color = alternate if re.fullmatch(r"0[0-9a-fA-F]0[0-9a-fA-F]0[0-9a-fA-F]", primary) else primary
                        if re.fullmatch(r"[0-9a-fA-F]{6}", color):
                            colors[team_id].add("#" + color.lower())
                    for field in ("location", "shortDisplayName", "displayName"):
                        name = team.get(field)
                        if name:
                            names[name].add(team_id)
    logo_ids = {name: int(team_id) for name, ids in names.items()
                if len(ids) == 1 and (team_id := next(iter(ids))) in has_logo}
    return logo_ids, {int(team_id): next(iter(values)) for team_id, values in colors.items()
                      if len(values) == 1}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directories", nargs="+", type=Path)
    data, colors = build(parser.parse_args().directories)
    print('"use strict";\n// Generated from ESPN team directory snapshots. See tools/build_college_logo_index.py.')
    print("globalThis.FDCollegeLogoIds = Object.freeze("
          + json.dumps(data, ensure_ascii=True, sort_keys=True, indent=2) + ");")
    print("globalThis.FDCollegeTeamColors = Object.freeze(" + json.dumps(colors, sort_keys=True, separators=(",", ":")) + ");")
