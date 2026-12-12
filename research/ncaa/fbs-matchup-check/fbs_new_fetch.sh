#!/usr/bin/env bash
# Public inputs only; no API key or paid subscription.
set -euo pipefail
dest=${1:-cache}
mkdir -p "$dest"
cd "$dest"
get(){
  local filename=$1 url=$2
  if [ ! -s "$filename" ]; then
    curl -fsSL --retry 2 --max-time 35 "$url" -o "$filename.tmp" &&
      mv "$filename.tmp" "$filename"
  fi
}
export -f get
seq 2001 2026 | xargs -P 8 -I @ bash -c 'get sch@ https://raw.githubusercontent.com/sportsdataverse/cfbfastR-data/main/schedules/csv/cfb_schedules_@.csv'
seq 2014 2026 | xargs -P 8 -I @ bash -c '
  root=https://github.com/sportsdataverse/sportsdataverse-data/releases/download
  get adv@ "$root/cfb_matchup_features/cfb_matchup_features_@.csv"
  get team@ "$root/espn_cfb_adv_team/adv_team_@.csv"
  get situational@ "$root/espn_cfb_adv_situational/adv_situational_@.csv"
  case @ in
    2026) get dr@ "$root/espn_cfb_drives/drives_@.csv";;
    *) get drgz@ "$root/espn_cfb_drives/drives_@.csv.gz";;
  esac
'
