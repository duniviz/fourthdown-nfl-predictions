"""Read-only, season-forward weight variations for the existing FBS regular formula."""
from datetime import datetime,timezone
from pathlib import Path
from collections import defaultdict,deque
from itertools import product
import numpy as np
from college.project import load_games,features,FINAL_GUARD,DEFAULT_POINTS

NOW=datetime(2026,12,14,21,37,tzinfo=timezone.utc)
G=sorted([g for s in range(2019,2027) for g in load_games(Path(f'{s}.csv').read_text(),s)],key=lambda g:(g.time,g.id))
assert len({g.id for g in G})==len(G)
F=[g for g in G if g.scores and g.time+FINAL_GUARD<=NOW]
T=[g for g in F if g.season>=2022]
I={g.id:i for i,g in enumerate(T)}
season=np.array([g.season for g in T]); test=season>=2025; tune=~test
actual=np.asarray([[g.scores[0]-g.scores[1],sum(g.scores)] for g in T]);active=actual[:,0]!=0
hist=defaultdict(lambda:deque(maxlen=10)); j=0
scores=np.full((len(T),2,10,2),DEFAULT_POINTS,dtype=float)
used=np.zeros((len(T),2,10),dtype=bool); old=used.copy()
primary=np.array([(g,x,r) for g,x,r in features(G,NOW) if g.id in I],dtype=object)
elo=np.asarray([x[8] for _,x,_ in primary],dtype=float)/20
park=np.array([not g.neutral for g in T])
exact=np.asarray([r for _,_,r in primary],dtype=float)
for g in G:
    while j<len(F) and F[j].time+FINAL_GUARD<=min(g.time,NOW):
        v=F[j];hp,ap=v.scores
        hist[v.home_id].append((hp,ap,v.time));hist[v.away_id].append((ap,hp,v.time));j+=1
    if g.id not in I:continue
    i=I[g.id]
    for k,tid in enumerate((g.home_id,g.away_id)):
        for c,(pf,pa,dt) in enumerate(reversed(hist[tid])):
            scores[i,k,c]=(pf,pa);used[i,k,c]=True;old[i,k,c]=(g.time-dt).days>120
def form(decay,carry,prior):
    w=(decay**np.arange(10))[None,None,:]*np.where(old,carry,1)*used
    x=(prior*DEFAULT_POINTS+(scores*w[...,None]).sum(axis=2))/(prior+w.sum(axis=2)[...,None])
    return x[:,0,0],x[:,0,1],x[:,1,0],x[:,1,1]
def margin(f,scoring,hfa,off):
    ha,hd,aa,ad=f
    return scoring*(off*(ha-aa)+(1-off)*(ad-hd))+(1-scoring)*elo+hfa*park
def total(f,off):
    ha,hd,aa,ad=f
    return off*(ha+aa)+(1-off)*(hd+ad)
def measure(pred,axis,mask):
    return np.abs(pred[mask]-actual[mask,axis]).mean()
def win(pred,mask):
    return int(((np.sign(np.round(pred,2))==np.sign(actual[:,0]))&mask&active).sum())
m0=margin(form(.88,.60,3),.70,2.4,.50);t0=total(form(.88,.60,3),.50)
assert np.allclose(np.c_[m0,t0],exact)

# The three candidates were frozen after choosing on 2022–24 score or winner outcomes.
from collections import Counter
import json,re
from college.project import stamp,number
norm=lambda x: re.sub(r"[^a-z0-9]","",str(x or "").lower())
vals={
 "current":(m0,t0),
 "margin_fit":(margin(form(.98,.40,2),.75,3.0,.65),t0),
 "winner_fit":(margin(form(.83,.40,3),.85,1.5,.575),t0),
 "total_fit":(m0,total(form(.98,.40,2),.50)),
}
for y in (2025,2026):
  out=Counter(); rows=defaultdict(list)
  for r in json.loads(Path(f"lines{y}.json").read_text()):rows[str(r.get("id"))].append(r)
  for i,g in enumerate(T):
    if g.season!=y:continue
    spread=set();tot=set()
    for r in rows.get(g.id,[]):
      dt=stamp(r.get("startDate"))
      if dt is None or abs((dt-g.time).total_seconds())>3600:continue
      if str(r.get("homeTeamId"))!=str(g.home_id) or str(r.get("awayTeamId"))!=str(g.away_id) or (r.get("homeScore"),r.get("awayScore"))!=g.scores: continue
      for src in r.get("lines",[]):
        if norm(src.get("provider"))!="draftkings":continue
        t=number(src.get("overUnder"))
        if t is not None and 20<=t<=110:tot.add(t)
        m=number(src.get("spread"))
        if m is None or abs(m)>100:continue
        if m==0:spread.add(m);continue
        desc=re.fullmatch(r"(.+?)\s*[-−]\s*(\d+(?:\.\d+)?)\s*",str(src.get("formattedSpread") or ""))
        if not desc or abs(abs(m)-float(desc[2]))>0.001:continue
        fav=norm(desc[1])
        if (fav==norm(r.get("homeTeam")) and m<0) or (fav==norm(r.get("awayTeam")) and m>0):spread.add(m)
    for j,(k,lines,which) in enumerate([("spread",spread,["current","margin_fit","winner_fit"]),("total",tot,["current","total_fit"])]):
      if len(lines)!=1:continue
      sign=1 if j==0 else -1
      edge=lines.pop()*sign;yval=actual[i,j]+edge
      pred=[round(vals[w][j][i],2)+edge for w in which]
      if not yval:out[k+"_push"]+=1
      elif not all(pred):out[k+"_no_pick"]+=1
      else:
        out[k+"_paired"]+=1
        for w,f in zip(which,pred):out[k+"_"+w]+=int(f*yval>0)
  print("Archived DK benchmark (no quote timestamps)",y,dict(out))
