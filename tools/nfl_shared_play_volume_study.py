"""Research-only prior-week offensive volume study; conditional observed opportunities for player evaluation."""
import argparse,json
from pathlib import Path
from collections import defaultdict
import numpy as np,pandas as pd
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error
COL=['game_id','posteam','defteam','play_type','pass_attempt','rush_attempt','sack','qb_kneel','qb_spike','epa','yards_gained','score_differential','qtr','passer_player_id','rusher_player_id','receiver_player_id','passing_yards','rushing_yards','receiving_yards','complete_pass','pass_touchdown','rush_touchdown']
METS={'pass':('passing_yards','attempts','completions','passing_tds'),'rush':('rushing_yards','carries','rushing_tds'),'rec':('receiving_yards','targets','receptions','receiving_tds')}
def avg(h,year,default):
    if not h:return np.asarray(default,float)
    h=h[-12:]; v=np.array([x[1] for x in h]); w=np.array([.85**(len(h)-j-1)*(.5 if x[0]!=year else 1) for j,x in enumerate(h)])
    return (v*w[:,None]).sum(0)/w.sum()
def group(p,role):
    key={'pass':'passer_player_id','rush':'rusher_player_id','rec':'receiver_player_id'}[role]
    x=p[p[key].notna()].copy()
    if role=='pass':x=x[(x.pass_attempt==1)&(x.sack!=1)];x['yards']=x.passing_yards.fillna(0);x['cnt']=1;x['comp']=x.complete_pass.fillna(0);x['td']=x.pass_touchdown.fillna(0)
    elif role=='rush':x=x[x.rush_attempt==1];x['yards']=x.rushing_yards.fillna(0);x['cnt']=1;x['td']=x.rush_touchdown.fillna(0)
    else:x=x[(x.pass_attempt==1)&(x.sack!=1)];x['yards']=x.receiving_yards.fillna(0);x['cnt']=1;x['comp']=x.complete_pass.fillna(0);x['td']=x.pass_touchdown.fillna(0)
    cols=['yards','cnt']+ ([] if role=='rush' else ['comp'])+['td']
    return x.groupby(['game_id','posteam',key])[cols].sum().reset_index().rename(columns={key:'pid'})
def run(data):
    s=pd.read_parquet(data/'schedule.parquet').query("season>=2018 and game_type=='REG'").dropna(subset=['home_score','away_score']).sort_values(['season','week','game_id'])
    plays=[];prs=defaultdict(list)
    for yr in range(2018,2027):
        p=pd.read_parquet(data/f'pbp-{yr}.parquet',columns=COL)
        p=p[p.game_id.isin(s.game_id)&p.posteam.notna()&p.defteam.notna()&p.play_type.isin(['pass','run','qb_kneel','qb_spike'])].copy()
        p['snaps']=1;p['passes']=((p.pass_attempt==1)&(p.sack!=1)).astype(int);p['rushes']=(p.rush_attempt==1).astype(int);p['neutral']=((p.score_differential.abs()<=8)&(p.qtr<=3)).astype(int);p['neutral_pass']=p.neutral*p.passes
        a=p.groupby(['game_id','posteam']).agg(plays=('snaps','sum'),passes=('passes','sum'),rushes=('rushes','sum'),epa=('epa','mean'),yp=('yards_gained','mean'),neutral=('neutral','sum'),neutral_pass=('neutral_pass','sum')).reset_index()
        a['passrate']=a.passes/a.plays;a['rushrate']=a.rushes/a.plays;a['neutralrate']=a.neutral_pass/a.neutral.clip(lower=1)
        plays.append(a)
        for role in METS:prs[role].append(group(p,role))
    ag=pd.concat(plays).set_index(['game_id','posteam']);pg={r:pd.concat(fr).groupby(['game_id','posteam']) for r,fr in prs.items()}
    th=defaultdict(list);ph=defaultdict(list);data_rows=[];players=[]
    # team state: points scored/allowed, plays, pass/rush rate, EPA, YPP, neutral rate for offense + defense
    default=[22,22,63,.55,.41,0,5.5,.55,63,.55,.41,0,5.5,.55]
    for (year,week),block in s.groupby(['season','week']):
        pending=[]; pp=[]
        for g in block.itertuples():
            if (g.game_id,g.home_team) not in ag.index or (g.game_id,g.away_team) not in ag.index:continue
            home,away=g.home_team,g.away_team
            stats={t:ag.loc[(g.game_id,t)] for t in [home,away]}
            scores={home:g.home_score,away:g.away_score}
            for t,o in [(home,away),(away,home)]:
                x,y=stats[t],stats[o]; X,Y=avg(th[t],year,default),avg(th[o],year,default)
                priorplays=(X[2]+Y[8])/2
                # estimate pace using simple, modest blend of own pace and opponent allowed; neutral situation and score differential help pass mix.
                ppct=(X[3]*.65+Y[9]*.35); rpct=(X[4]*.65+Y[10]*.35)
                base=[X[0],Y[1],X[5],Y[11],X[6],Y[12],float(t==home),g.week]
                extra=[X[2],Y[8],priorplays,ppct,rpct,X[7],Y[13],priorplays*ppct,priorplays*rpct,(X[0]-Y[0])]
                if len(th[t])>=3 and len(th[o])>=3:
                    data_rows.append(dict(game_id=g.game_id,year=year,week=week,home=t==home,actual=scores[t],line=g.total_line,marginline=g.spread_line,base=base,extra=extra,plays=x.plays,pace=priorplays,ownpace=X[2],pass_actual=x.passes,pass_est=priorplays*ppct,rush_actual=x.rushes,rush_est=priorplays*rpct))
                for role,gr in pg.items():
                    if (g.game_id,t) not in gr.groups:continue
                    cols=METS[role]; teamvol=float(x.rushes if role=='rush' else x.passes); teamvol=max(teamvol,1)
                    expected=priorplays*(rpct if role=='rush' else ppct)
                    rawbase=X[2]*(X[4] if role=='rush' else X[3])
                    for a in gr.get_group((g.game_id,t)).itertuples():
                        vals=np.array([getattr(a,c) for c in ['yards','cnt']+([] if role=='rush' else ['comp'])+['td']],float)
                        h=ph[(a.pid,role)]
                        if len(h)>=3 and len(th[t])>=3 and len(th[o])>=3:
                            # player averages under recent actual usage versus estimated share of prior team volume.
                            v=avg(h,year,np.r_[vals,teamvol]); b=v[:-1]; denom=max(v[-1],1)
                            mult=np.clip(expected/denom,.65,1.35)
                            for j,c in enumerate(cols):
                                players.append((g.game_id,year,week,a.pid,role,c,float(vals[j]),float(b[j]),float(b[j]*mult),float(b[j]*np.clip(rawbase/denom,.65,1.35)),float(mult)))
                        pp.append(((a.pid,role),year,np.r_[vals,teamvol]))
                k=['plays','passrate','rushrate','epa','yp','neutralrate'];pending.append((t,year,np.r_[scores[t],scores[o],x[k].values.astype(float),y[k].values.astype(float)]))
        for t,y,v in pending:th[t].append((y,v))
        for t,y,v in pp:ph[t].append((y,v))
    return pd.DataFrame(data_rows),pd.DataFrame(players,columns=['game_id','year','week','pid','role','market','actual','base','volume','ownvolume','multiplier'])
def summarize(rows,preds):
    act=rows.actual.to_numpy(); return {k:round(float(np.mean(abs(v-act))),4) for k,v in preds.items()}
def evaluate(t,p):
    result={'method':'2018 warm-up; team ridge trained through 2022, 2023 tuning, untouched 2024–26; player prior appearances >=3, evaluated only when recorded opportunity. PBP defined scrimmage plays, includes kneels/spikes. No confirmed starter or odds assumptions. Team baseline is point/EPA/YPP proxy, not deployed model.'}
    train=t.year<=2022; fx=np.stack(t.base); ex=np.stack(t.extra); p0=make_pipeline(StandardScaler(),Ridge(alpha=30)).fit(fx[train],t.actual[train]).predict(fx); p1=make_pipeline(StandardScaler(),Ridge(alpha=30)).fit(np.c_[fx,ex][train],t.actual[train]).predict(np.c_[fx,ex]); t['base_pred']=p0;t['vol_pred']=p1
    blends=[0,.25,.5,.75,1]; tune=t.year==2023; best=min(blends,key=lambda b:mean_absolute_error(t.actual[tune],p0[tune]*(1-b)+p1[tune]*b));t['chosen']=t.base_pred*(1-best)+t.vol_pred*best
    teams={}
    for yr in [2023,2024,2025,2026]:
        q=t[t.year==yr]; z=q.pivot(index='game_id',columns='home',values=['actual','base_pred','vol_pred','chosen']); z=z.dropna(); total=q.groupby('game_id').first().reindex(z.index).line.to_numpy(); actual=z.actual.sum(axis=1); a=z.actual[True]-z.actual[False]; ts={}
        for name in ['base_pred','vol_pred','chosen']:
            pred=z[name].sum(axis=1); m=z[name][True]-z[name][False]; v=(actual!=total)&total.notna() if isinstance(total,pd.Series) else (actual.to_numpy()!=total)&np.isfinite(total)
            ts[name]={'team_mae':round(mean_absolute_error(q.actual,q[name]),3),'total_mae':round(mean_absolute_error(actual,pred),3),'winner_hits':int(((m*a)>0).sum()),'winner_n':int((a!=0).sum()),'overunder_hits':int((((pred-total)*(actual-total))>0)[v].sum()),'ou_n':int(v.sum())}
        teams[yr]={'n':len(z),'own_play_mae':round(mean_absolute_error(q.plays,q.ownpace),3),'play_mae':round(mean_absolute_error(q.plays,q.pace),3),'pass_mae':round(mean_absolute_error(q.pass_actual,q.pass_est),3),'rush_mae':round(mean_absolute_error(q.rush_actual,q.rush_est),3),'metrics':ts}
    result['team_blend']=best;result['teams']=teams; result['players']={}
    for m,grp in p.groupby('market'):
        q=grp[grp.year==2023]; best=min(blends,key=lambda b:mean_absolute_error(q.actual,q.base*(1-b)+q.volume*b));metrics={}
        for yr in [2023,2024,2025,2026]:
            q=grp[grp.year==yr];metrics[yr]={'n':len(q),**summarize(q,{'base':q.base,'matchup_volume':q.volume,'own_volume':q.ownvolume,'selected':q.base*(1-best)+q.volume*best})}
        result['players'][m]={'blend':best,'metrics':metrics}
    return result
def replay(p,r,weekly,players):
    """Apply 2023-selected multipliers to immutable paired locks as counterfactual, not frozen forecasts."""
    import re
    norm=lambda x: re.sub(r'[^a-z0-9]','',str(x).lower())
    roster=pd.read_csv(players,low_memory=False).dropna(subset=['gsis_id','display_name'])
    nameids=defaultdict(set)
    for row in roster.itertuples():
        nameids[norm(row.display_name)].add(row.gsis_id)
    q=p[p.year==2026].set_index(['game_id','pid','market'])
    rows=[]; exclusion=defaultdict(int)
    for w in json.loads(weekly.read_text())['weeks']:
        if w['season']!=2026:continue
        for market in w['markets']:
            m=market['market']
            if m not in r['players']:continue
            for d in market.get('details',[]):
                if d.get('evidence_source')!='official_lock' or d.get('dk_line') is None:continue
                ids=nameids[norm(d['label'])]
                if len(ids)!=1:exclusion['ambiguous_name']+=1;continue
                k=(d['game_id'],next(iter(ids)),m)
                if k not in q.index:exclusion['no_opportunity_or_prior_history']+=1;continue
                a=q.loc[k]
                if isinstance(a,pd.DataFrame) or abs(float(a.actual)-float(d['actual']))>1e-8:exclusion['actual_mismatch']+=1;continue
                b=r['players'][m]['blend']
                fac=1-b+b*a.multiplier
                rows.append(dict(market=m,actual=d['actual'],line=d['dk_line'],regular=d['regular'],ml=d['ml'],adjusted_regular=d['regular']*fac,adjusted_ml=d['ml']*fac))
    z=pd.DataFrame(rows);out={}
    for m,g in z.groupby('market'):
        pushes=int((g.actual==g.line).sum()); g=g[g.actual!=g.line]
        results={}
        for name in ['regular','ml','adjusted_regular','adjusted_ml']:
            results[name]={'mae':round(mean_absolute_error(g.actual,g[name]),3),'hits':int(((g.actual-g.line)*(g[name]-g.line)>0).sum()),'decisions':int((g[name]!=g.line).sum())}
        common={}
        for name in ['regular','ml']:
            adj='adjusted_'+name; v=g[(g[name]!=g.line)&(g[adj]!=g.line)]
            common[name]={'n':len(v),'original_hits':int(((v.actual-v.line)*(v[name]-v.line)>0).sum()),'adjusted_hits':int(((v.actual-v.line)*(v[adj]-v.line)>0).sum())}
        out[m]={'n':len(g),'pushes':pushes,'results':results,'common_decisions':common}
    return dict(method='Matched immutable official locks, unique roster display name and exact actual PBP equality; applies selected volume factor counterfactually to original regular/ML projections. Not a prospectively frozen challenger or all markets.',excluded=dict(exclusion),markets=out)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--data',type=Path,required=True);ap.add_argument('--out',type=Path,required=True);ap.add_argument('--weekly',type=Path);ap.add_argument('--players',type=Path);args=ap.parse_args();t,p=run(args.data);r=evaluate(t,p);
    if args.weekly and args.players:r['replay']=replay(p,r,args.weekly,args.players)
    args.out.write_text(json.dumps(r,indent=2));print(json.dumps(r,indent=2))
