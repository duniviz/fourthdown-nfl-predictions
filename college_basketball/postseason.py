"""March/April schedule supplement and display-only DraftKings scoreboard quotes."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
import json
import math
import re
from zoneinfo import ZoneInfo

CENTRAL=ZoneInfo("America/Chicago")
BASE="https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard"
REGULAR_DAYS=10
POSTSEASON_DAYS=45


def tournament_window(when):
    t=when.astimezone(CENTRAL)
    return t.month in (3,4) or (t.month==2 and t.day>=20)


def label_for(date, kind, label, tournament):
    if not tournament_window(date):
        return ""
    label=str(label or "").strip()[:140]
    if str(kind)=="3":
        return label or "Postseason"
    if str(tournament)=="6" and re.search(
            r"\btournament\b|\bchampionship\b|basketball crown|\bnit\b",label,re.I):
        return label
    return ""


def on_slate(g, now):
    return not g.scores and now<g.date<=now+timedelta(days=POSTSEASON_DAYS if g.postseason_label else REGULAR_DAYS)


def team_order(team):
    return (not team.isdecimal(), int(team) if team.isdecimal() else team)


def number(value, prefix=""):
    if value is None or isinstance(value,bool):
        return None
    token=str(value).strip()
    if prefix and token[:1].lower()==prefix:
        token=token[1:]
    if not prefix and token.upper() in ("PK","PICK"):
        return 0.
    try:
        v=float(token)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def espn_lines(comp,espn_home,espn_away,flip,seen):
    books=[o for o in comp.get("odds",[]) if str(o.get("provider",{}).get("id"))=="100"
           and o.get("provider",{}).get("name")=="DraftKings"]
    if len(books)!=1:return {}
    b=books[0]
    if [str(b.get(k+"TeamOdds",{}).get("team",{}).get("id")) for k in ("home","away")] != [espn_home,espn_away]:
        return {}
    def value(m,side,field,prefix=""):
        cell=b.get(m,{}).get(side,{}).get("close",{})
        v=cell.get(field)
        return 100. if m=="moneyline" and isinstance(v,str) and v.upper()=="EVEN" else number(v,prefix)
    out={}
    h,a=[value("pointSpread",side,"line") for side in ("home","away")]
    if h is not None and a==-h and abs(h)<=100:out["home_spread"]=a if flip else h
    h,a=[value("moneyline",side,"odds") for side in ("home","away")]
    if h is not None and a is not None and min(abs(h),abs(a))>=100:
        out.update(home_moneyline=a if flip else h,away_moneyline=h if flip else a)
    o,u=[value("total",side,"line",side[0]) for side in ("over","under")]
    if o is not None and u==o and 0<o<=350:out["total"]=o
    if out:out.update(source="DraftKings via ESPN",display_only=True,observed_at=seen.isoformat())
    return out


def supplement(primary, snapshots, season, now, Game, parse_date):
    """Use only exactly resolved ESPN events; known named teams and a confirmed tip."""
    teams={}
    existing={g.id:g for g in primary}
    by_teams={}
    for g in primary:
        for ident,name,conf in ((g.home_id,g.home,g.home_conference),(g.away_id,g.away,g.away_conference)):
            if ident and (ident not in teams or (conf and not teams[ident][1])):teams[ident]=(name,conf)
        by_teams.setdefault(frozenset((g.home_id,g.away_id)),[]).append(g)
    parsed={}; quoted={}; conflict=set()
    for observed,data in snapshots:
        for e in data.get("events",[]):
            games=e.get("competitions",[]); meta=e.get("season",{})
            if len(games)!=1 or str(meta.get("year"))!=str(season):continue
            c=games[0]; tip=parse_date(c.get("date")); ident=str(e.get("id",""))
            if not tip or parse_date(e.get("date"))!=tip or c.get("timeValid") is not True or not ident.isdecimal() or str(c.get("id"))!=ident:continue
            if not tournament_window(tip) or type(c.get("neutralSite")) is not bool:continue
            label=next((n.get("headline","") for n in c.get("notes",[]) if n.get("headline")),"")
            label=label_for(tip,meta.get("type"),label,c.get("type",{}).get("id"))
            if not label:continue
            if len(c.get("competitors",[]))!=2:continue
            teams_raw={x.get("homeAway"):x for x in c["competitors"]}
            if teams_raw.keys()!={"home","away"}:continue
            h,a=(str(teams_raw[k].get("team",{}).get("id","")) for k in ("home","away"))
            if h==a or not {h,a}<=teams.keys() or any(str(teams_raw[k].get("id"))!=i for k,i in (("home",h),("away",a))):continue
            status=c.get("status",{}).get("type",{}); state=status.get("state")
            scores=None
            if state=="post" and status.get("completed") is True and status.get("name") in ("STATUS_FINAL","STATUS_FINAL_OVERTIME"):
                pts=[number(teams_raw[k].get("score")) for k in ("home","away")]
                if any(v is None or not v.is_integer() or not 0<=v<=250 for v in pts) or pts[0]==pts[1] or tip>=now:continue
                scores=tuple(int(v) for v in pts)
            elif state!="pre" or status.get("name")!="STATUS_SCHEDULED":continue
            neutral=c["neutralSite"]; flip=neutral and team_order(a)<team_order(h)
            home,away=(a,h) if flip else (h,a)
            if scores and flip:scores=scores[::-1]
            prev=existing.get(ident)
            if prev and (prev.home_id,prev.away_id,prev.date,prev.neutral)!=(home,away,tip,neutral):
                continue
            if not prev and any(abs(tip-g.date)<=timedelta(hours=3) for g in by_teams.get(frozenset((h,a)),[])):
                continue
            row=(replace(prev,scores=prev.scores or scores,postseason_label=label) if prev else
                 Game(ident,season,tip,teams[home][0],teams[away][0],neutral,scores,
                      home,away,teams[home][1],teams[away][1],label))
            if ident in parsed and parsed[ident]!=row:
                conflict.add(ident)
                continue
            parsed[ident]=row
            if state=="pre" and observed<tip and not row.scores:
                odds=espn_lines(c,h,a,flip,observed)
                if odds and (ident not in quoted or quoted[ident]["observed_at"]<odds["observed_at"]):
                    quoted[ident]=odds
    existing.update((i,g) for i,g in parsed.items() if i not in conflict)
    return list(existing.values()),{i:v for i,v in quoted.items() if i not in conflict}


def load_snapshots(season,now,get,clock,full):
    """NCAA bracket plus nearby dates for ESPN's season-type-2 conference tournaments."""
    today=now.astimezone(CENTRAL).date()
    # For near-tip locks, also discover conference games missing from the daily CSV.
    params=[] if full else [f"groups=100&limit=150&dates={season}&seasontype=3"]
    # Published refreshes collect the rest of the week; watch checks only need today.
    params.extend("groups=50&limit=300&dates="+(today+timedelta(days=i)).strftime("%Y%m%d")
                  for i in (range(1,7) if full else (0,)))
    def request(param):
        try:
            payload=json.loads(get(BASE+"?"+param))
            if not isinstance(payload,dict) or not isinstance(payload.get("events"),list):
                raise ValueError("unexpected scoreboard")
            return clock(),payload
        except (OSError,ValueError) as exc:
            print(f"Basketball postseason schedule supplement unavailable ({type(exc).__name__})")
            return None
    with ThreadPoolExecutor(5) as pool:
        return [p for p in pool.map(request,params) if p]
