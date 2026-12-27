"""Reconstructed chronological team-to-player opportunity and TD calibration."""
import argparse, json, math
from pathlib import Path
from collections import defaultdict
from datetime import datetime, timezone
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline

def adjust(base,m,f):
 if m=='anytime_td':return 1-np.power(1-np.clip(base,0,.999999),f)
 return np.maximum(0,base*f)
def err(y,p,m):
 return np.mean((y-p)**2) if m=='anytime_td' else np.mean(np.abs(y-p))
MARKETS={"passing_yards","attempts","completions","passing_tds","interceptions","rushing_yards","carries","rushing_tds","receiving_yards","receptions","receiving_tds","anytime_td"}

def validate_report(report):
    if report.get("schema_version")!=1 or report.get("research_only") is not True or report.get("production_changed") is not False or report.get("automatic_promotion") is not False:
        raise ValueError("Unsafe team-player report")
    if set(report.get("metrics",{}))!=MARKETS:
        raise ValueError("Missing team/player market evidence")
    for market,r in report["metrics"].items():
        z=r["holdout"];c=r["choice"]
        if not isinstance(z["n"],int) or z["n"]<=0 or c["variant"] not in ("none","score","context","no_score") or c["strength"] not in (0.,.25,.5,1.):
            raise ValueError("Invalid sample or challenger: "+market)
        for k in ("baseline","selected","score_only_half","context_half","no_score_half"):
            if not isinstance(z[k],(float,int)) or not math.isfinite(z[k]) or z[k]<0:
                raise ValueError("Invalid held-out errors")
    return report

def run(P,ASOF):
    S=pd.read_parquet(P/'schedule.parquet')
    S=S[(S.game_type=='REG')&(S.season>=2016)&S.home_score.notna()&S.away_score.notna()&(S.gameday<ASOF)].copy()
    S['kick']=pd.to_datetime(S.gameday.astype(str)+' '+S.gametime.astype(str),errors='coerce',format='mixed').dt.tz_localize('America/New_York',ambiguous='NaT',nonexistent='NaT').dt.tz_convert('UTC')
    S=S.drop_duplicates('game_id',keep=False).set_index('game_id')
    metrics=['passing_yards','attempts','completions','passing_tds','interceptions','rushing_yards','carries','rushing_tds','receiving_yards','receptions','receiving_tds','targets']
    # Offensive scoring events are distinct from season scoreboard points (can include D/ST).
    metrics+=['offensive_tds']
    offset=dict(zip(metrics,[100,10,8,.5,.5,40,8,.5,100,8,.5,10,1.]))
    rows=[]; player_actual=[]
    for y in sorted(S.season.unique()):
     d=pd.read_parquet(P/f'player-{y}.parquet')
     d=d[d.game_id.isin(S.index)&d.season_type.astype(str).isin(['REG','2'])&d.player_id.notna()&d.team.notna()].drop_duplicates(['game_id','team','player_id'],keep=False).copy()
     d[metrics[:-1]]=d[metrics[:-1]].fillna(0).clip(lower=0)
     d['offensive_tds']=d.rushing_tds+d.passing_tds  # Don't double count receiving and passing TDs.
     d['anytime_td']=(d.rushing_tds+d.receiving_tds>0).astype(float)
     player_actual.append(d[['game_id','team','player_id','position']+metrics+['anytime_td']])
     a=d.groupby(['game_id','team'])[metrics].sum()
     hist=defaultdict(list);defhist=defaultdict(list)
     games=S[S.season==y].sort_values(['week','kick'])
     for w,ww in games.groupby('week',sort=True):
      updates=[]
      for gid,g in ww.iterrows():
       for home in (True,False):
        team=g.home_team if home else g.away_team;opp=g.away_team if home else g.home_team
        if (gid,team) not in a.index or (gid,opp) not in a.index:continue
        act=a.loc[(gid,team)].to_numpy(float); allowed=a.loc[(gid,opp)].to_numpy(float)
        pts=float(g.home_score if home else g.away_score); o_pts=float(g.away_score if home else g.home_score)
        updates.append((team,act,pts,allowed,o_pts))
        if len(hist[team])<3 or len(hist[opp])<3 or len(defhist[team])<3 or len(defhist[opp])<3:continue
        def avg(xs):
         v=np.array(xs,float);return .65*v[-4:].mean(0)+.35*v.mean(0)
        of,df,opp_of,opp_df=map(avg,[hist[team],defhist[opp],hist[opp],defhist[team]])
        own_pts=float((of[-1]*len(hist[team])+3*22.5)/(len(hist[team])+3))
        opp_allowed=float((df[-1]*len(defhist[opp])+3*22.5)/(len(defhist[opp])+3))
        opp_pts=float((opp_of[-1]*len(hist[opp])+3*22.5)/(len(hist[opp])+3))
        own_allowed=float((opp_df[-1]*len(defhist[team])+3*22.5)/(len(defhist[team])+3))
        proj=(own_pts+opp_allowed)/2+(1 if home else -1)
        opposite=(opp_pts+own_allowed)/2+(-1 if home else 1)
        record={'season':int(y),'week':int(w),'game_id':gid,'team':team,'opp':opp,'home':int(home),
          'team_pts_prior':own_pts,'opp_pts_prior':opp_pts,'opp_allowed_pts':opp_allowed,
          'opp_score':opposite,'score':proj}
        for i,m in enumerate(metrics):record.update({f'base_{m}':of[i],f'def_{m}':df[i],f'actual_{m}':act[i]})
        rows.append(record)
      for t,act,pts,allowed,opp_pts in updates:
       hist[t].append(np.r_[act,pts]);defhist[t].append(np.r_[allowed,opp_pts])
    T=pd.DataFrame(rows)
    # Exact point-center override for the retrospective saved lines.  Never fit on these.
    def dt(x):
     try:return pd.Timestamp(x).tz_convert('UTC')
     except Exception:return pd.NaT
    locks={}
    for r in json.load(open('data/game-official-pregame-locks.json'))['records']:
     g=S.loc[r['game_id']] if r['game_id'] in S.index else None
     if g is None or r['lock_status']!='official' or dt(r.get('kickoff_utc'))!=g.kick:continue
     if not dt(r.get('forecast_at_utc'))<=dt(r.get('captured_at_utc'))<g.kick:continue
     canon=lambda t:{'JAC':'JAX','LAR':'LA','WSH':'WAS'}.get(t,t)
     if canon(r['home'])!=canon(g.home_team) or canon(r['away'])!=canon(g.away_team):continue
     h,a=r.get('projected_home_score'),r.get('projected_away_score')
     if not all(isinstance(z,(int,float)) and math.isfinite(z) and z>=0 for z in (h,a)):continue
     locks[r['game_id']]={'regular':(float(h),float(a)),'home':g.home_team,'away':g.away_team,'kick':g.kick}
     # exact selected ML candidate provenance
     ev=r.get('game_ml_card_evidence',{});vals={}
     for k in ('game_margin_home','game_total'):
      e=ev.get(k,{}) or {};m=(e.get('selected') or {}).get('model');v=(e.get('predictions') or {}).get(m)
      if (e.get('game_id')==r['game_id'] and e.get('player_id')=='GAME' and e.get('market')==k and e.get('source_commit')
          and dt(e.get('kickoff_utc'))==g.kick and dt(e.get('source_forecast_at_utc'))==dt(r.get('forecast_at_utc'))
          and dt(r.get('forecast_at_utc'))<=dt(e.get('generated_at_utc'))<=dt(e.get('published_at_utc'))<=dt(r.get('captured_at_utc'))
          and isinstance(v,(int,float)) and math.isfinite(v)):vals[k]=v
     if len(vals)==2:
      v,t=vals['game_margin_home'],vals['game_total']
      if t>0 and abs(v)<=t:locks[r['game_id']]['ml']=((t+v)/2,(t-v)/2)
    print('TEAM',len(T),'games',T.game_id.nunique(),'official point centers',len(locks),flush=True)
    # Player-replay proxy baseline from existing Lab study.
    P0=pd.read_parquet(P/'replay.parquet')
    P0=P0[P0.season>=2023].merge(T[['game_id','team','score','opp_score']],on=['game_id','team'],validate='many_to_one')
    margin=P0.score-P0.opp_score
    P0['base']=P0.core*np.where(P0.market=='rushing_yards',1+np.clip(margin*.008,-.06,.06),1-np.clip(margin*.005,-.04,.04))
    P0.loc[P0.market=='anytime_td','base']=P0.loc[P0.market=='anytime_td','core']
    P0['base']=P0['base'].clip(lower=0)
    V=['score','context','no_score']
    # Same prior-season fit/standardization per team stat.  Score context vs
    # no-score control uses the same opponent/volume fields with scores omitted.
    def X(df,m,variant):
     b=df['base_'+m]; d=df['def_'+m]; scale=np.maximum(b,offset[m])
     pts=df.score;opp=df.opp_score
     scores=[(pts-df.team_pts_prior).to_numpy(),(pts+opp-45).to_numpy(),(pts-opp).to_numpy(),(pts-22.5).to_numpy()]
     context=[b.to_numpy(),((d-b)/scale).to_numpy(),df['base_attempts'].to_numpy(),df['base_carries'].to_numpy(),df.home.to_numpy()]
     if variant=='score':xs=scores
     elif variant=='context':xs=context+scores
     else:xs=context
     return np.stack(xs,axis=1)
    def fit(train,m,v):
     base=train['base_'+m].to_numpy();actual=train['actual_'+m].to_numpy()
     target=(actual-base)/np.maximum(base,offset[m])
     return make_pipeline(StandardScaler(),Ridge(alpha=25)).fit(X(train,m,v),np.clip(target,-2,2))
    def factor(model,df,m,v):
     b=df['base_'+m].to_numpy()
     p=b+model.predict(X(df,m,v))*np.maximum(b,offset[m])
     # small, bounded correction, preserving role shares.
     limits=(.65,1.35) if m.endswith('_tds') or m=='interceptions' else (.8,1.2)
     return np.clip(p/np.maximum(b,offset[m]*.2),*limits)
    M=[x for x in P0.market.unique()]
    team_m=lambda m:'offensive_tds' if m=='anytime_td' else m
    # year-specific fits, only previous complete seasons. Train all years < test year.
    preds=[]; fitted={}
    for y in range(2023,int(T.season.max())+1):
     tr=T[T.season<y];te=T[T.season==y].copy()
     for m in set(map(team_m,M)):
      for v in V:
       model=fit(tr,m,v);fitted[(y,m,v)]=model
       te[f'{m}:{v}']=factor(model,te,m,v)
     preds.append(te[['game_id','team']+[f'{m}:{v}' for m in set(map(team_m,M)) for v in V]])
    F=pd.concat(preds)
    P0=P0.merge(F,on=['game_id','team'],validate='many_to_one')
    # 2023 tune only. Record all candidates + no-score control, choose strength
    # independently by market; improvement only considered in heldout results.
    out={};choices={}
    for m in M:
     z=P0[P0.market==m].copy();tr=z[z.season==2023];ho=z[z.season>=2024].copy()
     tm=team_m(m); best=(err(tr.actual,tr.base,m),'none',0.)
     for v in ('score','context','no_score'):
      for w in (.25,.5,1.):
       f=1+w*(tr[f'{tm}:{v}']-1);e=err(tr.actual,adjust(tr.base,m,f),m)
       if e<best[0]:best=(e,v,w)
     _,v,w=best;choices[m]=(v,w)
     ho['chosen']=ho.base if v=='none' else adjust(ho.base,m,1+w*(ho[f'{tm}:{v}']-1))
     def stats(x):
      return {'n':len(x),'baseline':float(err(x.actual,x.base,m)),'selected':float(err(x.actual,x.chosen,m)),
              'score_only_half':float(err(x.actual,adjust(x.base,m,1+.5*(x[f'{tm}:score']-1)),m)),
              'context_half':float(err(x.actual,adjust(x.base,m,1+.5*(x[f'{tm}:context']-1)),m)),
              'no_score_half':float(err(x.actual,adjust(x.base,m,1+.5*(x[f'{tm}:no_score']-1)),m))}
     out[m]={'choice':{'variant':v,'strength':w},'holdout':stats(ho),'seasons':{str(y):stats(g) for y,g in ho.groupby('season')},
             'primary_roles':stats(ho[ho.role_primary==1])}
     print(m,choices[m],out[m]['holdout'],flush=True)

    # Exact frozen team score centers and player market totals: no invented lines.
    # Score variables replaced with verified own/opp pregame forecast; old history unchanged.
    end=int(T.season.max())
    by_team=T[T.season==end].set_index(['game_id','team'])
    act_all=pd.concat(player_actual,ignore_index=True).set_index(['game_id','player_id','team'])
    market_map={'player_pass_yds':'passing_yards','player_rush_yds':'rushing_yards','player_rec_yds':'receiving_yards','player_pass_attempts':'attempts','player_pass_completions':'completions','player_rush_attempts':'carries','player_receptions':'receptions'}
    # Weekly displayed paired ML details have official lock evidence; join exact name,
    # game, market and line to unique stable-ID pregame snapshot. Verify regular value too.
    comparisons=defaultdict(list)
    for week in json.load(open('data/weekly-card-comparison.json'))['weeks']:
     for market in week.get('markets',[]):
      for row in market.get('details',[]):
       if row.get('evidence_source')=='official_lock':
        comparisons[(row.get('game_id'),row.get('label'),row.get('market'))].append(row)
    results=defaultdict(list);seen=set()
    for r in json.load(open('data/pregame-snapshots.json'))['records']:
     gid=r.get('game_id');m=market_map.get(r.get('market'));l=locks.get(gid)
     if not l or not m or not isinstance(r.get('dk_line'),(int,float)):continue
     kick=l['kick'];saved=dt(r.get('saved_at_utc'));cap=dt(r.get('captured_at'));quote=dt(r.get('dk_captured_at'));quoted=dt(r.get('dk_provider_updated_at_utc'))
     if not (dt(r.get('kickoff'))==kick and cap<=saved<kick and quoted<=quote<=saved and quote-quoted<=pd.Timedelta(hours=2)):continue
     team={'JAC':'JAX','LAR':'LA','WSH':'WAS'}.get(r.get('team'),r.get('team'))
     if (gid,team) not in by_team.index or (gid,r.get('player_id'),team) not in act_all.index:continue
     key=(gid,r.get('player_id'),team,m)
     if key in seen:continue
     seen.add(key)
     teamrow=by_team.loc[[(gid,team)]].reset_index()
     a=float(act_all.loc[(gid,r['player_id'],team),m]);line=float(r['dk_line'])
     row={'actual':a,'line':line}
     if not math.isfinite(a):continue
     matches=comparisons[(gid,r['player'],m)]
     matches=[x for x in matches if x.get('dk_line')==line and abs(float(x.get('regular',999999))-r['projection'])<.011 and abs(float(x.get('actual',999999))-a)<.011]
     for model in ('regular','ml'):
      if model not in l:continue
      if model=='regular':b=float(r['projection'])
      elif len(matches)==1 and isinstance(matches[0].get('ml'),(int,float)):b=float(matches[0]['ml'])
      else:continue
      h,away=l[model];teamrow['score']=h if team==l['home'] else away;teamrow['opp_score']=away if team==l['home'] else h
      tm=team_m(m);v,w=choices[m];f=1. if v=='none' else 1+w*(factor(fitted[(end,tm,v)],teamrow,tm,v)[0]-1)
      adj=float(adjust(b,m,f))
      results[(model,m)].append((a,line,b,adj))
    def replay_stats(rows):
     z=np.array(rows); a,line,b,c=z.T;valid=(a!=line)&(b!=line)&(c!=line)
     return {'n':len(z),'baseline_mae':float(np.mean(abs(a-b))),'candidate_mae':float(np.mean(abs(a-c))),
             'paired_nonpush':int(valid.sum()),'baseline_hits':int(((a[valid]-line[valid])*(b[valid]-line[valid])>0).sum()),
             'candidate_hits':int(((a[valid]-line[valid])*(c[valid]-line[valid])>0).sum())}
    archive={f'{model}:{m}':replay_stats(v) for (model,m),v in results.items()}
    print('ARCHIVE',json.dumps(archive),flush=True)
    report={'schema_version':1,'research_only':True,'production_changed':False,'automatic_promotion':False,'cutoff':ASOF,'scope':'Research only: reconstructed prior-week team/player baseline and retrospective exact saved-line overlay; neither candidate was actually locked pregame.','team_games':int(T.game_id.nunique()),'team_rows':len(T),'training_years':'2016–2022','tune_year':2023,'holdout_years':list(range(2024,end+1)),'holdout_player_rows':int((P0.season>=2024).sum()),'holdout_players':int(P0[P0.season>=2024].player_id.nunique()),'holdout_games':int(P0[P0.season>=2024].game_id.nunique()),'metrics':out,'saved_line_replay':archive,'official_team_score_centers':len(locks)}
    validate_report(report)
    (P/'team-player-report.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    # Export reproducible coefficients into the temporary research directory,
    # never into production. These may be reviewed independently for promotion.
    coefficients={}
    for m,(v,w) in choices.items():
        if v=="none": continue
        tm=team_m(m);model=fitted[(end,tm,v)]
        scaler=model.named_steps["standardscaler"];ridge=model.named_steps["ridge"]
        coefficients[m]={"variant":v,"strength":w,"target":tm,"offset":offset[tm],
                         "mean":scaler.mean_.tolist(),"scale":scaler.scale_.tolist(),
                         "coef":ridge.coef_.tolist(),"intercept":float(ridge.intercept_)}
    export={"schema_version":1,"version":"team-score-link-v1","trained_through_season":end-1,
            "selection_year":2023,"coefficients":coefficients}
    (P/"team-player-coefficients.json").write_text(json.dumps(export,indent=2,allow_nan=False)+"\n")



def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--work-dir",type=Path,required=True,help="Existing research replay inputs, outside production data")
    parser.add_argument("--as-of",default=datetime.now(timezone.utc).date().isoformat())
    a=parser.parse_args()
    if datetime.fromisoformat(a.as_of).date()>datetime.now(timezone.utc).date():
        raise SystemExit("Future research cutoff is not allowed")
    root=Path.cwd().resolve()
    p=a.work_dir.resolve()
    if p==root or any((root/x)==p or (root/x) in p.parents for x in ("data","lab","live")):
        raise SystemExit("Use a separate research work directory")
    run(p,a.as_of)

if __name__=="__main__":
    main()
