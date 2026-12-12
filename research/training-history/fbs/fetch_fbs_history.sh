#!/usr/bin/env bash
set -euo pipefail
dest=${1:-cache}
mkdir -p "$dest"
cd "$dest"
get() {
  local target=$1 url=$2
  if [ ! -s "$target" ]; then
    curl -fsSL --retry 2 --max-time 35 "$url" -o "$target.tmp" && mv "$target.tmp" "$target"
  fi
}
export -f get
seq 2001 2026 | xargs -P8 -I@ bash -c 'get sch@ https://raw.githubusercontent.com/sportsdataverse/cfbfastR-data/main/schedules/csv/cfb_schedules_@.csv'
seq 2014 2026 | xargs -P8 -I@ bash -c '
  root=https://github.com/sportsdataverse/sportsdataverse-data/releases/download
  get adv@ "$root/cfb_matchup_features/cfb_matchup_features_@.csv"
  url="$root/espn_cfb_drives/drives_@.csv"
  case @ in 2026) get dr@ "$url";; *) get drgz@ "$url.gz";; esac
'
