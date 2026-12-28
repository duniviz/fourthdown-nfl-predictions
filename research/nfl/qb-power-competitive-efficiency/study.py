"""Research only: season-forward NFL QB-adjusted ratings and competitive-play efficiency.

Sources: nflverse schedule and play-by-play, CC BY 4.0. No target-week plays or
target-game quarterback identity. Prior-week primary QB is a proxy, not a confirmed starter.
"""
import argparse, hashlib, json, math
from collections import defaultdict
from pathlib import Path
from datetime import datetime,timedelta
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge, LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.metrics import brier_score_loss
from threadpoolctl import threadpool_limits

TEAMS={'OAK':'LV','LAR':'LA','JAC':'JAX','WSH':'WAS'}
BASE=['pf','pa','epa','success','plays','pass_rate','pass_epa','rush_epa','def_epa','def_success','def_pass_epa','def_rush_epa','red','cpoe']
COMP=['epa','success','pass_epa','rush_epa','def_epa','def_success','def_pass_epa','def_rush_epa']
VARIANTS=['baseline','qb_power','competitive','both']
def norm(x): return TEAMS.get(x,x)
def finite(x):return x is not None and pd.notna(x) and np.isfinite(x)
def qb_value(qb_stats,pid):
    if pid is None:return 0.
    n,epa=qb_stats.get(pid,(0,0.))
    # EPA above conservative league prior; bounded points per 32 dropbacks.
    return float(np.clip(32*(epa-.05*n)/(n+150),-7,7))
def qb_power_update(rating_home,rating_away,actual_margin,home_qb,away_qb,hfa):
    error=float(np.clip(actual_margin,-28,28))-(rating_home-rating_away+hfa+home_qb-away_qb)
    return rating_home+.09*error,rating_away-.09*error

def load(cache):
    sched=pd.read_csv(cache/'schedule.csv',low_memory=False)
    sched=sched[sched.game_type.eq('REG')&sched.season.between(2018,2026)&sched.home_score.notna()&sched.away_score.notna()].copy()
    sched.home_team=sched.home_team.map(norm);sched.away_team=sched.away_team.map(norm)
    meta=sched.set_index('game_id').to_dict('index')
    obs={};coverage={}
    cols=['game_id','posteam','defteam','play_type','epa','success','cpoe','yardline_100','qb_dropback','passer_player_id','rusher_player_id','wp','total_home_score','total_away_score','qb_kneel','qb_spike','qb_scramble']
    for y in range(2018,2027):
        raw=pd.read_parquet(cache/f'pbp-{y}.parquet',columns=cols)
        raw.posteam=raw.posteam.map(norm);raw.defteam=raw.defteam.map(norm)
        complete=set()
        for gid,g in raw.groupby('game_id'):
            s=meta.get(gid)
            if s and (g.total_home_score.max(),g.total_away_score.max())==(s['home_score'],s['away_score']) and {s['home_team'],s['away_team']}.issubset(set(g.posteam)):complete.add(gid)
        df=raw[raw.game_id.isin(complete)&raw.play_type.isin(['pass','run'])&raw.epa.notna()&raw.qb_kneel.ne(1)&raw.qb_spike.ne(1)].copy()
        df['pass_flag']=df.play_type.eq('pass').astype(float)
        df['red']=df.yardline_100.le(20).astype(float)
        df['pass_epa']=df.epa.where(df.play_type.eq('pass'));df['rush_epa']=df.epa.where(df.play_type.eq('run'))
        df['qb']=df.passer_player_id.where(df.passer_player_id.notna(),df.rusher_player_id.where(df.qb_scramble.eq(1)))
        competitive=df[df.wp.between(.10,.90)]
        metrics={'epa':('epa','mean'),'success':('success','mean'),'plays':('epa','size'),'pass_rate':('pass_flag','mean'),'pass_epa':('pass_epa','mean'),'rush_epa':('rush_epa','mean'),'red':('red','mean'),'cpoe':('cpoe','mean')}
        for key,g in df.groupby(['game_id','posteam']):
            gid,t=key;s=meta[gid];opp=s['away_team'] if t==s['home_team'] else s['home_team']
            if t not in (s['home_team'],s['away_team']):continue
            if not g.defteam.eq(opp).all():continue
            qb=g[g.qb_dropback.eq(1)&g.qb.notna()].groupby('qb').epa.agg(['count','sum'])
            qb_rows={pid:(int(row['count']),float(row['sum'])) for pid,row in qb.iterrows()}
            primary=max(qb_rows,key=lambda p:qb_rows[p][0]) if qb_rows else None
            row={k:float(len(g[col]) if met=='size' else getattr(g[col],met)()) for k,(col,met) in metrics.items()}
            h=t==s['home_team'];row.update(pf=float(s['home_score'] if h else s['away_score']),pa=float(s['away_score'] if h else s['home_score']),qb_rows=qb_rows,primary=primary)
            obs[(gid,t)]=row
        compagg=competitive.groupby(['game_id','posteam']).agg(epa=('epa','mean'),success=('success','mean'),pass_epa=('pass_epa','mean'),rush_epa=('rush_epa','mean'),n=('epa','size'),pass_n=('pass_epa','count'),rush_n=('rush_epa','count')).to_dict('index')
        for gid in complete:
            s=meta[gid]
            h,a=s['home_team'],s['away_team']
            for t,o in [(h,a),(a,h)]:
                if (gid,t) not in obs or (gid,o) not in obs:continue
                r=obs[gid,t];opp=obs[gid,o]
                for m in ['epa','success','pass_epa','rush_epa']:r['def_'+m]=opp[m]
                # No imputed zeros for sparse competitive segments.
                for p,u in [('',t),('def_',o)]:
                    z=compagg.get((gid,u),{})
                    if z.get('n',0)>=20 and z.get('pass_n',0)>=5 and z.get('rush_n',0)>=5:
                        for m in ['epa','success','pass_epa','rush_epa']:r['comp_'+p+m]=z[m]
        coverage[str(y)]={'complete_games':len(complete),'plays':len(df),'competitive_plays':len(competitive)}
        print('loaded',y,coverage[str(y)],flush=True)
    return sched,obs,coverage

def features(sched,obs):
    out=[];history=defaultdict(list);rating=defaultdict(float);qrating=defaultdict(float);qstats={};last_qb={}
    year=None
    for (yr,week),games in sched.groupby(['season','week'],sort=True):
        if yr!=year:
            rating=defaultdict(float,{k:v*2/3 for k,v in rating.items()})
            qrating=defaultdict(float,{k:v*2/3 for k,v in qrating.items()})
            qstats={p:(n*.67,e*.67) for p,(n,e) in qstats.items()};last_qb={};year=yr
        for s in games.itertuples(index=False):
            h,a=s.home_team,s.away_team
            if (s.game_id,h) not in obs or (s.game_id,a) not in obs:continue
            parts={}
            for side,t in [('h',h),('a',a)]:
                recent=history[yr,t][-5:]
                if len(recent)<3:continue
                for label,keys in [('base',BASE),('competitive',['comp_'+k for k in COMP])]:
                    vs=[[r.get(k) for r in recent if finite(r.get(k))] for k in keys]
                    if all(len(v)>=3 for v in vs):parts[side,label]=[float(np.mean(v)) for v in vs]
            if not all((side,label) in parts for side in ['h','a'] for label in ['base','competitive']):continue
            if last_qb.get(h) is None or last_qb.get(a) is None:continue
            general=[float(week),float(s.location!='Neutral'),float(s.div_game),float(s.home_rest-s.away_rest),rating[h],rating[a]]
            base=general+parts['h','base']+parts['a','base']
            q=[qrating[h],qrating[a],qb_value(qstats,last_qb[h]),qb_value(qstats,last_qb[a])]
            comp=parts['h','competitive']+parts['a','competitive']
            out.append(dict(game_id=s.game_id,season=int(yr),week=int(week),home=h,away=a,
                kickoff=pd.Timestamp(s.gameday+' '+s.gametime,tz='America/New_York').tz_convert('UTC').isoformat(),
                actual_margin=float(s.home_score-s.away_score),actual_total=float(s.home_score+s.away_score),
                spread=float(s.spread_line) if finite(s.spread_line) else None,total_line=float(s.total_line) if finite(s.total_line) else None,
                baseline=base,qb_power=base+q,competitive=base+comp,both=base+q+comp))
        # All predictions precede any updates for current week. Current game's primary QB is
        # used only to adjust the historical observation, not to predict that game.
        pending=[]
        for s in games.itertuples(index=False):
            h,a=s.home_team,s.away_team;rh=obs.get((s.game_id,h));ra=obs.get((s.game_id,a))
            if not rh or not ra:continue
            hfa=0. if s.location=='Neutral' else 1.7
            margin=float(s.home_score-s.away_score)
            rating[h],rating[a]=qb_power_update(rating[h],rating[a],margin,0.,0.,hfa)
            qrating[h],qrating[a]=qb_power_update(qrating[h],qrating[a],margin,qb_value(qstats,rh['primary']),qb_value(qstats,ra['primary']),hfa)
            for t,r in [(h,rh),(a,ra)]:
                history[yr,t].append(r);last_qb[t]=r['primary'];pending.extend(r['qb_rows'].items())
        for pid,(n,e) in pending:
            pn,pe=qstats.get(pid,(0,0.));qstats[pid]=(pn+n,pe+e)
    return out

def metrics(p,margin,total,a,b,spread,tl):
    nt=a!=0;y=a[nt]>0
    p0=p[nt];sp=np.isfinite(spread)&(a!=spread)&(margin!=spread)
    ou=np.isfinite(tl)&(b!=tl)&(total!=tl)
    return dict(games=len(a),decisive=int(nt.sum()),winner_hits=int(((p0>=.5)==y).sum()),brier=float(brier_score_loss(y,p0)),
                margin_mae=float(np.mean(abs(margin-a))),total_mae=float(np.mean(abs(total-b))),
                ats_n=int(sp.sum()),ats_hits=int(((margin[sp]>spread[sp])==(a[sp]>spread[sp])).sum()),
                ou_n=int(ou.sum()),ou_hits=int(((total[ou]>tl[ou])==(b[ou]>tl[ou])).sum()))

def evaluate(rows):
    reports={};preds={}
    with threadpool_limits(limits=2):
        for y in range(2022,2027):
            train=[r for r in rows if r['season']<y];test=[r for r in rows if r['season']==y]
            a=np.array([r['actual_margin'] for r in test]);b=np.array([r['actual_total'] for r in test])
            ta=np.array([r['actual_margin'] for r in train]);tb=np.array([r['actual_total'] for r in train])
            spread=np.array([r['spread'] for r in test],float);tl=np.array([r['total_line'] for r in test],float)
            rr={}
            for v in VARIANTS:
                x=np.array([r[v] for r in train]);xt=np.array([r[v] for r in test])
                m=make_pipeline(StandardScaler(),Ridge(alpha=100)).fit(x,ta).predict(xt)
                t=make_pipeline(StandardScaler(),Ridge(alpha=100)).fit(x,tb).predict(xt)
                p=make_pipeline(StandardScaler(),LogisticRegression(C=.05,max_iter=2000)).fit(x[ta!=0],ta[ta!=0]>0).predict_proba(xt)[:,1]
                rr[v]=metrics(p,m,t,a,b,spread,tl)
                for i,r in enumerate(test):preds.setdefault(r['game_id'],{})[v]={'win':float(p[i]),'margin':float(m[i]),'total':float(t[i])}
            reports[str(y)]=rr
            print(y,json.dumps(rr),flush=True)
    tune=lambda v:sum(reports[str(y)][v]['brier']*reports[str(y)][v]['decisive'] for y in [2022,2023])/sum(reports[str(y)][v]['decisive'] for y in [2022,2023])
    selected=min(VARIANTS,key=tune)
    return reports,selected,preds

def archive_replay(rows,preds,root,selected):
    """Apply matched research deltas once to official frozen centers/probabilities."""
    locks=json.loads((root/'data/game-official-pregame-locks.json').read_text())['records']
    finals={r['game_id']:r for r in json.loads((root/'data/game-official-results.json').read_text())['rows']}
    by={r['game_id']:r for r in rows}
    def dt(v):return datetime.fromisoformat(v.replace('Z','+00:00'))
    samples=defaultdict(list)
    for r in locks:
        gid=r.get('game_id');f=finals.get(gid);target=by.get(gid);pr=preds.get(gid)
        if not f or not target or not pr or r.get('source')!='DraftKings' or r.get('lock_status')!='official':continue
        try:
            k,fc,c,q,o=map(dt,[r['kickoff_utc'],r['forecast_at_utc'],r['captured_at_utc'],r['dk_home_spread_updated_at_utc'],r['dk_home_spread_observed_at_utc']])
            if not (q<=o<=c<k and fc<=c and timedelta(minutes=10)<=k-c<=timedelta(minutes=65) and o-q<=timedelta(hours=2)):continue
            if any(f.get(v)!=r.get(v) for v in ('kickoff_utc','lock_status','forecast_at_utc','dk_at_utc','season','week','dk_home_spread')):continue
            if dt(target['kickoff'])!=k or norm(r['home'])!=target['home'] or norm(r['away'])!=target['away'] or f['home_score']-f['away_score']!=target['actual_margin'] or f['home_score']+f['away_score']!=target['actual_total']:continue
            actual=target['actual_margin'];line=-float(r['dk_home_spread'])
            for model in ('regular','ml'):
                base=r.get('projected_margin_home')
                if model=='ml':
                    e=r.get('game_ml_card_evidence',{}).get('game_margin_home',{})
                    if not (e.get('game_id')==gid and dt(e['kickoff_utc'])==k and dt(e['source_forecast_at_utc'])==fc and fc<=dt(e['generated_at_utc'])<=dt(e['published_at_utc'])<=c):continue
                    base=e['predictions'][e['selected']['model']]
                if not finite(base):continue
                new=base+pr[selected]['margin']-pr['baseline']['margin']
                item=dict(base=base,new=new,actual=actual,line=line)
                w=r.get('pregame_simulation',{}).get('models',{}).get(model,{}).get('winner',{})
                if actual!=0 and r.get('pregame_simulation',{}).get('draws')==10000 and sum(w.get(z,0) for z in ('home','away','push'))==10000 and w.get('home',0)+w.get('away',0)>0:
                    prob=w['home']/(w['home']+w['away'])
                    if 0<prob<1:
                        logit=lambda x:math.log(x/(1-x))
                        p=1/(1+math.exp(-(logit(prob)+logit(pr[selected]['win'])-logit(pr['baseline']['win']))))
                        item.update(prob=prob,new_prob=p)
                samples[model].append(item)
        except (KeyError,TypeError,ValueError,AttributeError,ZeroDivisionError):continue
    out={}
    for model,items in samples.items():
        a=np.array([r['actual'] for r in items]);b=np.array([r['base'] for r in items]);n=np.array([r['new'] for r in items]);l=np.array([r['line'] for r in items])
        win=(a!=0)&(b!=0)&(n!=0);ats=(a!=l)&(b!=l)&(n!=l)
        probs=[r for r in items if 'prob' in r]
        out[model]={'games':len(items),'winner_n':int(win.sum()),'winner_base':int((win&(np.sign(b)==np.sign(a))).sum()),'winner_candidate':int((win&(np.sign(n)==np.sign(a))).sum()),
          'margin_mae_base':float(np.mean(abs(b-a))),'margin_mae_candidate':float(np.mean(abs(n-a))),
          'ats_n':int(ats.sum()),'ats_base':int((ats&(np.sign(b-l)==np.sign(a-l))).sum()),'ats_candidate':int((ats&(np.sign(n-l)==np.sign(a-l))).sum()),
          'probability_n':len(probs),'brier_base':float(np.mean([(r['prob']-(r['actual']>0))**2 for r in probs])) if probs else None,'brier_candidate':float(np.mean([(r['new_prob']-(r['actual']>0))**2 for r in probs])) if probs else None}
    return out

def main():
    p=argparse.ArgumentParser();p.add_argument('--cache',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    sched,obs,coverage=load(a.cache);rows=features(sched,obs);reports,selected,preds=evaluate(rows)
    result={'research_only':True,'production_changed':False,'method':'Season-forward direct logistic winner plus separate Ridge margin/total. 2022–23 select by Brier; 2024–26 untouched. Paired sample. Prior-week primary QB proxy; no current target QB. Schedule historical spread is expected home margin, not verified DK receipt. Competitive plays WP 10–90%; ≥20 plays and ≥5 pass/rush. Raw/adjusted team ratings season reversion and conservative QB EPA prior. Source PBP reconciled to final scores.',
            'sources':{'schedule':'https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv','pbp':'https://github.com/nflverse/nflverse-data/releases/tag/pbp','license':'CC BY 4.0'},
            'source_sha256':{x.name:hashlib.sha256(x.read_bytes()).hexdigest() for x in [a.cache/'schedule.csv',*sorted(a.cache.glob('pbp-*.parquet'))]},
            'coverage':coverage,'rows':len(rows),'selected_on_tune':selected,'years':reports,
            'official_archive_delta_replay':{v:archive_replay(rows,preds,Path(__file__).resolve().parents[3],v) for v in VARIANTS if v!='baseline'}}
    a.output.write_text(json.dumps(result,indent=2)+'\n');print('selected',selected,'rows',len(rows),flush=True)
if __name__=='__main__':main()
