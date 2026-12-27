"""Cold-start starter QB trial; retrospective cohorts, no frozen predictions rewritten."""
import argparse, json, math, re
from pathlib import Path
from collections import defaultdict
import numpy as np
import pandas as pd

def mean(xs, fallback):
    return float(np.mean(xs)) if len(xs) else fallback

def evaluate(rows, key):
    y=np.asarray([r["actual"] for r in rows]); p=np.asarray([r[key] for r in rows])
    return {"n":len(rows),"mae":round(float(np.mean(abs(y-p))),3),"bias":round(float(np.mean(p-y)),3)} if len(rows) else {"n":0}

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--cache",type=Path,required=True); ap.add_argument("--output",type=Path,required=True); a=ap.parse_args()
    s=pd.read_parquet(a.cache/"schedule.parquet")
    # Cut off today's slate entirely; no in-progress games or current-week features.
    s=s[(s.season.between(2018,2026))&(s.game_type=="REG")&s.away_score.notna()&s.home_score.notna()&(s.gameday<"2026-12-27")].copy()
    blocks=s.groupby(["season","week"]).gameday.agg(["min","max"])
    if (blocks["min"]<=blocks["max"].shift()).any(): raise ValueError("Prior-week dates overlap")
    fields=["player_id","player_display_name","game_id","team","position","attempts","passing_yards","completions","carries","rushing_yards"]
    p=pd.concat([pd.read_parquet(a.cache/f"player-{y}.parquet",columns=fields) for y in range(2018,2027)])
    p=p[p.game_id.isin(s.game_id)]
    players=pd.read_parquet(a.cache/"players.parquet"); rookie=dict(zip(players.gsis_id,players.rookie_season)); draft=dict(zip(players.gsis_id,players.draft_round))
    stats={(g,t): gg for (g,t),gg in p.groupby(["game_id","team"])}
    team,defense,career,starts=defaultdict(list),defaultdict(list),defaultdict(list),defaultdict(int)
    historical=[]; rows=[]; omitted=0; prior_team_totals=[]
    for (year,week),block in s.sort_values(["season","week","gameday","gametime"]).groupby(["season","week"],sort=True):
        # Every row in this block is evaluated before any stats from that week enter priors.
        new_hist=[]
        for g in block.itertuples():
            for side,opp_side in [("home","away"),("away","home")]:
                t,opp,pid=getattr(g,side+"_team"),getattr(g,opp_side+"_team"),getattr(g,side+"_qb_id")
                if not isinstance(pid,str) or not (2018<=rookie.get(pid,0)<=year) or starts[pid]>2: continue
                st=stats.get((g.game_id,t))
                own=st[st.player_id==pid] if st is not None else pd.DataFrame()
                if own.empty or len(own)!=1: omitted+=1; continue
                x=own.iloc[0]; prior=np.asarray(career[pid],dtype=float).reshape(-1,2); nat=float(prior[:,0].sum()) if len(prior) else 0
                if starts[pid]>0 and nat>80: continue
                cohort="first_start_no_prior_attempts" if starts[pid]==0 and nat==0 else "first_start_prior_attempts" if starts[pid]==0 else "second_or_third_start"
                tg=np.asarray(team[t][-8:],dtype=float).reshape(-1,2); df=np.asarray(defense[opp][-8:],dtype=float).reshape(-1,2)
                hist=[r for r in historical if r["cohort"]==cohort]
                # Shrink cohort average to prior all cold-start observations; early cold starts have no cohort history, so skip.
                dround=draft.get(pid,float("nan")); draft_group=("early" if dround<=2 else "middle" if dround<=4 else "later" if dround<=7 else "unknown")
                experience="rookie" if rookie[pid]==year else "nonrookie"
                group=(cohort, draft_group,experience)
                group_cohort=[r for r in historical if r["group"]==group]; draft_cohort=[r for r in historical if r["draft_group"]==draft_group]
                new_hist.append({"cohort":cohort,"attempts":float(x.attempts),"actual":float(x.passing_yards),"group":group,"draft_group":draft_group})
                if len(historical)<12 or len(tg)<3 or len(df)<3: continue
                lg_att=mean([r["attempts"] for r in hist] if len(hist)>=10 else [r["attempts"] for r in historical],30)
                lg_ypa=(sum(r["actual"] for r in hist)+100*6.4)/(sum(r["attempts"] for r in hist)+100) if len(hist)>=10 else 6.4
                lg=lg_att*lg_ypa
                t_att=mean(tg[:,0],lg_att); t_ypa=(tg[:,1].sum()+150*lg_ypa)/(tg[:,0].sum()+150)
                d_ypa=(df[:,1].sum()+150*lg_ypa)/(df[:,0].sum()+150)
                p_ypa=(prior[:,1].sum()+150*lg_ypa)/(nat+150) if len(prior) else lg_ypa
                defense_raw=float(df[:,1].mean()); league_team=mean(prior_team_totals[-1024:],220)
                # Pure defensive allowed average and conservative league-prior corrections.
                # Defence means reflect all opposing passers, not rookie specifically.
                defense_delta=defense_raw-league_team
                group_yards=(sum(z["actual"] for z in group_cohort)+15*lg)/(len(group_cohort)+15)
                draft_yards=(sum(z["actual"] for z in draft_cohort)+20*lg)/(len(draft_cohort)+20)
                hierarchy=(group_yards+draft_yards)/2
                r={"game_id":g.game_id,"date":g.gameday,"year":int(year),"week":int(week),"player":x.player_display_name,"team":t,"opponent":opp,"kickoff":str(pd.Timestamp(g.gameday+" "+g.gametime,tz="America/New_York").tz_convert("UTC")),
                    "cohort":cohort,"actual":float(x.passing_yards),"attempts":float(x.attempts),"prior_attempts":nat,"league":lg,
                    "team25":.75*lg+.25*t_att*t_ypa,"team50":.5*lg+.5*t_att*t_ypa,
                    "team_opp":(.5*lg_att+.5*t_att)*(.5*lg_ypa+.25*t_ypa+.25*d_ypa),
                    "team_opp_player":(.5*lg_att+.5*t_att)*(.4*lg_ypa+.2*t_ypa+.2*d_ypa+.2*p_ypa),
                    "opponent_raw":defense_raw,"opponent25":lg+.25*defense_delta,"opponent50":lg+.5*defense_delta,"opponent100":lg+defense_delta,
                    "opponent_blend50":.5*lg+.5*defense_raw,"team_raw":float(tg[:,1].mean()),"draft_hierarchy":hierarchy,"draft_opp":hierarchy+.25*defense_delta,
                    "pace_defense":(.75*lg_att+.25*t_att)*(.75*lg_ypa+.25*d_ypa)}
                rows.append(r)
        # only completed games from this block enter future history
        historical+=new_hist
        for g in block.itertuples():
            for side,opp_side in [("home","away"),("away","home")]:
                t,opp,pid=getattr(g,side+"_team"),getattr(g,opp_side+"_team"),getattr(g,side+"_qb_id")
                st=stats.get((g.game_id,t))
                if st is not None:
                    total=(float(st.attempts.sum()),float(st.passing_yards.sum()));team[t].append(total);defense[opp].append(total);prior_team_totals.append(total[1])
                    for x in st.itertuples():
                        if x.position=="QB":career[x.player_id].append((x.attempts,x.passing_yards))
                if isinstance(pid,str): starts[pid]+=1
    keys=["league","team25","team50","team_opp","team_opp_player","opponent_raw","opponent25","opponent50","opponent100","opponent_blend50","team_raw","draft_hierarchy","draft_opp","pace_defense"]
    tune=[r for r in rows if r["year"]==2024]; best=min(keys[1:],key=lambda k:evaluate(tune,k).get("mae",math.inf))
    splits={}
    for yr in [2024,2025,2026]:
        split=[r for r in rows if r["year"]==yr]
        splits[str(yr)]={k:evaluate(split,k) for k in keys}
        splits[str(yr)]["cohorts"]={c:{k:evaluate([r for r in split if r["cohort"]==c],k) for k in ["league",best]} for c in sorted({r["cohort"] for r in split})}
    residual=[r["actual"]-r[best] for r in rows if r["year"]<=2023]
    lo,hi=np.quantile(residual,[.1,.9])
    test=[r for r in rows if r["year"] in [2025,2026]]
    coverage=mean([lo<=r["actual"]-r[best]<=hi for r in test],0)
    # Candidate policy for future first-time starter; do not emit an estimate for any existing/live game.
    base_residual=[r["actual"]-r["league"] for r in rows if r["year"]<=2023]
    base_lo,base_hi=np.quantile(base_residual,[.1,.9]); base_coverage=mean([base_lo<=r["actual"]-r["league"]<=base_hi for r in test],0)
    prospective_policy={"status":"candidate_only_no_live_forecast","method":"For a future verified regular-season starter with limited history, use the cohort prior pass attempts times the cohort passing yards per attempt shrunk toward 6.4, using only prior completed weeks. Never use current-game or postkickoff data.","same_cohort_minimum":10,"minimum_prior_cold_start_records":12,"ypa_shrink_attempts":100,"ypa_shrink_prior":6.4,"interval":"Add training-only residual P10/P90 to the estimate; floor yards at zero. Empirical range is not a guaranteed coverage interval.","training_residual_n":len(base_residual),"p10_yards":round(float(base_lo),2),"p90_yards":round(float(base_hi),2),"historical_holdout_coverage":round(base_coverage,3),"eligibility":"Exact future kickoff, verified pregame player/team QB1 identity, timestamped pregame source and regular-season history only; skip if identity or completeness is uncertain.","publication":"In Lab only, stamp prior data cutoff and candidate generation before kickoff. No recommendation, confidence badge, official lock, grading, or production forecast. No retroactive candidate creation."}
    # Require exact player name, team pair, kickoff and actual provider+observed timestamps before kickoff.
    codes={"Arizona Cardinals":"ARI","Atlanta Falcons":"ATL","Baltimore Ravens":"BAL","Buffalo Bills":"BUF","Carolina Panthers":"CAR","Chicago Bears":"CHI","Cincinnati Bengals":"CIN","Cleveland Browns":"CLE","Dallas Cowboys":"DAL","Denver Broncos":"DEN","Detroit Lions":"DET","Green Bay Packers":"GB","Houston Texans":"HOU","Indianapolis Colts":"IND","Jacksonville Jaguars":"JAX","Kansas City Chiefs":"KC","Las Vegas Raiders":"LV","Los Angeles Chargers":"LAC","Los Angeles Rams":"LA","Miami Dolphins":"MIA","Minnesota Vikings":"MIN","New England Patriots":"NE","New Orleans Saints":"NO","New York Giants":"NYG","New York Jets":"NYJ","Philadelphia Eagles":"PHI","Pittsburgh Steelers":"PIT","San Francisco 49ers":"SF","Seattle Seahawks":"SEA","Tampa Bay Buccaneers":"TB","Tennessee Titans":"TEN","Washington Commanders":"WAS"}
    archive=json.loads((a.cache/"dk-pregame-lines.json").read_text())["rows"]
    final={r["game_id"]:r for r in json.loads((a.cache/"game-official-results.json").read_text())["rows"]}
    def norm(v):return re.sub(r"[^a-z0-9]","",str(v).lower())
    matched=[]
    for r in test:
        if r["game_id"] not in final:continue
        kick=pd.Timestamp(r["kickoff"]); fg=final[r["game_id"]]
        if pd.Timestamp(fg["kickoff_utc"])!=kick:continue
        eligible=[]
        for q in archive:
            if q.get("bookmaker")!="draftkings" or q.get("market_key")!="player_passing_yards" or norm(q.get("player"))!=norm(r["player"]):continue
            if codes.get(q.get("home_team"))!=fg["home"] or codes.get(q.get("away_team"))!=fg["away"]:continue
            try:
                k=pd.Timestamp(q["commence_time"]);obs=pd.Timestamp(q["observed_at_utc"]);prov=pd.Timestamp(q["last_update"]);line=float(q["line"])
                if pd.isna(obs) or pd.isna(prov) or not (k==kick and prov<=obs<kick) or not math.isfinite(line):continue
            except (KeyError,ValueError,TypeError):continue
            eligible.append((obs,prov,line))
        if eligible:
            _,_,line=max(eligible)
            matched.append({**r,"line":line})
    line_results={"n":len(matched),"nonpush":sum(r["actual"]!=r["line"] for r in matched)}
    for k in keys:
        line_results[k]={"hits":int(sum((r["actual"]-r["line"])*(r[k]-r["line"])>0 for r in matched)),"abstain":int(sum(r[k]==r["line"] for r in matched))}
    result={"study":"cold-start QB passing yards","status":"research_only","cutoff":"2026-12-27 (exclusive)","data":"nflverse free schedule, weekly player stats, roster rookie year; DK pregame archive and official final game IDs","training_count":sum(r["year"]<=2023 for r in rows),"tune":"2024","holdout":[2025,2026],"selection":best,"splits":splits,"uncertainty":{"training_residual_p10":round(float(lo),2),"training_residual_p90":round(float(hi),2),"holdout_coverage":round(coverage,3)},"prospective_league_candidate":prospective_policy,"verified_dk_replay":line_results,"matched_examples":[{k:r[k] for k in ["game_id","player","line","actual","league",best]} for r in matched],"missing_target_rows":omitted,"caveats":["Retrospective regular-season starter identity, not independent pregame confirmation","Only passing yards; weekly source has REG/POST only; roster has stable draft-round and rookie year, not college/preseason performance","First-start cohort excludes players entering before 2018; prior attempt history excludes postseason","Cold-start prior models, not production regular/ML comparators","No historical forecasts reconstructed for production or grading","DK replay is descriptive only, not frozen pregame model prediction; second experiment reuses already-inspected holdout years"]}
    a.output.write_text(json.dumps(result,indent=2)+"\n");print(json.dumps(result,indent=2))
if __name__=="__main__":main()
