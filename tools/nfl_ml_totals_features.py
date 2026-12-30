"""Research-only NFL totals residual model and O/U classifier."""
import numpy as np
import pandas as pd
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge, LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss
from collections import defaultdict
from pathlib import Path
from scipy.special import expit
# Input historical schedules and PBP; target week features are constructed
# before ingesting that week's scores or plays. Drop unverifiable game history.
PBP_COLUMNS=['game_id','posteam','defteam','play_type','total_home_score','total_away_score','epa','qb_epa','qb_dropback','drive','yardline_100','pass_touchdown','rush_touchdown','field_goal_result','interception','fumble_lost']
FEATURES=['base','ppp','pace','drives','drive_score','red_zone','qb_epa','takeaways','epa','scoring_variation','score_mismatch']
def game_summary(schedule,pbp):
    pbp=pbp[pbp.game_id.isin(schedule.game_id)]
    final=pbp.groupby('game_id')[['total_home_score','total_away_score']].max()
    p=pbp[pbp.play_type.isin(['pass','run','qb_kneel','qb_spike','field_goal']) & pbp.posteam.notna() & pbp.defteam.notna()].copy()
    p['scrim']=p.play_type!='field_goal'
    p['td']=p.pass_touchdown.fillna(0)+p.rush_touchdown.fillna(0)
    p['fg']=(p.field_goal_result=='made').astype(float)
    p['turn']=p.interception.fillna(0)+p.fumble_lost.fillna(0)
    p['drop_epa']=p.qb_epa.where(p.qb_dropback==1)
    p['red']=p.yardline_100<=20
    summaries={}
    for (gid,t,o),q in p.groupby(['game_id','posteam','defteam'],sort=False):
        scrim=q[q.scrim]
        n=len(scrim)
        if not 20<=n<=120:continue
        drives=q.groupby('drive').agg(td=('td','sum'),fg=('fg','sum'),red=('red','any'))
        if not len(drives) or not np.isfinite(scrim.epa.mean()) or not np.isfinite(scrim.drop_epa.mean()):continue
        # Red-zone TD rate shrunk with two pseudo trips; prior QB proxy uses team pass/dropback EPA.
        summaries[gid,t,o]=[n, len(drives),(7*drives.td.sum()+3*drives.fg.sum())/len(drives), (drives.loc[drives.red,'td'].sum()+1)/(drives.red.sum()+2), scrim.drop_epa.mean(), scrim.turn.sum(), scrim.epa.mean()]
    for g in schedule.itertuples():
        h,a=g.home_team,g.away_team
        if not np.isfinite(g.home_score) or not np.isfinite(g.away_score) or g.game_id not in final.index or final.loc[g.game_id].tolist()!=[g.home_score,g.away_score]:continue
        H,A=summaries.get((g.game_id,h,a)),summaries.get((g.game_id,a,h))
        if H is None or A is None:continue
        yield g.game_id,h,[g.home_score,*H,g.away_score,*A]
        yield g.game_id,a,[g.away_score,*A,g.home_score,*H]
def load_inputs(data_dir, asof=None):
    path=Path(data_dir); s=pd.read_parquet(path/'schedule.parquet')
    s=s[(s.game_type=='REG')&(s.season>=2020)].sort_values(['season','week','gameday','gametime','game_id'])
    s["kickoff"]=pd.to_datetime(s.gameday.astype(str)+" "+s.gametime.astype(str),format="%Y-%m-%d %H:%M",errors="coerce").dt.tz_localize("America/New_York",ambiguous="NaT",nonexistent="NaT").dt.tz_convert("UTC")
    if asof is not None:
        # Never treat a game scheduled in the future/recently underway as a final.
        unsafe=s.kickoff.isna()|(s.kickoff+pd.Timedelta(hours=8)>asof)
        s.loc[unsafe,["home_score","away_score"]]=np.nan
    # Missing latest pbp season means fail closed for affected team history.
    lookup={}
    for yr in sorted(s.season.unique()):
        p=path/f'pbp-{yr}.parquet'
        if p.is_file():
            lookup.update({(gid,t):v for gid,t,v in game_summary(s[s.season==yr],pd.read_parquet(p,columns=PBP_COLUMNS))})
    return s,lookup
def build_features(schedule,lookup):
    histories=defaultdict(list); rows=[]
    for (yr,wk),games in schedule.groupby(['season','week'],sort=True):
        pending=[]
        for g in games.itertuples():
            a,h=g.away_team,g.home_team
            def profile(t):
                hist=histories[t][-12:]
                if len(hist)!=12 or any(v is None or pd.isna(k) or pd.isna(g.kickoff) or k+pd.Timedelta(hours=8)>g.kickoff for _,k,v in hist):return None
                arr=np.array([v for _,_,v in hist]); weights=[.85**(11-i)*(.5 if season!=yr else 1) for i,(season,_,_) in enumerate(hist)]
                return np.average(arr,axis=0,weights=weights), np.average((arr[:,0]+arr[:,8]-np.average(arr[:,0]+arr[:,8],weights=weights))**2,weights=weights)**.5
            H,A=profile(h),profile(a)
            if H is not None and A is not None:
                H,hv=H;A,av=A
                base=(H[0]+A[8]+A[0]+H[8])/2
                hp,ap=(H[1]+A[9])/2,(A[1]+H[9])/2
                ppp=hp*(H[0]/H[1]+A[8]/A[9])/2+ap*(A[0]/A[1]+H[8]/H[9])/2
                match=lambda i:(H[i]+A[i]+H[i+8]+A[i+8])/2
                v=[base,ppp,hp+ap,match(2),match(3),match(4),match(5),match(6),match(7),(hv+av)/2,abs((H[0]+A[8]-A[0]-H[8])/2)]
                if np.isfinite(v).all():
                    rows.append(dict(game_id=g.game_id,home=h,away=a,kickoff=g.kickoff,season=int(yr),week=int(wk),actual=g.home_score+g.away_score,line=g.total_line,**dict(zip(FEATURES,v))))
            for t in (h,a):pending.append((t,yr,g.kickoff,lookup.get((g.game_id,t))))
        for t,yr,k,v in pending:histories[t].append((yr,k,v))
    return pd.DataFrame(rows)
def score_x(rows):return rows[FEATURES]
def prob_x(rows,line=None):
    result=score_x(rows).copy()
    result['line']=rows.line if line is None else line
    result['score_gap']=result.base-result.line
    return result
def fit(rows,season,week,alpha=30.,penalty=.1,half_life=None):
    prior=rows[((rows.season<season)|((rows.season==season)&(rows.week<week)))&(rows.season>=2021)&rows.actual.notna()]
    if len(prior)<200: raise ValueError('insufficient prior games')
    def weight(frame):
        age=(season-frame.season)*18+week-frame.week-1
        return np.maximum(.10,.5**(age/half_life)) if half_life else np.ones(len(frame))
    reg=make_pipeline(StandardScaler(),Ridge(alpha=alpha)).fit(score_x(prior),prior.actual-prior.base,
        standardscaler__sample_weight=weight(prior),ridge__sample_weight=weight(prior))
    decisions=prior[prior.line.notna()&(prior.actual!=prior.line)]
    if len(decisions)<200: raise ValueError('insufficient prior non-push lines')
    clf=make_pipeline(StandardScaler(),LogisticRegression(C=penalty,max_iter=1000)).fit(prob_x(decisions),(decisions.actual>decisions.line).astype(int),
        standardscaler__sample_weight=weight(decisions),logisticregression__sample_weight=weight(decisions))
    return reg,clf
def predict(rows,models,line=None):
    reg,clf=models
    total=rows.base+reg.predict(score_x(rows))
    line=rows.line if line is None else line
    probability=clf.predict_proba(prob_x(rows,line))[:,1]
    return total,probability
def replay(rows,start=2024,end=2026):
    out=[]
    for (y,w),g in rows[(rows.season>=start)&(rows.season<=end)&rows.actual.notna()&rows.line.notna()].groupby(['season','week']):
        model=fit(rows,y,w)
        total,p=predict(g,model)
        z=g.assign(residual=total,prob=p)
        out.append(z)
    return pd.concat(out,ignore_index=True)
def summarize(z):
    print('n',len(z),'MAE baseline,PPP,residual,market',*[round(np.abs(z[c]-z.actual).mean(),4) for c in ['base','ppp','residual','line']])
    d=z[z.actual!=z.line]; y=(d.actual>d.line).astype(int); print('decisions',len(d),'baseline,PPP,residual,direct',*[int(((d[c]>d.line)==y).sum()) for c in ['base','ppp','residual']],int(((d.prob>.5)==y).sum()), 'Brier direct vs .5',round(brier_score_loss(y,d.prob),6),.25,'logloss',round(log_loss(y,d.prob),6))
if __name__=='__main__':
    import sys
    rows=build_features(*load_inputs(sys.argv[1]))
    z=replay(rows)
    for y,g in z.groupby('season'):
        print(y);summarize(g)

