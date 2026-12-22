"""Prior-season baseline forecast replays; distinct from actual frozen cards."""
import argparse,pickle,csv,sys,json
from pathlib import Path
from datetime import datetime,timedelta,timezone
from collections import defaultdict
from zoneinfo import ZoneInfo
import numpy as np
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits
from tools.self_correcting_game_lab import row,replay,MARKETS,fit_corrections
from college import project as fbs
from college_basketball import project as mbb
p=argparse.ArgumentParser();p.add_argument('sport',choices=('nfl','ncaaf','ncaam'));p.add_argument('--cache',type=Path,default=Path('/tmp/fd-residual-inputs'));p.add_argument('--seed-only',action='store_true');p.add_argument('--as-of',default='2026-12-22T18:30:00+00:00');a=p.parse_args()
now=datetime.fromisoformat(a.as_of)
if now.tzinfo is None:p.error("--as-of must include timezone")
def college():
    mod=mbb if a.sport=='ncaam' else fbs
    b=pickle.load(open(a.cache/('mbb-rows.pkl' if a.sport=='ncaam' else 'fbs-rows.pkl'),'rb'))
    fit=mod.fit if a.sport=='ncaam' else mod.train
    seasons=sorted(set(g.season for g,x,r in b));out=[]
    for s in [x for x in seasons if x>=2014]:
        tr=[r for r in b if r[0].season<s];te=[r for r in b if r[0].season==s]
        if not te or len(tr)<200:continue
        preds=mod.predict(fit(tr),te)
        print(a.sport,s,'base fit',len(tr),'OOS',len(te),flush=True)
        for (g,x,reg),ml in zip(te,preds):
            t=g.date if a.sport=='ncaam' else g.time
            act=(g.scores[0]-g.scores[1],sum(g.scores))
            for m in MARKETS:
                r=row(g.id,s,t,reg,ml,act,m)
                if r:out.append(r)
    return out,{'baseline_training_games':len(b),'first_raw_season':min(seasons),'last_raw_season':max(seasons)}
def nfl():
    eastern=ZoneInfo('America/New_York');games=[]
    for g in csv.DictReader(open(a.cache/'nfl-games.csv')):
        try:
            if g['game_type']!='REG':continue
            t=datetime.fromisoformat(g['gameday']+'T'+g['gametime']).replace(tzinfo=eastern).astimezone(timezone.utc)
            hs,aws=float(g['home_score']),float(g['away_score'])
            if t+timedelta(hours=8)>now:continue
            games.append((int(g['season']),int(g['week']),t,g['game_id'],g['home_team'],g['away_team'],hs,aws))
        except (ValueError,KeyError,TypeError):continue
    games.sort(); hist=defaultdict(list);features=[];blocks=defaultdict(list)
    for game in games:blocks[game[:2]].append(game)
    for (s,w),block in blocks.items():
        first=min(g[2] for g in block)
        for y,we,t,gid,h,aw,hs,aws in block:
            sides=[]
            for team in (h,aw):
                past=[x for x in hist[(s,team)] if x[0]+timedelta(hours=8)<first][-5:]
                if len(past)<3:break
                sides.extend(np.array([v[1:] for v in past]).mean(axis=0))
            if len(sides)!=4:continue
            hf,ha,af,aa=sides;reg=((hf+aa-af-ha)/2+2,(hf+aa+af+ha)/2)
            features.append((s,w,t,gid,np.array([*sides,w]),reg,(hs-aws,hs+aws)))
        for _,_,t,_,h,away,hs,aws in block:
            hist[(s,h)].append((t,hs,aws));hist[(s,away)].append((t,aws,hs))
    out=[]
    for s in sorted({r[0] for r in features if r[0]>=2014}):
        tr=[r for r in features if r[0]<s];te=[r for r in features if r[0]==s]
        if len(tr)<150:continue
        x=np.array([r[4] for r in tr]);z=np.array([r[4] for r in te]);ps=[]
        with threadpool_limits(limits=2):
            for i in (0,1):ps.append(make_pipeline(StandardScaler(),Ridge(alpha=100)).fit(x,[r[6][i] for r in tr]).predict(z))
        for (_,_,t,gid,x,reg,act),ml in zip(te,zip(*ps)):
            for m in MARKETS:
                r=row(gid,s,t,reg,ml,act,m)
                if r:out.append(r)
        print('nfl',s,'base fit',len(tr),'OOS',len(te),flush=True)
    return out,{'baseline_training_games':len(features),'first_raw_season':min(g[0] for g in games),'last_raw_season':max(g[0] for g in games)}
rows,meta=nfl() if a.sport=='nfl' else college()
print(a.sport,'OOS input',len(rows)//2,flush=True)
seed={'sport':a.sport,'trained_at':now.isoformat(),'method':'Ridge residual from out-of-sample prior-season baseline proxy forecasts; not trained on actual published cards; research-only','meta':meta,'markets':{}}
for m in MARKETS:
    fit=fit_corrections(rows,m,a.sport,now);model=fit['models']['ml_ridge'];sc=model.named_steps['standardscaler'];ridge=model.named_steps['ridge'];eligible=[r for r in rows if r['market']==m]
    seed['markets'][m]={'samples':fit['n'],'first_kickoff':min(r['kickoff'] for r in eligible),'last_available':max(r['available_at'] for r in eligible),'mean':sc.mean_.tolist(),'scale':sc.scale_.tolist(),'coef':ridge.coef_.tolist(),'intercept':float(ridge.intercept_)}
(a.cache/f'{a.sport}-historical-seed.json').write_text(json.dumps(seed,indent=2)+'\n')
if a.seed_only:sys.exit(0)
result=replay(rows,a.sport,by_month=True)
out={'sport':a.sport,'meta':meta,'note':'Retrospective pregame proxies: NFL rolling score-history + Ridge; NCAA internal Regular and prior-season-only Ridge/boost blend, no Torvik correction or exact live forecast. No historical line claims. Residual refit monthly with data available strictly prior to cutoff. Fixed candidates.', 'results':result}
(a.cache/f'{a.sport}-historic-report.json').write_text(json.dumps(out,indent=2)+'\n')
print(a.sport,'done',flush=True)
