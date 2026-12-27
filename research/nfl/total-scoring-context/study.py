"""Research only: prior-week NFL team efficiency and total scoring calibration.
Inputs: nflverse schedule parquet, player game stats 2018-26, official locks and finals.
No current-game box score, weather observation, or nflverse market line enters predictions.
"""
import argparse,json
from collections import defaultdict
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

def metric(p,a,line):
    p=np.asarray(p);a=np.asarray(a);line=np.asarray(line)
    valid=np.isfinite(p)&np.isfinite(a)
    graded=valid&np.isfinite(line)&(a!=line)&(p!=line)
    hit=((p-line)*(a-line)>0)&graded
    return dict(n=int(valid.sum()),mae=round(float(np.abs(p[valid]-a[valid]).mean()),3),
                bias=round(float((p[valid]-a[valid]).mean()),3),
                hits=int(hit.sum()),misses=int(graded.sum()-hit.sum()),
                pushes=int((valid&np.isfinite(line)&(a==line)).sum()),
                no_pick=int((valid&np.isfinite(line)&(a!=line)&(p==line)).sum()))

def features(s,p):
    cols=['passing_epa','rushing_epa','attempts','carries','sacks_suffered','passing_yards','rushing_yards','passing_first_downs','rushing_first_downs','passing_interceptions','fumbles_lost_total']
    p=p.groupby(['game_id','team'])[cols].sum()
    history=defaultdict(list); all_hist=[]; league_history=[]; rows=[]
    for (season,week), games in s.groupby(['season','week'],sort=True):
        gmean=np.mean(league_history[-100:]) if len(league_history)>=30 else 44.
        oldmean=np.mean(league_history[-500:]) if len(league_history)>=100 else 44.
        # Team-state history records offense and defense points, opportunity and efficiency; ratings evaluated before each game.
        def state(team):
            recent=history[team][-12:]
            if not recent:return None
            weights=np.array([2**(-(len(recent)-i-1)/5) * (0.55 if x[0]!=season else 1) for i,x in enumerate(recent)])
            vals=np.array([x[1] for x in recent]); base=np.array([gmean/2,gmean/2,64,64,0,0,5.6,5.6,20,20,1.3,1.3,0,0])
            return (np.sum(vals*weights[:,None],axis=0)+3*base)/(weights.sum()+3)
        teams=set(games.home_team)|set(games.away_team); states={t:state(t) for t in teams}
        updates=[]
        for g in games.itertuples():
            h,a=g.home_team,g.away_team
            H,A=states[h],states[a]
            if H is not None and A is not None and min(len(history[h]),len(history[a]))>=3:
                # Prior-only expected offensive scoring, combined opponent-adjusted EPA, volume; side features ordered for each attack.
                common=[gmean,oldmean,week, int(g.div_game==1),int(g.roof=='dome'),g.home_rest-g.away_rest]
                hf=[H[0],A[1],H[2],A[3],H[4],A[5],H[6],A[7],H[8],A[9],H[10],A[11],H[12],A[13]]
                af=[A[0],H[1],A[2],H[3],A[4],H[5],A[6],H[7],A[8],H[9],A[10],H[11],A[12],H[13]]
                rows.append(dict(id=g.game_id,season=season,week=week,actual=g.total,line=g.total_line,hs=g.home_score,as_=g.away_score,
                                 base=44+45*(H[4]+H[5]+A[4]+A[5]),
                                 stat=(np.array(hf)+np.array(af)).tolist()+common,
                                 hf=hf+common+[1],af=af+common+[0],
                                 pace=(H[2]+H[3]+A[2]+A[3])/4, scripted=abs(H[0]+A[1]-A[0]-H[1])/2,roof=g.roof))
            if (g.game_id,h) not in p.index or (g.game_id,a) not in p.index:continue
            def raw(t):
                r=p.loc[(g.game_id,t)]; n=r.attempts+r.carries+r.sacks_suffered
                if n<30:return None
                return [n,(r.passing_epa+r.rushing_epa)/n,(r.passing_yards+r.rushing_yards)/n,r.passing_first_downs+r.rushing_first_downs,r.passing_interceptions+r.fumbles_lost_total]
            hh,aa=raw(h),raw(a)
            if hh is None or aa is None:continue
            def upd(t,o,tg,og,x,y):
                # EPA and opponent-adjusted points against pregame opponent estimates; shrink ratings not hindsight.
                own,opp=states[t],states[o]
                ao=(tg-gmean/2)-(opp[1]-gmean/2)*0.5 if opp is not None else tg-gmean/2
                ad=(og-gmean/2)-(opp[0]-gmean/2)*0.5 if opp is not None else og-gmean/2
                return (t,(season,[tg,og,x[0],y[0],x[1],y[1],x[2],y[2],x[3],y[3],x[4],y[4],ao,ad]))
            updates.extend([upd(h,a,g.home_score,g.away_score,hh,aa),upd(a,h,g.away_score,g.home_score,aa,hh)])
        for t,entry in updates:history[t].append(entry)
        league_history.extend(games.total.tolist())
    return pd.DataFrame(rows)

def replay(f):
    models=['base','season_environment','ridge_total','ridge_joint','ridge_residual']
    for (season,week),test in f.groupby(['season','week'],sort=True):
        train=f[(f.season<season)|((f.season==season)&(f.week<week))]
        if len(train)<250:continue
        stat=np.asarray(train.stat.tolist()); xt=np.asarray(test.stat.tolist())
        f.loc[test.index,'season_environment']=test.base+(xt[:,-6]-44)*0.75
        # Frozen alpha and candidate specifications. Fit on preceding weeks only.
        m=make_pipeline(StandardScaler(),Ridge(alpha=100))
        m.fit(stat,train.actual); f.loc[test.index,'ridge_total']=m.predict(xt)
        m.fit(stat,train.actual-train.base); f.loc[test.index,'ridge_residual']=test.base+m.predict(xt)
        x=np.vstack([train.hf.tolist(),train.af.tolist()]); y=np.r_[train.hs,train.as_]
        m.fit(x,y); f.loc[test.index,'ridge_joint']=m.predict(test.hf.tolist())+m.predict(test.af.tolist())
    return f,models

def main():
    p=argparse.ArgumentParser();p.add_argument('--schedules',type=Path,required=True);p.add_argument('--player-dir',type=Path,required=True);p.add_argument('--locks',type=Path,required=True);p.add_argument('--finals',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--weather',type=Path);args=p.parse_args()
    s=pd.read_parquet(args.schedules);s=s[(s.season>=2018)&(s.season<=2026)&(s.game_type=='REG')&s.home_score.notna()&s.away_score.notna()].copy()
    s['total']=s.home_score+s.away_score
    players=pd.concat([pd.read_parquet(x) for x in sorted(args.player_dir.glob('player-*.parquet'))])
    f,models=replay(features(s,players)); f=f.dropna(subset=models); reports={}
    for year in [2023,2024,2025,2026]:
        sub=f[f.season==year];reports[str(year)]={m:metric(sub[m],sub.actual,sub.line) for m in models}
        reports[str(year)]['market_reference']={'mae':round(float((sub.line-sub.actual).abs().mean()),3)}
    locks=json.loads(args.locks.read_text())['records'];finals={x['game_id']:x for x in json.loads(args.finals.read_text())['rows']};out=[]
    for l in locks:
        r=finals.get(l['game_id'])
        if not r or l.get('lock_status')!='official' or l.get('dk_total') is None:continue
        if any(r.get(k)!=l.get(k) for k in ['dk_total','forecast_at_utc','dk_at_utc']):continue
        if not l.get('forecast_at_utc') or not l.get('dk_at_utc') or max(pd.Timestamp(l[k]) for k in ['forecast_at_utc','dk_at_utc'])>=pd.Timestamp(l['kickoff_utc']):continue
        card=l.get('game_ml_card_evidence',{}).get('game_total',{}); selected=card.get('selected',{}).get('model')
        ml=card.get('predictions',{}).get(selected)
        # Require immutable ML lineage and pre-kickoff publication.
        if not (card.get('published_at_utc') and card.get('generated_at_utc') and card.get('source_forecast_at_utc')==l['forecast_at_utc'] and card.get('kickoff_utc')==l['kickoff_utc'] and max(pd.Timestamp(card[k]) for k in ['published_at_utc','generated_at_utc'])<pd.Timestamp(l['kickoff_utc'])): ml=None
        out.append(dict(id=l['game_id'],line=l['dk_total'],regular=l['projected_total'],ml=ml,actual=r['home_score']+r['away_score'],week=l['week'],lock_at=l['captured_at_utc']))
    a=pd.DataFrame(out).merge(f.drop(columns=['line','actual','week']),on='id',how='left')
    if args.weather:
        wx={}
        cutoffs=dict(zip(a.id,a.lock_at))
        for w in json.loads(args.weather.read_text())['snapshots']:
            if w.get('status')!='forecast' or not w.get('captured_at_utc') or not w.get('kickoff_utc'):continue
            if w['game_id'] not in cutoffs or pd.Timestamp(w['captured_at_utc'])>pd.Timestamp(cutoffs[w['game_id']]) or pd.Timestamp(w['captured_at_utc'])>=pd.Timestamp(w['kickoff_utc']):continue
            if w['game_id'] not in wx or w['captured_at_utc']>wx[w['game_id']]['captured_at_utc']:wx[w['game_id']]=w
        import re
        def wind(w):
            r=re.findall(r'\d+',str(w.get('wind_speed')))
            return max(map(int,r)) if r else np.nan
        a['rain']=a.id.map(lambda id: wx[id].get('precipitation_probability') if id in wx else np.nan)
        a['wind']=a.id.map(lambda id: wind(wx[id]) if id in wx else np.nan)
    result={'method':'Strict prior-week NFLverse player-box aggregate and season scoring context, 2023-24 diagnostic and 2025-26 holdouts; fixed ridge alpha100. Historical lines only grade, not model inputs; not verified DK. Exact official frozen quote checks and finals separate. Player box aggregate counts approximate offensive opportunity; fixed dome indicator only; observed retractable roof position excluded from prediction; weather merely audit; no current injuries. Base is a research EPA proxy, not live V2.','historical':reports,'official':{}}
    for key in ['regular','ml']:
        def report(b):
            b=b.dropna(subset=[key]);return {key:metric(b[key],b.actual,b.line)}
        b=a.dropna(subset=[key]); d=report(b);d['market_mae']=round(float((b.line-b.actual).abs().mean()),3)
        d['line_bands']={k:report(z) for k,z in [('<=42',b[b.line<=42]),('42-47',b[(b.line>42)&(b.line<=47)]),('>47',b[b.line>47])]}
        # 25% and 50% overlay of purely prior-week candidate residual versus proxy; exact quote retained for hit evaluation.
        for m in models[1:]:
            for factor in [.25,.5]:
                x=b.dropna(subset=[m,'base']); d[f'{m}_overlay_{factor}']=metric(x[key]+factor*(x[m]-x.base),x.actual,x.line);d[f'{m}_baseline_{factor}']=metric(x[key],x.actual,x.line)
        d['pace_bands']={k:report(z) for k,z in [('<=62',b[b.pace<=62]),('>62',b[b.pace>62])] if len(z)}
        d['game_script_bands']={k:report(z) for k,z in [('<=3 point prior scoring gap',b[b.scripted<=3]),('>3 point gap',b[b.scripted>3])] if len(z)}
        if args.weather:d['pregame_weather_bands']={k:report(z) for k,z in [('rain_probability_50_plus',b[b.rain>=50]),('rain_probability_below_50',b[b.rain<50]),('wind_15_plus',b[b.wind>=15]),('wind_below_15',b[b.wind<15])] if len(z)}
        d['roof_bands']={k:report(z) for k,z in b.groupby('roof') if len(z)}
        # Market shrink requires exact quote already available at lock. Positive scalar shrink cannot flip sides; use a fixed scoring-environment correction that can.
        d['50pct_quote_shrink']=metric((b[key]+b.line)/2,b.actual,b.line)
        x=b[b.week>=14].dropna(subset=['ridge_joint','base']);d['weeks14_16']={**report(x),'ridge_joint_overlay_0.5':metric(x[key]+0.5*(x.ridge_joint-x.base),x.actual,x.line)}
        result['official'][key]=d
    args.output.write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':main()
