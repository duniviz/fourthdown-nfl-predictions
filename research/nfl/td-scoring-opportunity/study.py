"""NFL touchdown projections research; strictly prior completed weeks, conditional active player universe.
No sportsbook prices used. Player weekly stats and nflverse PBP are free public data.
"""
import argparse,json,math
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression,PoissonRegressor
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.metrics import brier_score_loss

MARKETS={'passing_tds':('attempts',.043,100),'rushing_tds':('carries',.03,80),'receiving_tds':('targets',.045,60)}
COLS=['game_id','season','week','posteam','defteam','yardline_100','play_type','qb_kneel','qb_spike','pass_attempt','rush_attempt','sack','touchdown','pass_touchdown','rush_touchdown','two_point_attempt','td_player_id','passer_player_id','receiver_player_id','rusher_player_id']
def read_pbp(path):
    a=pd.read_parquet(path,columns=COLS)
    a=a[(a.play_type!='no_play')&(a.two_point_attempt.fillna(0)==0)]
    frames=[]
    for typ,ident,flag in [('pass','passer_player_id','pass_attempt'),('rush','rusher_player_id','rush_attempt'),('rec','receiver_player_id','pass_attempt')]:
        p=a[(a[flag]==1)&a[ident].notna()&(a.qb_kneel.fillna(0)==0)&(a.qb_spike.fillna(0)==0)].copy()
        p['rz']=(p.yardline_100<=20).astype(int);p['gl']=(p.yardline_100<=5).astype(int)
        p['td']=p['rush_touchdown' if typ=='rush' else 'pass_touchdown'].fillna(0)
        p['opp']=1
        g=p.groupby(['game_id',ident])[['rz','gl','td','opp']].sum().rename_axis(index=['game_id','player_id']).add_prefix(typ+'_').reset_index()
        frames.append(g)
    scorers=a[(a.touchdown==1)&a.td_player_id.notna()].groupby(['game_id','td_player_id']).size().rename('actual_any_td_count').rename_axis(index=['game_id','player_id']).reset_index()
    x=frames[0]
    for y in frames[1:]+[scorers]:x=x.merge(y,on=['game_id','player_id'],how='outer')
    # Distinct offensive touchdown events (a passing TD and receiving TD is ONE team TD).
    t=a[(a.touchdown==1)&((a.pass_touchdown==1)|(a.rush_touchdown==1))].groupby(['game_id','posteam']).size().rename('team_off_td').rename_axis(index=['game_id','team']).reset_index()
    return x,t

def past_roll(df,keys,col,minp=1):
    # Exactly one row per group/week required for team stats, player ID season.
    return df.groupby(keys,sort=False)[col].transform(lambda x:x.shift(1).rolling(5,min_periods=minp).mean())

def baseline(history,metric):
    volume,prior,n=MARKETS[metric]
    h=history[-8:];weights=np.array([.88**(len(h)-1-i) for i in range(len(h))])
    v=np.array([x[volume] for x in h]);y=np.array([x[metric] for x in h])
    rate=(weights@y+prior*n)/(weights@v+n)
    exp=.65*(weights@v)/weights.sum()+.35*np.mean([x[volume] for x in history])
    return round(max(0,.8*exp*rate+.2*np.mean([x[metric] for x in history])),1),exp

def build(schedule,players,pbp,teamtd):
    sk=['game_id','season','week','home_team','away_team','home_score','away_score','total_line']
    s=schedule[schedule.game_type.eq('REG')&schedule.home_score.notna()&schedule.away_score.notna()][sk]
    # Exclude games without PBP coverage completely; a missing event archive isn't zero.
    pbp_games=set(pbp.game_id)|set(teamtd.game_id)
    s=s[s.game_id.isin(pbp_games)]
    q=players[players.position.isin(['QB','RB','WR','TE'])].merge(s[['game_id']],on='game_id').merge(pbp,on=['game_id','player_id'],how='left')
    q=q.drop_duplicates(['game_id','player_id']).sort_values(['season','week','game_id'])
    ncols=list(set(['attempts','carries','targets','passing_tds','rushing_tds','receiving_tds','actual_any_td_count']+[typ+'_'+k for typ in ('pass','rush','rec') for k in ('rz','gl','td','opp')]))
    q[ncols]=q[ncols].fillna(0)
    # Team-game features, then freeze prior season weeks.
    t=s.melt(id_vars=['season','week','game_id'],value_vars=['home_team','away_team'],value_name='team').drop(columns='variable')
    t=t.merge(teamtd,on=['game_id','team'],how='left').fillna({'team_off_td':0})
    t=t.sort_values(['season','week','team'])
    t['prior_team_td']=past_roll(t,['season','team'],'team_off_td')
    # Opponent positional allowance and offensive share: one row per team, game, position.
    agg=q.groupby(['season','week','game_id','team','opponent_team','position'],as_index=False)[ncols].sum().sort_values(['season','week'])
    for col in ['passing_tds','rushing_tds','receiving_tds','actual_any_td_count','pass_rz','rush_rz','rec_rz','pass_gl','rush_gl','rec_gl']:
        agg['def_'+col]=past_roll(agg,['season','opponent_team','position'],col)
        agg['team_'+col]=past_roll(agg,['season','team','position'],col)
    predcols=[c for c in agg if c.startswith('def_') or c.startswith('team_')]
    q=q.merge(agg[['game_id','team','position']+predcols],on=['game_id','team','position'],how='left').merge(t[['game_id','team','prior_team_td']],on=['game_id','team'],how='left')
    hist={};rows=[]
    for r in q.sort_values(['season','week','player_id']).to_dict('records'):
        key=(r['season'],r['player_id']); h=hist.setdefault(key,[])
        if len(h)>=3 and len({p['week'] for p in h})==len(h):
            recent=h[-5:]
            b={m:baseline(h,m) for m in MARKETS}
            # Distinct markets: player scorer excludes passing TDs; actual scorer from td_player_id (includes return/fumble TD).
            for m,typ in [('passing_tds','pass'),('rushing_tds','rush'),('receiving_tds','rec'),('anytime_td','any')]:
                if m=='anytime_td':
                    b_rate=b['rushing_tds'][0]+b['receiving_tds'][0]; exp=b['rushing_tds'][1]+b['receiving_tds'][1]; actual=r['actual_any_td_count']
                    bits=['rush','rec']
                    # No pass-only quarterback event contamination, even in feature selection.
                    if exp<1:continue
                else:
                    b_rate,exp=b[m];actual=r[m];bits=[typ]
                    if exp<(10 if typ=='pass' else 1):continue
                # Include all position-eligible active rows with previous role; current opportunities never enter fit.
                p0=1-np.exp(-b_rate)
                if m=='anytime_td': recent_counts=[x['actual_any_td_count'] for x in recent]
                else:recent_counts=[x[m] for x in recent]
                short=np.mean(recent_counts); long=np.mean([x['actual_any_td_count' if m=='anytime_td' else m] for x in h])
                rz=sum(np.mean([x[t+'_rz'] for x in recent]) for t in bits); gl=sum(np.mean([x[t+'_gl'] for x in recent]) for t in bits)
                op=sum(np.mean([x[t+'_opp'] for x in recent]) for t in bits)
                team_rz=sum(r.get('team_'+t+'_rz',np.nan) for t in bits); team_gl=sum(r.get('team_'+t+'_gl',np.nan) for t in bits)
                dm='actual_any_td_count' if m=='anytime_td' else m
                team_td=r.get('prior_team_td',np.nan); opp=r.get('def_'+dm,np.nan)
                team_pos_td=r.get('team_'+dm,np.nan)
                xs=[b_rate,exp,short,long,len(h),*(float(r['position']==p) for p in ('QB','RB','WR','TE'))]
                extended=xs+[rz,gl,op,rz/max(.1,op),gl/max(.1,rz),rz/max(.1,team_rz),gl/max(.1,team_gl),team_td,opp,team_pos_td]
                rows.append(dict(game=r['game_id'],player=r['player_id'],team=r['team'],position=r['position'],season=r['season'],week=r['week'],market=m,actual=float(actual),base=b_rate,p0=p0,core=xs,extended=extended))
        h.append(r)
    f=pd.DataFrame(rows)
    # Team count model requires prior team offensive scoring and opponent allowed offensive scoring.
    t['opp_team']=t.merge(s[['game_id','home_team','away_team']],on='game_id').apply(lambda x:x.away_team if x.team==x.home_team else x.home_team,axis=1).values
    t=t.merge(t[['game_id','team','team_off_td']].rename(columns={'team':'opp_team','team_off_td':'opp_off_td'}),on=['game_id','opp_team'],how='left').sort_values(['season','week','team'])
    t['prior_allowed']=past_roll(t,['season','team'],'opp_off_td')
    t=t.merge(t[['game_id','team','prior_allowed']].rename(columns={'team':'opp_team','prior_allowed':'opp_allowed'}),on=['game_id','opp_team'])
    return f,t

def eval_score(actual,rate,prob):
    a=np.asarray(actual);p=np.asarray(prob);r=np.asarray(rate); y=(a>=1)
    bins=[]
    for lo,hi in [(0,.1),(.1,.25),(.25,.5),(.5,.75),(.75,1.0001)]:
        mask=(p>=lo)&(p<hi)
        if mask.any(): bins.append({'lo':lo,'hi':min(hi,1.0),'n':int(mask.sum()),'mean_probability':round(float(p[mask].mean()),4),'actual_probability':round(float(y[mask].mean()),4)})
    return dict(n=len(a),events=int(y.sum()),probability_bins=bins,mae=round(float(abs(a-r).mean()),4),brier=round(float(np.mean((p-y)**2)),6),mean_probability=round(float(p.mean()),4),actual_probability=round(float(y.mean()),4),accuracy_at_half=round(float(((p>=.5)==y).mean()),4),correct_at_half=int(((p>=.5)==y).sum()),no_event_accuracy=round(float((~y).mean()),4))

def evaluate(f):
    result={}
    for market,g in f.groupby('market'):
        g=g.copy();g['core']=g.core.map(lambda v:np.nan_to_num(v,nan=0,posinf=0,neginf=0));g['extended']=g.extended.map(lambda v:np.nan_to_num(v,nan=0,posinf=0,neginf=0))
        models=['baseline','core','extended'];result[market]={}
        # Model hyperparameters predeclared; train only seasons earlier than test, 2024 validation, 2025+26 holdout.
        for year in [2024,2025,2026]:
            tr=g[g.season<year];te=g[g.season==year]
            if len(te)==0 or len(tr)<100:continue
            report={'baseline':eval_score(te.actual,te.base,te.p0)}
            for kind in models[1:]:
                x=np.stack(tr[kind]);xt=np.stack(te[kind])
                sm=make_pipeline(StandardScaler(),PoissonRegressor(alpha=.12,max_iter=300));sm.fit(x,tr.actual)
                prob=make_pipeline(StandardScaler(),LogisticRegression(C=.2,max_iter=300));prob.fit(x,tr.actual>=1)
                report[kind]=eval_score(te.actual,sm.predict(xt),prob.predict_proba(xt)[:,1])
                # Fixed equal blend, not selected after seeing holdout.
                report[kind+'_blend']=eval_score(te.actual,.5*te.base+.5*sm.predict(xt),.5*te.p0+.5*prob.predict_proba(xt)[:,1])
            if market=='passing_tds':
                y2=te.actual>=2
                p2=1-np.exp(-te.base)*(1+te.base)
                report['over_1_5_probability']={'n':len(te),'actual_over':int(y2.sum()),'baseline_brier':round(float(np.mean((p2-y2)**2)),6),'baseline_correct_at_half':int(((p2>=.5)==y2).sum())}
                x=np.stack(tr.extended);xt=np.stack(te.extended)
                clf=make_pipeline(StandardScaler(),LogisticRegression(C=.2,max_iter=300));clf.fit(x,tr.actual>=2)
                extended_p=clf.predict_proba(xt)[:,1]
                blend_p=.5*p2+.5*extended_p
                report['over_1_5_probability'].update(extended_brier=round(float(np.mean((extended_p-y2)**2)),6),extended_correct_at_half=int(((extended_p>=.5)==y2).sum()),blend_brier=round(float(np.mean((blend_p-y2)**2)),6),blend_correct_at_half=int(((blend_p>=.5)==y2).sum()))
            result[market][str(year)]=report
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument('--player-dir',type=Path,required=True);p.add_argument('--pbp-dir',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    games=pd.read_parquet(a.player_dir/'schedule.parquet');players=pd.concat(pd.read_parquet(x) for x in sorted(a.player_dir.glob('player-*.parquet')))
    pbp=[];team=[]
    for path in sorted(a.pbp_dir.glob('pbp-*.parquet')):
        p,t=read_pbp(path);pbp.append(p);team.append(t)
    f,t=build(games,players,pd.concat(pbp),pd.concat(team))
    team_report={}
    for year in (2024,2025,2026):
        tt=t[(t.season==year)&t.prior_team_td.notna()&t.opp_allowed.notna()]
        team_report[str(year)]={'n':len(tt),'offense_only_mae':float(abs(tt.prior_team_td-tt.team_off_td).mean()),'offense_vs_defense_mae':float(abs(.5*tt.prior_team_td+.5*tt.opp_allowed-tt.team_off_td).mean())}
    result={'method':'Reconstructed prior-season fit, conditional observed-active QB/RB/WR/TE, >=3 prior within-season appearances, min earlier expected role, prior-week PBP goal-line, red zone and opponent positional allowance, exact active status not archived. No DK archived scored TD rows, no betting hit or ROI claims. Baseline is published core TD volume x rate without live allocation, injury, calibration scripts. Anytime event direct touchdown scorer includes returns but pass TD credited only to passer count market, not scorer. Team offense TD count excludes defense/special teams and double counting passing/receiving.', 'players':int(f.player.nunique()),'rows':len(f),'team_offensive_td_count':team_report,'markets':evaluate(f)}
    a.output.write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':main()
