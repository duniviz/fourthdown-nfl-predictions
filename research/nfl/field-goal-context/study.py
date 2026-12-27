"""Prior-completed-week-only NFL field goal and kicker research. No model deployment."""
import argparse,json,math
from collections import defaultdict
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
COLS=['game_id','posteam','defteam','play_type','fixed_drive','fixed_drive_result','yardline_100','epa','yards_gained','interception','fumble_lost','field_goal_attempt','field_goal_result','kick_distance','kicker_player_id']
def metric(p,a,line):
    p=np.array(p,float); a=np.array(a,float); line=np.array(line,float); valid=np.isfinite(p)&np.isfinite(a)
    g=valid&np.isfinite(line)&(a!=line)&(p!=line)
    return {"n":int(valid.sum()),"mae":round(float(np.mean(abs(p[valid]-a[valid]))),3),"bias":round(float(np.mean(p[valid]-a[valid])),3),"hits":int(((p-line)*(a-line)>0)[g].sum()),"misses":int(g.sum()-((p-line)*(a-line)>0)[g].sum()),"push":int((valid&(a==line)).sum()),"no_pick":int((valid&(p==line)&(a!=line)).sum())} if valid.any() else {"n":0}
def bucket(d):return 0 if d<40 else 1 if d<50 else 2 if d<55 else 3
def aggregate(p):
    data={}
    for (g,t),x in p.groupby(['game_id','posteam']):
        x=x[x.defteam.notna()]; plays=x[x.play_type.isin(['run','pass'])]
        if len(plays)<20:continue
        # Real offensive drives require a scrimmage or FG play; exclude kickoff-only drives.
        q=x[x.play_type.isin(['run','pass','field_goal','punt','qb_spike','qb_kneel'])&x.fixed_drive.notna()]
        drv=q.groupby('fixed_drive').agg(yards=('yardline_100','min'),result=('fixed_drive_result','first'))
        if len(drv)<4:continue
        # Non-TD drive reaches FG territory (44 yards to goal roughly a 61-yard kick).
        stall=((drv.yards<=44)&(drv.result!='Touchdown')&drv.result.notna()).sum()
        f=x[(x.play_type=='field_goal')&(x.field_goal_attempt==1)&x.kick_distance.between(10,75)&x.field_goal_result.isin(['made','missed','blocked'])].copy()
        fgs=[(bucket(d),int(r=='made'),k if isinstance(k,str) else None) for d,r,k in zip(f.kick_distance,f.field_goal_result,f.kicker_player_id)]
        # Prior driving/stalling/FG patterns, prior kicker results only.
        v=np.array([len(drv),len(plays),plays.epa.mean(),plays.yards_gained.mean(),(plays.interception.fillna(0)+plays.fumble_lost.fillna(0)).sum(),len(fgs),stall,sum(m for _,m,_ in fgs),sum(drv.result=='Touchdown')])
        if not np.isfinite(v).all():continue
        data[(g,t)]=(v,fgs)
    return data
def build(s,data):
    state=defaultdict(list); league_fgs=np.zeros((2,4,2)); kicker=defaultdict(lambda:np.zeros(2)); last_kicker={}; team_dist=defaultdict(lambda:np.zeros(4)); recent_league=np.zeros((2,4,2)); recent_kicker=defaultdict(lambda:np.zeros(2)); recent_dist=defaultdict(lambda:np.zeros(4)); last_year=None; hist_total=[]; rows=[]; coverage=defaultdict(int)
    prior_make=np.array([.92,.81,.68,.5])
    def rates(dome,source):
        counts=source.sum(axis=0)
        allrate=(counts[:,1]+20*prior_make)/(counts[:,0]+20)
        v=source[dome]
        return (v[:,1]+30*allrate)/(v[:,0]+30)
    for (year,week),block in s.groupby(['season','week'],sort=True):
        if last_year is not None and year!=last_year:
            recent_league*=.5
            for v in recent_kicker.values():v*=.5
            for v in recent_dist.values():v*=.5
        last_year=year
        gmean=float(np.mean(hist_total[-100:])) if len(hist_total)>=30 else 44.
        def team_state(t):
            hist=state[t][-12:]
            if len(hist)<3:return None
            w=np.array([2**(-(len(hist)-i-1)/5)*(1 if e[0]==year else .55) for i,e in enumerate(hist)])
            v=np.array([e[1] for e in hist])
            # [points for/allowed, 9 offense metrics, 9 defensive]
            ref=np.array([gmean/2,gmean/2]+[11,63,0,5.5,1.3,2,3,1.7,2.5]*2)
            return (np.sum(v*w[:,None],axis=0)+3*ref)/(w.sum()+3)
        pending=[]
        for g in block.itertuples():
            h,a=g.home_team,g.away_team; H,A=team_state(h),team_state(a)
            dome=int(g.roof=='dome') # do not use observed wind or open/closed retractable roof.
            gp=rates(dome,league_fgs); recent_gp=rates(dome,recent_league)
            def side(t,X,Y):
                # X offense and Y defense. Prior-only competition and pace context.
                xf=X[2:11]; yd=Y[11:20]
                drives=(xf[0]+yd[0])/2
                probs=(xf[5]/xf[0]+yd[5]/yd[0])/2
                stall=(xf[6]/xf[0]+yd[6]/yd[0])/2
                attempts=drives*probs
                base=[X[0],Y[1],xf[0],yd[0],xf[1],yd[1],xf[2],yd[2],xf[3],yd[3],xf[4],yd[4],xf[8],yd[8]]
                opportunity=[attempts,stall,xf[5],yd[5],xf[6],yd[6]]
                # Distance distribution and expected make rate using only attempts known before this week.
                counts=team_dist[t]
                lc=league_fgs.sum(axis=0)[:,0]; ldist=(lc+np.array([8,5,3,2]))/(lc.sum()+18)
                dist=(counts+16*ldist)/(counts.sum()+16)
                expected=float(np.dot(dist,gp))
                k=last_kicker.get(t); kn,ks=kicker[k] if k else (0.,0.)
                adj=ks/(kn+40)
                p=float(np.clip(expected+adj,.05,.98))
                range_features=[expected,dist[2]+dist[3],attempts*expected*3,xf[7],yd[7]]
                kicker_features=[p,attempts*p*3,adj,min(kn,50)/50]
                rc=recent_league.sum(axis=0)[:,0]; rl=(rc+np.array([8,5,3,2]))/(rc.sum()+18); rt=recent_dist[t]; rd=(rt+16*rl)/(rt.sum()+16)
                re=float(np.dot(rd,recent_gp)); rn,rs=recent_kicker[k] if k else (0.,0.); ra=rs/(rn+40); rp=float(np.clip(re+ra,.05,.98))
                recent_range=[re,rd[2]+rd[3],attempts*re*3,xf[7],yd[7]]; recent_k=[rp,attempts*rp*3,ra,min(rn,50)/50]
                return base,opportunity,range_features,kicker_features,recent_range,recent_k,bool(k)
            if H is not None and A is not None:
                hs,as_=side(h,H,A),side(a,A,H)
                common=[gmean,week,int(g.div_game==1),dome,float(g.home_rest-g.away_rest)]
                def join(z):return z[0]+common+[1 if z is hs else 0]
                # Score predictions separately; summed total. Matched same baseline and candidates.
                e=dict(id=g.game_id,season=year,week=week,actual=g.home_score+g.away_score,line=g.total_line,hs=g.home_score,as_=g.away_score,prior_kicker_home=last_kicker.get(h),prior_kicker_away=last_kicker.get(a))
                for label,parts in {'base':(0,),'opportunity':(0,1),'range':(0,1,2),'kicker':(0,1,2,3),'recent_range':(0,1,4),'recent_kicker':(0,1,4,5)}.items():
                    e[label+'_h']=sum((hs[i] for i in parts),[])+common+[1]
                    e[label+'_a']=sum((as_[i] for i in parts),[])+common+[0]
                rows.append(e);coverage['pregame_kicker_continuity_proxy']+=int(hs[6])+int(as_[6]);coverage['predicted_teams']+=2
            if (g.game_id,h) not in data or (g.game_id,a) not in data:continue
            hh,hf=data[g.game_id,h];aa,af=data[g.game_id,a]
            pending.append((h,year,np.r_[g.home_score,g.away_score,hh,aa],hf,dome,gp,recent_gp));pending.append((a,year,np.r_[g.away_score,g.home_score,aa,hh],af,dome,gp,recent_gp))
        # Update AFTER all games in week evaluated; same-week games never enter.
        for t,year,v,fgs,dome,gp,recent_gp in pending:
            state[t].append((year,v))
            kick_ids=[]
            for b,m,k in fgs:
                league_fgs[dome,b]+=[1,m]; team_dist[t][b]+=1;recent_league[dome,b]+=[1,m];recent_dist[t][b]+=1;coverage['verified_attempts']+=1
                if k:
                    kicker[k]+=[1,m-gp[b]];recent_kicker[k]+=[1,m-recent_gp[b]];kick_ids.append(k);coverage['kicker_id_attempts']+=1
            if kick_ids:last_kicker[t]=max(set(kick_ids),key=lambda k:(kick_ids.count(k),k))
        hist_total.extend((block.home_score+block.away_score).tolist())
    return pd.DataFrame(rows),dict(coverage)
def replay(f):
    models=['base','opportunity','range','kicker','recent_range','recent_kicker']
    for (yr,w),test in f.groupby(['season','week'],sort=True):
        train=f[(f.season<yr)|((f.season==yr)&(f.week<w))]
        if len(train)<250:continue
        for m in models:
            x=np.vstack([train[m+'_h'].tolist(),train[m+'_a'].tolist()]); y=np.r_[train.hs,train.as_]
            reg=make_pipeline(StandardScaler(),Ridge(alpha=100));reg.fit(x,y)
            f.loc[test.index,m]=reg.predict(test[m+'_h'].tolist())+reg.predict(test[m+'_a'].tolist())
    return f.dropna(subset=models),models
def official(f,models,cache,schedule):
    locks=json.loads((cache/'game-official-pregame-locks.json').read_text())['records']; finals={x['game_id']:x for x in json.loads((cache/'game-official-results.json').read_text())['rows']}
    out=[]
    for l in locks:
        r=finals.get(l['game_id'])
        if not r or l.get('lock_status')!='official' or l.get('dk_total') is None:continue
        if any(r.get(k)!=l.get(k) for k in ['dk_total','forecast_at_utc','dk_at_utc']):continue
        try:
            if not all(l.get(k) for k in ['forecast_at_utc','dk_at_utc','kickoff_utc']):continue
            if max(pd.Timestamp(l[k]) for k in ['forecast_at_utc','dk_at_utc'])>=pd.Timestamp(l['kickoff_utc']):continue
        except Exception:continue
        sr=schedule[schedule.game_id==l['game_id']]
        if len(sr)!=1:continue
        sr=sr.iloc[0]
        try:
            scheduled=pd.Timestamp(sr.gameday+' '+sr.gametime,tz='America/New_York').tz_convert('UTC')
            if scheduled!=pd.Timestamp(l['kickoff_utc']) or sr.home_team!=r['home'] or sr.away_team!=r['away'] or sr.home_score!=r['home_score'] or sr.away_score!=r['away_score']:continue
        except Exception:continue
        card=l.get('game_ml_card_evidence',{}).get('game_total',{});selected=card.get('selected',{}).get('model');ml=card.get('predictions',{}).get(selected)
        if not (card.get('published_at_utc') and card.get('generated_at_utc') and card.get('source_forecast_at_utc')==l['forecast_at_utc'] and card.get('kickoff_utc')==l['kickoff_utc'] and max(pd.Timestamp(card[k]) for k in ['published_at_utc','generated_at_utc'])<pd.Timestamp(l['kickoff_utc'])):ml=None
        out.append(dict(id=l['game_id'],line=l['dk_total'],regular=l['projected_total'],ml=ml,actual=r['home_score']+r['away_score']))
    a=pd.DataFrame(out).merge(f[['id']+models],on='id',how='inner',validate='one_to_one')
    result={}
    for k in ['regular','ml']:
        b=a.dropna(subset=[k]);result[k]={"baseline":metric(b[k],b.actual,b.line)}
        for m in models[1:]:
            for factor in [.25,.5,1.]:
                result[k][m+'_overlay_'+str(factor)]=metric(b[k]+factor*(b[m]-b.base),b.actual,b.line)
    return result
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--cache',type=Path,required=True);ap.add_argument('--output',type=Path,required=True);ap.add_argument('--predictions-output',type=Path);a=ap.parse_args()
    s=pd.read_parquet(a.cache/'schedule.parquet');s=s[(s.season.between(2018,2026))&(s.game_type=='REG')&s.home_score.notna()&s.away_score.notna()&(s.gameday<'2026-12-27')].copy()
    blocks=s.groupby(['season','week']).gameday.agg(['min','max'])
    if (blocks['min']<=blocks['max'].shift()).any():raise ValueError('Overlapping week dates')
    data={}; trend={}; matched_trend={}
    for year in range(2018,2027):
        p=pd.read_parquet(a.cache/f'pbp-{year}.parquet',columns=COLS)
        valid=s[s.season==year]
        p=p[p.game_id.isin(valid.game_id)]
        def kick_trend(z):
            d=z[(z.play_type=='field_goal')&(z.field_goal_attempt==1)&z.kick_distance.between(10,75)&z.field_goal_result.isin(['made','missed','blocked'])].copy()
            d['made']=(d.field_goal_result=='made');d['bucket']=d.kick_distance.map(bucket)
            return {'games':len(valid),'attempts':len(d),'attempts_per_game':round(len(d)/len(valid),3),'distance_buckets':{str(b):{'attempts':len(v),'made':int(v.made.sum()),'make_rate':round(float(v.made.mean()),4)} for b,v in d.groupby('bucket')}}
        trend[str(year)]=kick_trend(p)
        mapping=valid.set_index('game_id')
        home=p.game_id.map(mapping.home_team);away=p.game_id.map(mapping.away_team)
        p=p[((p.posteam==home)&(p.defteam==away))|((p.posteam==away)&(p.defteam==home))]
        matched_trend[str(year)]=kick_trend(p)
        data.update(aggregate(p))
    f,c=build(s,data);f,models=replay(f)
    if a.predictions_output:
        f[["id","season","week","actual","line"]+models].to_csv(a.predictions_output,index=False,float_format="%.6f")
    reports={str(year):{m:metric(z[m],z.actual,z.line) for m in models} for year,z in f.groupby('season') if year>=2022}
    for year,z in f.groupby('season'):
        if year>=2022:reports[str(year)]['market_reference']=metric(z.line,z.actual,z.line)
    result={"study":"Prior-week field-goal opportunity, range and kicker context","research_only":True,"production_changed":False,"cutoff":"2026-12-27 exclusive","source":"Free nflverse schedule and play-by-play release 2018–26; exact saved DK official forecasts evaluated separately","schedule_games":len(s),"matched_team_games":len(data),"coverage":c,"descriptive_kick_trend":trend,"matched_team_kick_trend":matched_trend,"historical":reports,"official":official(f,models,a.cache,s),"method":"Identical walk-forward pooled home/away Ridge score baseline (alpha=100), then nested FG attempts/stalled drive, expected make probability/distance and last prior kicker residual features, including separate recent variants that decay each previous season by 50%. All features use earlier completed weeks only, with fixed weights/shrinkage. Fixed dome only, no observed weather or current kicker. Schedule market lines grading only, not verified DK; official saved forecasts evaluated using exact lock lineage and residual overlays. No selected live promotion.","limitations":["Prior kicker continuity proxy is not verified current starter","Observed future weather and retractable roof position excluded; no hindsight","All attacking/defensive field-goal rates from earlier games","Stalled drive defined as non-touchdown drive reaching opponent 44 (roughly 61 yard attempt); not necessarily viable attempt","Historical schedule markets are not proven DK pregame quotes","Exact saved-line candidate overlays are retrospective, not frozen candidate predictions"]}
    a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
if __name__=='__main__':main()
