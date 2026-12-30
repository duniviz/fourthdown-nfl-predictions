"""Bounded weekly feedback learned only from recent exact pregame ML score errors."""
import math
def calculate(pairs,target,base):
    # pairs: (game_id, original selected ML total, verified actual total)
    recent=[];seen=set()
    for gid,ml,actual in pairs:
        if gid in seen:return None
        seen.add(gid)
        try:year,week=map(int,gid.split("_")[:2])
        except (TypeError,ValueError):return None
        age=(target[0]-year)*18+target[1]-week-1
        if not all(type(v) in (int,float) and math.isfinite(v) and 0<=v<=200 for v in (ml,actual)):return None
        if 0<=age<6:recent.append((.85**age,actual-ml))
    if len(recent)<8:return None
    delta=max(-4,min(4,sum(w*e for w,e in recent)/(sum(w for w,e in recent)+12)))
    return round(round(base,2)+round(delta,2),2)
