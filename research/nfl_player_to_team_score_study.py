"""Research-only NFL player-to-team score replay, Dec 27 2026.
Usage: python research/nfl_player_to_team_score_study.py DATA_DIR [LOCK_FILE]
DATA_DIR contains nflverse schedule.parquet and player-2016.parquet ... player-2026.parquet.
The lock file must be the archived snapshot used for this experiment; later versions may
contain additional finalized records. No files are written by this program.
"""
import sys,json,math
import pandas as pd
import numpy as np
from pathlib import Path
from collections import defaultdict
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
P=Path(sys.argv[1] if len(sys.argv)>1 else '/tmp/team-player-data')
LOCKS=Path(sys.argv[2] if len(sys.argv)>2 else 'data/game-official-pregame-locks.json')
S=pd.read_parquet(P/'schedule.parquet')
S=S[(S.game_type=='REG')&(S.season>=2016)&S.home_score.notna()&S.away_score.notna()&(S.gameday<'2026-12-27')].copy()
S['kick']=pd.to_datetime(S.gameday.astype(str)+' '+S.gametime.astype(str),errors='coerce',format='mixed').dt.tz_localize('America/New_York',ambiguous='NaT',nonexistent='NaT').dt.tz_convert('UTC')
S=S.drop_duplicates('game_id',keep=False).set_index('game_id')
cols=['attempts','passing_yards','passing_tds','carries','rushing_yards','rushing_tds','targets','receiving_yards','receiving_tds','receptions','interceptions']
rows=[]
for year in sorted(S.season.unique()):
    d=pd.read_parquet(P/f'player-{year}.parquet',columns=['game_id','team','player_id','position']+cols)
    d=d[d.game_id.isin(S.index)&d.player_id.notna()&d.team.notna()&d.position.isin(['QB','RB','WR','TE','FB'])].drop_duplicates(['game_id','team','player_id'],keep=False)
    d[cols]=d[cols].fillna(0)
    agg=d.groupby(['game_id','team'])[cols].sum()
    by={(gid,t):{r.player_id:(r.position,r[cols].to_numpy(float)) for _,r in p.iterrows()} for (gid,t),p in d.groupby(['game_id','team'])}
    hist=defaultdict(list); dh=defaultdict(list)
    def avg(h,n=5): 
        a=np.array([x[1] for x in h],float)
        return .65*a[-n:].mean(0)+.35*a.mean(0)
    def pp(h):
        # forecast only athletes observed in the team's previous two games, never target-week active list
        last=h[-2:]
        ids=set().union(*(set(q[2]) for q in last))
        result=np.zeros(11); qbvol=[]; recvol=[]; rbvol=[]
        for i in ids:
            # most recent player records only, missing weeks contribute zero volume
            vals=[]; pos=None
            for _,_,r in h[-6:]:
                val=r.get(i)
                if val:
                    pos=val[0]; vals.append(val[1])
                else: vals.append(np.zeros(11))
            a=np.array(vals); vol=.65*a[-3:].mean(0)+.35*a.mean(0)
            # forecast expected production from independent projected volume and shrink efficiency toward NFL means
            totals=a.sum(0)
            for v,j,mu,prior in [(0,1,7.,40),(0,2,.043,60),(3,4,4.3,20),(3,5,.030,40),(6,7,7.5,15),(6,8,.055,25),(6,9,.63,20),(0,10,.024,60)]:
                vol[j]=vol[v]*(totals[j]+mu*prior)/(max(0,totals[v])+prior)
            result+=vol
            if pos=='QB': qbvol.append(vol[0])
            if pos in ('WR','TE'):recvol.append(vol[6])
            if pos in ('RB','FB'):rbvol.append(vol[3])
        concentration=[max(v,default=0)/max(1,sum(v)) for v in (qbvol,recvol,rbvol)]
        return np.r_[result,concentration]
    for week, games in S[S.season==year].groupby('week',sort=True):
        updates=[]
        for gid,g in games.iterrows():
            for home in (True,False):
                t=g.home_team if home else g.away_team;o=g.away_team if home else g.home_team
                if (gid,t) not in agg.index or (gid,o) not in agg.index:continue
                v=agg.loc[(gid,t)].to_numpy(float); ov=agg.loc[(gid,o)].to_numpy(float)
                pts=float(g.home_score if home else g.away_score);op=float(g.away_score if home else g.home_score)
                updates.append((t,(gid,np.r_[v,pts],by[(gid,t)]),(gid,np.r_[ov,op],{})))
                if min(map(len,[hist[t],hist[o],dh[t],dh[o]]))<3:continue
                of,df,oo,own=map(avg,[hist[t],dh[o],hist[o],dh[t]])
                # point-only baseline and team-aggregate-stat control from the same past weeks
                p=pp(hist[t]); oo_p=pp(hist[o])
                x=[of[-1],df[-1],oo[-1],own[-1],float(home),float((g.home_rest if home else g.away_rest)-(g.away_rest if home else g.home_rest))]
                x2=np.r_[x,of[:-1],df[:-1],oo[:-1],own[:-1]]
                # Passing and receiving represent same yards/TDs; avoid adding twice. Retain them separately as predictors.
                xp=np.r_[x2,p,oo_p,p[2]+p[5],oo_p[2]+oo_p[5],p[1]+p[4],oo_p[1]+oo_p[4]]
                rows.append(dict(season=int(year),week=int(week),gid=gid,team=t,home=home,y=pts,x=x,x2=x2,xp=xp,spread=g.spread_line,total=g.total_line))
        for t,a,b in updates:hist[t].append(a);dh[t].append(b)
    print(year,len(rows),flush=True)
T=pd.DataFrame(rows)
pred=[]
for year in range(2023,2027):
    tr=T[T.season<year];te=T[T.season==year].copy()
    for c in ['x','x2','xp']:
        xx=lambda f: np.nan_to_num(np.stack(f[c]),nan=0.,posinf=0.,neginf=0.)
        m=make_pipeline(StandardScaler(),Ridge(alpha=75)).fit(xx(tr),tr.y)
        te[c+'_p']=m.predict(xx(te))
    pred.append(te)
R=pd.concat(pred,ignore_index=True)
def game_table(df,modelnames):
    h=df[df.home].set_index('gid'); a=df[~df.home].set_index('gid');idx=h.index.intersection(a.index);h=h.loc[idx];a=a.loc[idx]
    z=pd.DataFrame(dict(season=h.season,week=h.week,home=h.y,away=a.y,spread=h.spread,total=h.total))
    for m in modelnames:z[m+'h']=h[m];z[m+'a']=a[m]
    return z
def metrics(z,m):
    h=z[m+'h'];a=z[m+'a'];d=h-a;t=h+a;actual=z.home-z.away;at=z.home+z.away
    def hits(pred,actual,line):
        p=np.sign(pred-line);a=np.sign(actual-line);ok=(p!=0)&(a!=0)&line.notna()
        return [int((p[ok]==a[ok]).sum()),int(ok.sum())]
    return dict(n=len(z),team_mae=float((abs(h-z.home)+abs(a-z.away)).mean()/2),margin_mae=float(abs(d-actual).mean()),total_mae=float(abs(t-at).mean()),winner=hits(d,actual,pd.Series(0,index=z.index)),spread=hits(d,actual,z.spread),ou=hits(t,at,z.total))
for w in [.25,.5,.75]:
    R['blend'+str(w)]=R.x2_p+w*(R.xp_p-R.x2_p)
names=['x_p','x2_p','xp_p','blend0.25','blend0.5','blend0.75']
Z=game_table(R,names)
report={'tune':{m:metrics(Z[Z.season==2023],m) for m in names},'test':{str(y):{m:metrics(Z[Z.season==y],m) for m in names} for y in [2024,2025,2026]},'holdout':{m:metrics(Z[Z.season>=2024],m) for m in names}}
# Compare exact frozen regular and ML scores plus player's incremental forecast over team-aggregate control.
def dt(x):
    try:return pd.Timestamp(x).tz_convert('UTC')
    except:return pd.NaT
canon=lambda t:{'JAC':'JAX','LAR':'LA','WSH':'WAS'}.get(t,t)
locked=[]
for r in json.load(open(LOCKS))['records']:
    gid=r['game_id']
    if gid not in Z.index or r['lock_status']!='official':continue
    g=S.loc[gid]
    if dt(r.get('kickoff_utc'))!=g.kick or not dt(r.get('forecast_at_utc'))<=dt(r.get('captured_at_utc'))<g.kick:continue
    if canon(r['home'])!=canon(g.home_team) or canon(r['away'])!=canon(g.away_team):continue
    if not all(isinstance(r.get(k),(int,float)) and math.isfinite(r[k]) for k in ['projected_home_score','projected_away_score']):continue
    z=Z.loc[gid].to_dict(); z['regularh']=r['projected_home_score'];z['regulara']=r['projected_away_score'];z['gid']=gid
    # DK home handicap sign opposite schedule's home expected margin
    for market,k in [('spread','dk_home_spread'),('total','dk_total')]:
        q=r.get(k);obs=dt(r.get(k+'_observed_at_utc'))
        z[market]=(-q if market=='spread' else q) if isinstance(q,(int,float)) and math.isfinite(q) and obs<=dt(r['captured_at_utc']) else np.nan
    ev=r.get('game_ml_card_evidence',{});vals={}
    for k in ('game_margin_home','game_total'):
        e=(ev.get(k,{}) or {});m=(e.get('selected') or {}).get('model');v=(e.get('predictions') or {}).get(m)
        if (e.get('game_id')==gid and e.get('player_id')=='GAME' and e.get('market')==k and e.get('source_commit') and dt(e.get('kickoff_utc'))==g.kick and dt(e.get('source_forecast_at_utc'))==dt(r.get('forecast_at_utc')) and dt(r.get('forecast_at_utc'))<=dt(e.get('generated_at_utc'))<=dt(e.get('published_at_utc'))<=dt(r.get('captured_at_utc')) and isinstance(v,(int,float)) and math.isfinite(v)): vals[k]=v
    if len(vals)==2:
        m,t=vals['game_margin_home'],vals['game_total']
        if t>0 and abs(m)<=t:z['mlh']=(t+m)/2;z['mla']=(t-m)/2
    for side in ['h','a']:
        z['delta'+side]=z['xp_p'+side]-z['x2_p'+side]
    locked.append(z)
L=pd.DataFrame(locked).set_index('gid')
report['locked']={}
for m in ['regular','ml']:
    l=L[L[m+'h'].notna()].copy()
    for w in [.25,.5,.75,1.]:
        for side in ['h','a']:l[m+str(w)+side]=l[m+side]+w*l['delta'+side]
    report['locked'][m]={k:metrics(l,k) for k in [m]+[m+str(w) for w in [.25,.5,.75,1.]]}
# Independent total-only correction: preserve original margin, test O/U-selected weight (25%) and team point MAE.
def detail(z,base,test):
    d=z[base+'h']+z[base+'a'];p=z[test+'h']+z[test+'a'];a=z.home+z.away;q=z.total
    ok=q.notna()&(a!=q)
    # Treat no lean as abstention, not a loss; report common decisions separately.
    s0=np.sign(d-q);s1=np.sign(p-q);act=np.sign(a-q)
    paired=ok&(s0!=0)&(s1!=0)
    h0=(s0==act);h1=(s1==act)
    return dict(eligible=int(ok.sum()),base_abstain=int((ok&(s0==0)).sum()),test_abstain=int((ok&(s1==0)).sum()),both_decided=int(paired.sum()),base_hits=int((h0&paired).sum()),test_hits=int((h1&paired).sum()),win_to_loss=int((h0&~h1&paired).sum()),loss_to_win=int((~h0&h1&paired).sum()))
report['total_only']={}
for name,z0 in [('tune',Z[Z.season==2023]),('holdout',Z[Z.season>=2024])]+[(str(y),Z[Z.season==y]) for y in [2024,2025,2026]]:
    z=z0.copy()
    for w in [.25,.5,.75,1.]:
        delta=(z.xp_ph+z.xp_pa-z.x2_ph-z.x2_pa)*w/2
        for side in ['h','a']: z['total'+str(w)+side]=z['x2_p'+side]+delta
    report['total_only'][name]={str(w):dict(metrics=metrics(z,'total'+str(w)),paired=detail(z,'x2_p','total'+str(w))) for w in [.25,.5,.75,1.]}
for m in ['regular','ml']:
    l=L[L[m+'h'].notna()].copy()
    for w in [.25,.5,.75,1.]:
        delta=(l.deltah+l.deltaa)*w/2
        for side in ['h','a']:l['total'+str(w)+side]=l[m+side]+delta
    report['total_only'][m]={str(w):dict(metrics=metrics(l,'total'+str(w)),paired=detail(l,m,'total'+str(w))) for w in [.25,.5,.75,1.]}
print('RESULT',json.dumps(report),flush=True)
