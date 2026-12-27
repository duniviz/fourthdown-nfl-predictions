"""Opponent position efficiency research (read-only inputs; Lab aggregate outputs only).

Weekly nflverse player stats and completed regular-season schedules. Every
feature uses prior completed NFL weeks; current-week rows enter only after
that block has been evaluated. Observed participants only; not a starter/injury
availability model. Reconstructed historical Regular and ML controls do NOT
claim to reproduce the full archived production stack. Exact saved-line replay
separately matches immutable snapshot timestamps, forecast, line, and official
final player grade.
"""
from __future__ import annotations
import argparse, json, math, hashlib
from urllib.request import urlopen, Request
from datetime import date, datetime, timezone
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

NFL="https://github.com/nflverse/nflverse-data/releases/download/"
FIELDS=["passing_yards","rushing_yards","receiving_yards","attempts","carries","targets","completions","receptions"]
IDX={x:i for i,x in enumerate(FIELDS)}
GROUPS=("QB","RB","WR","TE","FB")
# metric, workload denominator, efficiency numerator/denominator, prior mean/opp
MARKETS={
 "passing_yards":("attempts","passing_yards","attempts",6.6,70,65),
 "rushing_yards":("carries","rushing_yards","carries",4.1,35,30),
 "receiving_yards":("targets","receiving_yards","targets",7.,25,25),
 "attempts":("attempts","passing_yards","attempts",1.,70,8),
 "carries":("carries","rushing_yards","carries",1.,35,6),
 "completions":("attempts","completions","attempts",.63,70,6),
 "receptions":("targets","receptions","targets",.64,25,2.5),
}
POS_BASE={("QB","passing_yards"),("RB","rushing_yards"),("RB","receiving_yards")}
GROUP_MARKETS={"QB":{"passing_yards","attempts","completions","rushing_yards","carries"},"RB":{"rushing_yards","carries","receiving_yards","receptions"},"WR":{"receiving_yards","receptions","rushing_yards","carries"},"TE":{"receiving_yards","receptions"},"FB":{"rushing_yards","carries","receiving_yards","receptions"}}
VARIANTS=("position_per_game","season_efficiency","recent_efficiency","opponent_adjusted_efficiency","season_workload","recent_workload","efficiency_workload","per_reception_efficiency")
WEIGHTS=(0.,.25,.5,.75,1.)
MARKET_ALIAS={"player_pass_yds":"passing_yards","player_rush_yds":"rushing_yards","player_rec_yds":"receiving_yards","player_pass_attempts":"attempts","player_rush_attempts":"carries","player_pass_completions":"completions","player_receptions":"receptions"}

def fetch(path,url):
 if path.exists():return
 tmp=path.with_suffix(".download")
 with urlopen(Request(url,headers={"User-Agent":"fourthdown-research"}),timeout=90) as reply:
  tmp.write_bytes(reply.read())
 if pd.read_parquet(tmp).empty:raise RuntimeError("Empty data: "+str(path))
 tmp.replace(path)

def rate(sums,a,b,league,k):
 # Ratio to league, pseudo opportunities at league rate.
 if league<=0 or sums[b]<=0:return 1.
 return float((sums[a]+league*k)/(sums[b]+k)/league)

def shr_volume(rows,i,league,pseudo=5):
 if league<=0 or len(rows)<3:return 1.
 return float((sum(x[i] for x in rows)+pseudo*league)/(len(rows)+pseudo)/league)

def clip_factor(x):return float(np.clip(x,.90,1.10))

def split_schedule(s,after=2018,asof="2026-12-27"):
 q=s[(s.game_type=="REG")&s.home_score.notna()&s.away_score.notna()&(s.gameday<asof)&(s.season>=after)].copy()
 q=q.drop_duplicates("game_id",keep=False)
 q["kickoff"]=pd.to_datetime(q.gameday.astype(str)+" "+q.gametime.fillna("00:00").astype(str),errors="coerce")
 return q.set_index("game_id")

def replay(cache,start=2018,end=2026,asof="2026-12-27"):
 schedule=split_schedule(pd.read_parquet(cache/"schedule.parquet"),start,asof)
 out=[]; coverage={}
 for year in range(start,end+1):
  frame=pd.read_parquet(cache/f"player-{year}.parquet")
  frame=frame[frame.game_id.isin(schedule.index)&frame.season_type.astype(str).isin(["REG","2"])&frame.player_id.notna()&frame.team.notna()&frame.opponent_team.notna()].copy()
  frame=frame.drop_duplicates(["game_id","player_id","team"],keep=False)
  frame[FIELDS]=frame[FIELDS].fillna(0)
  # Match the exact opposing teams and target week to the independent schedule.
  mapping=schedule.loc[frame.game_id,["week","home_team","away_team","kickoff"]].reset_index(drop=True)
  home=mapping.home_team.to_numpy();away=mapping.away_team.to_numpy()
  valid=(frame.week.to_numpy()==mapping.week.to_numpy())&(((frame.team.to_numpy()==home)&(frame.opponent_team.to_numpy()==away))|((frame.team.to_numpy()==away)&(frame.opponent_team.to_numpy()==home)))
  frame=frame.loc[valid].copy();coverage[str(year)]={"player_game_rows":int(len(frame)),"games":int(frame.game_id.nunique())}
  hist=defaultdict(list);teamvol=defaultdict(list);defteam=defaultdict(list);defgroup=defaultdict(list);offgroup=defaultdict(list)
  league_group=defaultdict(list);league_team=[];league_exp=defaultdict(list)
  for week,block in frame.groupby("week",sort=True):
   # Guard against historical reschedules: fail rather than use an earlier
   # nominal week game that kicked off during/after the target block.
   g= schedule.loc[block.game_id.unique()]
   if g.kickoff.isna().any():raise RuntimeError("Unknown kickoff")
   target_earliest=g.kickoff.min()
   if week>1:
    preceding=schedule[(schedule.season==year)&(schedule.week<week)]
    if len(preceding) and preceding.kickoff.max()>=target_earliest:raise RuntimeError(f"Overlapping weeks {year}/{week}: refusing replay")
   records=[]
   for r in block[["game_id","player_id","position","team","opponent_team",*FIELDS]].to_dict("records"):
    v=np.array([float(r[k]) for k in FIELDS]);raw=v.copy();v=np.maximum(0,v)
    pos=str(r["position"]).upper()
    records.append((r,v,raw,pos,int(r["team"]==schedule.loc[r["game_id"],"home_team"])))
   # Control allocations computed from past observed player stats, not current touches.
   predinfo={}; denom=defaultdict(lambda:np.zeros(len(FIELDS)))
   for (team,pid),h in hist.items():
    if len(h)<3 or week-h[-1][0]>2:continue
    Y=np.stack([z[1] for z in h]);n=min(8,len(Y));w=.88**np.arange(n-1,-1,-1)
    expected=.65*(w@Y[-n:]/w.sum())+.35*Y.mean(axis=0)
    alloc=.7*Y[-3:].mean(axis=0)+.3*Y[-5:].mean(axis=0)
    denom[team]+=alloc;predinfo[(team,pid)]=(Y,w,expected,alloc)
   avteam={t:np.mean(v,axis=0) for t,v in teamvol.items() if v}
   targets={t:.65*np.mean(v[-4:],axis=0)+.35*np.mean(v,axis=0) for t,v in teamvol.items() if v}
   lt=np.mean(league_team,axis=0) if league_team else np.ones(len(FIELDS))
   group_mean={p:np.mean(v,axis=0) for p,v in league_group.items() if v}
   group_sums={p:np.sum(v,axis=0) for p,v in league_group.items() if v}
   # Construct each defense's position-group context from earlier games only.
   context={}
   for (opp,pos),rows in defgroup.items():
    if len(rows)<3 or pos not in group_mean:continue
    total=np.sum([z[0] for z in rows],axis=0);recent=np.sum([z[0] for z in rows[-5:]],axis=0)
    l=group_sums[pos];lm=group_mean[pos];ex=np.sum([z[1] for z in rows],axis=0)
    for metric in GROUP_MARKETS.get(pos,[]):
     vol,a,b,_,priorops,_=MARKETS[metric];m,vi,ai,bi=map(IDX.get,(metric,vol,a,b))
     if l[bi]<=0 or l[ai]<=0:continue
     neutral=l[ai]/l[bi]
     # Dense position groups use stronger season shrinks; recent estimates
     # shrink to league not current season rate to avoid double-counting.
     pseudo=max(35.,priorops*2.)
     season_rate=rate(total,ai,bi,neutral,pseudo)
     recent_rate=rate(recent,ai,bi,neutral,pseudo)
     valid_exp=[z for z in rows if z[1][ai]>0]
     adj=(sum(z[0][ai] for z in valid_exp)+neutral*pseudo)/(sum(z[1][ai] for z in valid_exp)+neutral*pseudo) if len(valid_exp)>=3 else 1.
     work=shr_volume([z[0] for z in rows],vi,lm[vi]);work_recent=shr_volume([z[0] for z in rows[-5:]],vi,lm[vi])
     perrec=rate(total,IDX["receiving_yards"],IDX["receptions"],l[IDX["receiving_yards"]]/max(1,l[IDX["receptions"]]),pseudo) if metric=="receiving_yards" else 1.
     pg=shr_volume([z[0] for z in rows[-5:]],m,lm[m])
     context[(opp,pos,metric)]=(season_rate,recent_rate,adj,work,work_recent,perrec,pg)
   for r,y,raw,pos,home in records:
    team,pid,opp=r["team"],r["player_id"],r["opponent_team"]
    if pos not in GROUPS or (team,pid) not in predinfo or team not in targets:continue
    Y,w,expected,alloc=predinfo[(team,pid)];n=len(w)
    adjusted=.75*targets[team]*alloc/np.maximum(.1,denom[team])+.25*expected
    teamrows=defteam.get(opp,[]);defmean=np.mean(teamrows,axis=0) if teamrows else lt
    for metric in GROUP_MARKETS[pos]:
     vol,_,_,prior,priorops,scale=MARKETS[metric];m,vi=IDX[metric],IDX[vol]
     recent_vol=Y[-5:,vi].mean()
     # Eligible based on prior role only. No target game volume gates.
     if recent_vol < (8 if vol=="attempts" else 2):continue
     role_rate=(w@Y[-n:,m]+prior*priorops)/(w@Y[-n:,vi]+priorops)
     core=(.8*expected[vi]*role_rate+.2*Y[:,m].mean())*adjusted[vi]/max(.1,expected[vi])
     ratio=defmean[m]/max(1.,lt[m]);dN=len(teamrows)
     orig=1+float(np.clip((ratio-1)*.30*dN/(dN+6),-.1,.1))
     ctx=context.get((opp,pos,metric))
     if (pos,metric) in POS_BASE:orig=clip_factor(ctx[-1]) if ctx else 1.
     regular=core*orig
     # Existing v4 workload/team-defense interaction, only yardage markets.
     if metric in ("rushing_yards","receiving_yards"):
      u=float(np.clip(Y[-3:,vi].mean()/max(1.,Y[-8:,vi].mean())-1,-.35,.35))
      ds=float(np.clip(ratio-1,-.35,.35))*dN/(dN+6)
      f=1-.15*u+.30*ds+.80*u*ds-.50*u*abs(u) if metric=="rushing_yards" else 1-.50*u-.15*ds
      regular*=float(np.clip(f,.70,1.30))
     if ctx:
      sr,rr,adj,work,wr,pr,pg=ctx
      signals=[clip_factor(pg)/orig,sr,rr,adj,work,wr,(sr+work)/2,pr]
      signals=[clip_factor(t)-1 for t in signals]
     else:signals=[0.]*len(VARIANTS)
     out.append([year,int(week),r["game_id"],pid,team,opp,pos,metric,float(raw[m]),float(max(0,regular)),float(recent_vol),float(Y[-5:,m].mean()),float(adjusted[vi]),len(Y),home,float(ratio),int(ctx is not None),*signals])
   # Now ingest this entire completed week. Schedule-adjusted expected group
   # performance uses the offensive team's earlier history, never target yards.
   teamweek=defaultdict(lambda:np.zeros(len(FIELDS)));defweek=defaultdict(lambda:np.zeros(len(FIELDS)));groups=defaultdict(lambda:np.zeros(len(FIELDS)))
   for r,y,raw,pos,home in records:
    hist[(r["team"],r["player_id"])].append((int(week),y))
    teamweek[(r["game_id"],r["team"])]+=y;defweek[(r["game_id"],r["opponent_team"])]+=y
    if pos in GROUPS:groups[(r["game_id"],r["team"],r["opponent_team"],pos)]+=y
   # Each actual group's offensive prior uses only earlier-week games.
   # No ability to update one division game's priors before a later same-week game.
   update_group=[]
   for (gid,team,opp,pos),total in groups.items():
    l=group_sums.get(pos,np.zeros(len(FIELDS)));o=np.sum(offgroup.get((team,pos),[]),axis=0) if offgroup.get((team,pos)) else np.zeros(len(FIELDS))
    ex=np.zeros(len(FIELDS))
    for numer,denom0 in (("passing_yards","attempts"),("rushing_yards","carries"),("receiving_yards","targets"),("completions","attempts"),("receptions","targets")):
     ai,bi=IDX[numer],IDX[denom0]
     if l[bi]>0:
      neutral=l[ai]/l[bi];prior=80.
      ex[ai]=total[bi]*(o[ai]+neutral*prior)/(o[bi]+prior)
    update_group.append((team,opp,pos,total,ex))
   for (gid,t),v in teamweek.items():teamvol[t].append(v)
   for (gid,t),v in defweek.items():defteam[t].append(v);league_team.append(v)
   for team,opp,pos,total,ex in update_group:
    offgroup[(team,pos)].append(total);defgroup[(opp,pos)].append((total,ex));league_group[pos].append(total)
  print("season",year,"replay rows",len(out),flush=True)
 cols=["season","week","game_id","player_id","team","opponent","position","market","actual","regular","recent_volume","recent_output","expected_volume","prior_games","home","team_def_ratio","context_ok",*VARIANTS]
 return pd.DataFrame(out,columns=cols),coverage

def mae(actual,pred):return float(np.mean(np.abs(np.asarray(actual)-np.asarray(pred))))
def pair_scores(g,base,candidate):
 return {"n":len(g),"games":int(g.game_id.nunique()),"baseline_mae":round(mae(g.actual,base),4),"candidate_mae":round(mae(g.actual,candidate),4),"improvement_pct":round(100*(1-mae(g.actual,candidate)/max(.0001,mae(g.actual,base))),3)}
def ci_mae(g,base,candidate):
 temp=pd.DataFrame({"game_id":g.game_id.to_numpy(),"delta":np.abs(g.actual.to_numpy()-candidate)-np.abs(g.actual.to_numpy()-base)})
 sums=temp.groupby("game_id").delta.agg(["sum","size"]).to_numpy()
 rng=np.random.default_rng(20261227);idx=rng.integers(0,len(sums),size=(500,len(sums)))
 vals=sums[idx,0].sum(axis=1)/sums[idx,1].sum(axis=1)
 return [round(float(v),4) for v in np.quantile(vals,[.025,.975])]
def fit_report(D):
 report={};predictions=[]
 for m,g in D.groupby("market"):
  g=g.copy();y=g.actual.to_numpy();base=g.regular.to_numpy();train=g.season<=2023;tune=g.season==2024
  possible=("position_per_game","season_workload","recent_workload") if m in ("attempts","carries") else VARIANTS
  if m!="receiving_yards":possible=tuple(v for v in possible if v!="per_reception_efficiency")
  choices=[]
  for name in possible:
   signal=g[name].to_numpy()
   for w in WEIGHTS:
    cand=base*(1+w*signal);choices.append((mae(y[tune],cand[tune]),w,name))
  _,w,name=min(choices,key=lambda a:(a[0],a[1],a[2]))
  sig=g[name].to_numpy();candidate=base*(1+w*sig)
  # ML-style comparison uses a reconstructed control, not the current
  # production ML artifact. Same training sample and regularized estimator.
  scale=MARKETS[m][-1];pos=pd.get_dummies(g.position).reindex(columns=GROUPS,fill_value=0).to_numpy(float)
  X=np.c_[base/scale,g.recent_output.to_numpy()/scale,np.log1p(g.recent_volume),np.log1p(g.expected_volume),np.log1p(g.prior_games),g.home,np.clip(g.team_def_ratio,0,4),g.week/18,pos]
  X1=np.c_[X,g[list(possible)].to_numpy(float),g.context_ok]
  def pred(A):
   model=make_pipeline(StandardScaler(),Ridge(alpha=30.))
   model.fit(A[train],(y[train]-base[train])/scale)
   return np.maximum(0,base+np.clip(model.predict(A)*scale,-.25*np.maximum(scale,base),.25*np.maximum(scale,base)))
  ml0=pred(X);ml1=pred(X1)
  item={"selected_2024":{"feature":name,"weight":w,"validation_mae":round(mae(y[tune],candidate[tune]),4)},"blocks":{},"by_position_holdout":{},"tested_variants":len(choices)}
  for year in (2024,2025,2026):
   mask=g.season==year; q=g.loc[mask]
   if q.empty:continue
   item["blocks"][str(year)]={"regular":pair_scores(q,base[mask],candidate[mask]),"ml_style":pair_scores(q,ml0[mask],ml1[mask]),"position_context_n":int(q.context_ok.sum())}
  test=g.season>=2025
  item["holdout_regular_paired_delta_ci95"]=ci_mae(g.loc[test],base[test],candidate[test])
  item["holdout_ml_paired_delta_ci95"]=ci_mae(g.loc[test],ml0[test],ml1[test])
  for pos in GROUPS:
   mask=test&(g.position==pos)
   if mask.sum()>=30:item["by_position_holdout"][pos]=pair_scores(g.loc[mask],base[mask],candidate[mask])
  report[m]=item
  g["selected_factor"]=1+w*sig;predictions.append(g[["game_id","player_id","market","team","position","actual","selected_factor"]])
 return report,pd.concat(predictions,ignore_index=True)

def stamp(x):
 v=pd.to_datetime(x,utc=True,errors="coerce")
 return pd.NaT if pd.isna(v) else v
def read_json(p):return json.loads(Path(p).read_text())
def saved_replay(cache,context):
 snapshots=cache/"pregame-snapshots.json";grades=cache/"player-results.json";finals=cache/"game-official-results.json"
 if not all(x.exists() for x in (snapshots,grades,finals)):return {"unavailable":"Missing immutable snapshots, player grades or game finals"}
 final_ids={r.get("game_id") for r in read_json(finals).get("rows",[]) if r.get("game_id")}
 records=read_json(snapshots).get("records",[]);eligible=defaultdict(list)
 for r in records:
  gid=r.get("game_id");pid=r.get("player_id");market=MARKET_ALIAS.get(r.get("market"));proj=r.get("projection");line=r.get("dk_line")
  if gid not in final_ids or not pid or not market or not isinstance(proj,(float,int)) or not isinstance(line,(float,int)):continue
  kick,saved,fc,quote,provider=map(stamp,[r.get("kickoff"),r.get("saved_at_utc"),r.get("captured_at"),r.get("dk_captured_at"),r.get("dk_provider_updated_at_utc")])
  if not (provider<=quote<=saved<kick and fc<=saved and fc<kick):continue
  eligible[(gid,pid,market,float(proj),float(line))].append(r)
 grades=read_json(grades).get("rows",[]);allrows=[];excluded=0
 for r in grades:
  market=r.get("stat_key");gid=r.get("game_id");pid=r.get("player_id");proj=r.get("projection");line=r.get("dk_line");actual=r.get("actual")
  if market not in MARKETS or not all(isinstance(v,(float,int)) for v in [proj,line,actual]) or r.get("recommendation_result") not in ("hit","miss","push"):continue
  matches=eligible.get((gid,pid,market,float(proj),float(line)),[])
  if not matches:excluded+=1;continue
  matching=[x for x in matches if x.get("team")==r.get("team")]
  if not matching:excluded+=1;continue
  # Prefer the exact match saved nearest kickoff, never substitute another line.
  s=max(matching,key=lambda z:stamp(z["saved_at_utc"]))
  ml=None
  ev=s.get("count_ml_card_evidence")
  if ev:
   choice=ev.get("selected",{}).get("model");v=ev.get("predictions",{}).get(choice)
   if ev.get("game_id")==gid and ev.get("player_id")==pid and ev.get("market")==s.get("market") and stamp(ev.get("kickoff_utc"))==stamp(s.get("kickoff")) and stamp(ev.get("source_forecast_at_utc"))<=stamp(ev.get("generated_at_utc"))<=stamp(ev.get("published_at_utc"))<=stamp(s.get("saved_at_utc")) and isinstance(v,(float,int)):ml=float(v)
  elif r.get("player_ml_pair") and r.get("ml_comparison"):
   pair=r.get("player_ml_pair");v=pair.get("candidate");source=r.get("ml_comparison")
   try:season,week=map(int,gid.split("_")[:2])
   except (ValueError,AttributeError):continue
   # Archive grade's own saved ML research candidate, not assumed to be a rotated display model.
   if isinstance(v,(float,int)) and source.get("ml_projection")==v and source.get("baseline_projection")==proj and pair.get("baseline")==proj and (int(pair.get("trained_season",0)),int(pair.get("trained_week",0)))<(season,week):ml=float(v)
  allrows.append((gid,pid,market,r["team"],float(actual),float(proj),float(line),ml))
 if not allrows:return {"unavailable":"No exact timestamped paired grades", "excluded":excluded}
 G=pd.DataFrame(allrows,columns=["game_id","player_id","market","team","final_actual","saved_regular","line","saved_ml"])
 G=G.drop_duplicates(["game_id","player_id","market"],keep=False)
 joined=G.merge(context,on=["game_id","player_id","market","team"],how="inner",validate="one_to_one")
 joined=joined[np.isclose(joined.final_actual,joined.actual,atol=.001)].copy()
 def score(g,field):
  q=g[g[field].notna()];baseline=q[field].to_numpy();cand=baseline*q.selected_factor.to_numpy();actual=q.final_actual.to_numpy();line=q.line.to_numpy()
  if not len(q):return None
  actual_side=np.sign(actual-line);base_side=np.sign(baseline-line);new_side=np.sign(cand-line)
  nonpush=actual_side!=0; paired=nonpush&(base_side!=0)&(new_side!=0)
  return {"n":int(len(q)),"games":int(q.game_id.nunique()),"pushes":int((~nonpush).sum()),"paired_nonpush":int(paired.sum()),"baseline_hits":int(((base_side==actual_side)&paired).sum()),"candidate_hits":int(((new_side==actual_side)&paired).sum()),"baseline_no_pick":int(((base_side==0)&nonpush).sum()),"candidate_no_pick":int(((new_side==0)&nonpush).sum()),"baseline_mae":round(mae(actual,baseline),4),"candidate_mae":round(mae(actual,cand),4)}
 return {"timestamp_verified_grade_rows":len(G),"matched_replay_rows":len(joined),"no_timestamp_match_excluded":excluded,"markets":{m:{"regular":score(g,"saved_regular"),"archived_ml_candidate":score(g,"saved_ml")} for m,g in joined.groupby("market")},"note":"Retrospective fixed multiplier on saved, timestamp-matched quotes and forecast rows; not prospectively frozen challenger predictions. ML candidates are archived research pairs or independently saved count card evidence, not assumed to be current live selected cards. Actual pushes and any forecast no-pick excluded from paired hit rates."}
def main():
 p=argparse.ArgumentParser();p.add_argument("--work-dir",required=True,type=Path);p.add_argument("--output",required=True,type=Path);p.add_argument("--as-of",default="2026-12-27");p.add_argument("--start",type=int,default=2018);p.add_argument("--end",type=int,default=2026);a=p.parse_args()
 if a.output.name!="nfl-position-efficiency-study.json":raise SystemExit("Research output filename required")
 if not (a.start==2018 and a.end==2026 and date.fromisoformat(a.as_of)<=datetime.now(timezone.utc).date()):raise SystemExit("This study uses a fixed 2018–26 train/tune/holdout split")
 a.work_dir.mkdir(parents=True,exist_ok=True)
 tasks=[(a.work_dir/"schedule.parquet",NFL+"schedules/games.parquet")]+[(a.work_dir/f"player-{y}.parquet",NFL+f"stats_player/stats_player_week_{y}.parquet") for y in range(a.start,a.end+1)]
 with ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(lambda t:fetch(*t),tasks))
 D,coverage=replay(a.work_dir,a.start,a.end,a.as_of);result,P=fit_report(D);saved=saved_replay(a.work_dir,P)
 report={"schema_version":1,"research_only":True,"production_changed":False,"automatic_promotion":False,"as_of":a.as_of,"forecast_rows":len(D),"players":int(D.player_id.nunique()),"games":int(D.game_id.nunique()),"coverage":coverage,"sources":[{"name":"nflverse weekly player statistics / schedules","url":"https://github.com/nflverse/nflverse-data"}],"method":"Prior completed regular-season weeks; 2018–23 train, 2024 select fixed multiplier, untouched 2025/26. Reconstructed observed-player core uses prior workload, production-style positional yardage adjustments and v4 usage interaction (not exact live injury/game-script/calibration). ML-style comparison trains same Ridge controls with/without new features; actual archived line comparison separate. No target game statistics in features.","coverage_limitation":"Weekly player stats identify offensive position groups and opportunity counts, not man/zone tracking or actual assignment; prior Lab studies found sparse/absent 2026 man-zone coverage. No invented coverage labels.","markets":result,"paired_saved_lines":saved}
 report["input_sha256"]={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted([path for path,_ in tasks]+[a.work_dir/name for name in ("player-results.json","pregame-snapshots.json","game-official-results.json") if (a.work_dir/name).exists()])}
 a.output.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n"); print("RESEARCH_COMPLETE",len(D),len(result),flush=True)
if __name__=="__main__":main()
