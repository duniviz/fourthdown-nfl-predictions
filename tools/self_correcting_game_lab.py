"""Research-only residual learning from chronological paired forecasts.

No model promotion, no odds calls, no mutation of official archive records.
Every fit uses only earlier completed results. Historical replay inputs must be
out-of-sample baseline forecasts; current frozen archive rows are independent.
"""
from __future__ import annotations
import argparse
import copy
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
from statistics import mean
import numpy as np
from sklearn.linear_model import Ridge
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

MARKETS=("margin","total")
SPORTS=("nfl","ncaaf","ncaam")
MIN_SAMPLE=30
MIN_BOOST=150
CAP={"nfl":8.,"ncaaf":12.,"ncaam":12.}
METHODS=("regular","ml","equal_blend","ml_bias","ml_ridge","ml_boost","blend_ridge","historical_seed")


def dt(value):
    try:
        d=datetime.fromisoformat(str(value).replace("Z","+00:00"))
        return d.astimezone(timezone.utc) if d.tzinfo else None
    except (ValueError,TypeError):return None


def number(value):
    if isinstance(value,bool):return None
    try:v=float(value)
    except (ValueError,TypeError): return None
    return v if math.isfinite(v) else None


def vector(row):
    """Shared model-output signals known before kickoff; no team-result leakage."""
    r,m=row["regular"],row["ml"]
    return [r[0],r[1],m[0],m[1],abs(r[0]),abs(m[0]),r[0]-m[0],r[1]-m[1],abs(r[0]-m[0]),abs(r[1]-m[1])]


def base(row,market,method):
    i=MARKETS.index(market)
    return row["regular"][i] if method=="regular" else (row["regular"][i]+row["ml"][i])/2 if method in ("equal_blend","blend_ridge") else row["ml"][i]


def fit_corrections(rows,market,sport,cutoff,half_life_days=365*3):
    """No forecasts/results after the target cutoff participate in fitting."""
    i=MARKETS.index(market)
    ok=[r for r in rows if r["market"]==market and dt(r["kickoff"]) and dt(r["available_at"]) and dt(r["kickoff"])+timedelta(hours=8)<=dt(r["available_at"])<cutoff]
    if len(ok)<MIN_SAMPLE:return None
    x=np.array([vector(r) for r in ok],dtype=float)
    w=np.array([2**(-max(0,(cutoff-dt(r["available_at"])).total_seconds()/86400)/half_life_days) for r in ok]);w/=w.mean()
    fit={"n":len(ok),"cutoff":cutoff.isoformat(),"ml_bias":0.,"models":{}}
    with threadpool_limits(limits=2):
        for model,src in (("ml_ridge","ml"),("blend_ridge","equal_blend")):
            y=np.array([r["actual"][i]-base(r,market,src) for r in ok])
            ridge=make_pipeline(StandardScaler(),Ridge(alpha=100))
            ridge.fit(x,y,ridge__sample_weight=w);fit["models"][model]=ridge
            if src=="ml":
                fit["ml_bias"]=float(np.average(y,weights=w)*len(ok)/(len(ok)+50))
                if len(ok)>=MIN_BOOST:
                    b=HistGradientBoostingRegressor(max_iter=55,max_leaf_nodes=7,min_samples_leaf=25,l2_regularization=20,learning_rate=.06,random_state=26).fit(x,y,sample_weight=w)
                    fit["models"]["ml_boost"]=b
    return fit


def forecasts(rows,market,sport,fit):
    results=[{m:base(r,market,m) for m in ("regular","ml","equal_blend")} for r in rows]
    if fit is None or not rows:return results
    x=np.array([vector(r) for r in rows],dtype=float);cap=CAP[sport]
    for result in results:result["ml_bias"]=result["ml"]+float(np.clip(fit["ml_bias"],-cap,cap))
    with threadpool_limits(limits=2):
        for method,model in fit["models"].items():
            corrections=np.clip(model.predict(x),-cap,cap)
            for r,result,c in zip(rows,results,corrections):result[method]=base(r,market,method)+float(c)
    return results


def forecast(row,market,sport,fit):
    return forecasts([row],market,sport,fit)[0]


def summarize(rows, predictions, market):
    """Every candidate is compared on precisely the rows where it predicted."""
    i=MARKETS.index(market);out={}
    for model in METHODS:
        pairs=[(r,p[model],p["ml"],p["regular"]) for r,p in zip(rows,predictions) if model in p]
        if not pairs:continue
        y=np.array([r["actual"][i] for r,p,b,c in pairs]);a=np.array([p for r,p,b,c in pairs]);b=np.array([b for r,p,b,c in pairs]);c=np.array([c for r,p,b,c in pairs]);e=a-y
        v={"games":len(y),"mae":round(float(np.mean(abs(e))),4),"ml_mae_same_games":round(float(np.mean(abs(b-y))),4),"regular_mae_same_games":round(float(np.mean(abs(c-y))),4),"bias":round(float(np.mean(e)),4),"within":int((abs(e)<=(7 if market=="margin" else 10)).sum())}
        if market=="margin":
            decided=(y!=0)&(a!=0)&(b!=0)&(c!=0)
            v.update(winner_hits=int(((a*y>0)&decided).sum()),winner_decisions=int(decided.sum()),
                     ml_winner_hits_same_games=int(((b*y>0)&decided).sum()),winner_no_pick=int(((y!=0)&~decided).sum()),winner_ties=int((y==0).sum()))
        marketpairs=[(r,p,b,c) for r,p,b,c in pairs if r.get("line") is not None]
        if marketpairs:
            values=[((p-r["line"]),(r["actual"][i]-r["line"]),(b-r["line"]),(c-r["line"])) for r,p,b,c in marketpairs]
            decided=[x for x in values if all(v!=0 for v in x)]
            v["dk"]={"decisions":len(decided),"hits":sum(x[0]*x[1]>0 for x in decided),"ml_hits_same_games":sum(x[2]*x[1]>0 for x in decided),"regular_hits_same_games":sum(x[3]*x[1]>0 for x in decided),"pushes":sum(x[1]==0 for x in values),"no_pick":sum(x[1]!=0 and (x[0]==0 or x[2]==0 or x[3]==0) for x in values)}
        out[model]=v
    return out


def replay(rows,sport,by_month=False):
    """Fit on past results only, then predict a held-out date/month block."""
    rows=sorted(rows,key=lambda r:(dt(r["kickoff"]),r["id"],r["market"]))
    output={}
    for market in MARKETS:
        group=[r for r in rows if r["market"]==market];blocks=defaultdict(list)
        for r in group:blocks[r["kickoff"][:7] if by_month else r["kickoff"][:10]].append(r)
        hist=[];pg=[];pred=[];counts=[]
        for k,b in sorted(blocks.items()):
            t=min(dt(r.get("prediction_cutoff",r["kickoff"])) for r in b)
            fit=fit_corrections(hist,market,sport,t)
            if fit is not None:
                pg.extend(b);pred.extend(forecasts(b,market,sport,fit));counts.append(fit["n"])
            hist.extend(b)
        output[market]={"available_games":len(group),"heldout_games":len(pg),"max_prior_games":max(counts,default=0),"metrics":summarize(pg,pred,market),"by_season":{str(y):summarize([r for r in pg if r["season"]==y],[p for r,p in zip(pg,pred) if r["season"]==y],market) for y in sorted({r["season"] for r in pg})}}
    return output


def row(game_id,season,kick,regular,ml,actual,market,line=None,prediction_cutoff=None):
    if not kick or any(number(n) is None for n in (*regular,*ml,*actual)):return None
    return {"id":str(game_id),"season":season,"kickoff":kick.isoformat(),"prediction_cutoff":(prediction_cutoff or kick).isoformat(),"available_at":(kick+timedelta(hours=8)).isoformat(),"regular":list(map(float,regular)),"ml":list(map(float,ml)),"actual":list(map(float,actual)),"market":market,"line":line}


def read(path):return json.loads(Path(path).read_text())


def nfl_archive(root):
    locks=read(root/'data/game-official-pregame-locks.json')["records"]
    results={r["game_id"]:r for r in read(root/'data/game-official-results.json')["rows"]}
    out=[]
    for g in locks:
        f=results.get(g["game_id"]);kick=dt(g.get("kickoff_utc"));capt=dt(g.get("captured_at_utc"));src=dt(g.get("forecast_at_utc"))
        if not f or g.get("lock_status")!="official" or g.get("source")!="DraftKings" or not(kick and capt and src and src<=capt<kick) or dt(f.get("kickoff_utc"))!=kick or (g.get("home"),g.get("away"))!=(f.get("home"),f.get("away")):continue
        home,away=number(f.get("home_score")),number(f.get("away_score"))
        if home is None or away is None:continue
        regular=(number(g.get("projected_margin_home")),number(g.get("projected_total")))
        predictions=[]
        for key in ("game_margin_home","game_total"):
            m=g.get("game_ml_card_evidence",{}).get(key,{}) or {};sel=m.get("selected",{}).get("model");pr=number(m.get("predictions",{}).get(sel));gen=dt(m.get("generated_at_utc"));pub=dt(m.get("published_at_utc"))
            if m.get("game_id")!=g["game_id"] or m.get("player_id")!="GAME" or m.get("market")!=key or pr is None or dt(m.get("kickoff_utc"))!=kick or dt(m.get("source_forecast_at_utc"))!=src or not(gen and pub and src<=gen<=pub<=capt<kick):break
            if sel=='combined_total_v1':
                from research.select_combined_total import valid_selection
                if not valid_selection(m):break
            predictions.append(pr)
        if len(predictions)!=2:continue
        for market,field in (("margin","dk_home_spread"),("total","dk_total")):
            val=number(g.get(field));q=dt(g.get(field+"_updated_at_utc"));ob=dt(g.get(field+"_observed_at_utc"))
            line=(-val if market=="margin" else val) if val is not None and q and ob and q<=ob<=capt<kick else None
            r=row(g["game_id"],g["season"],kick,regular,predictions,(home-away,home+away),market,line,capt)
            if r:out.append(r)
    return out


def college_archive(root,sport):
    folder='college-basketball' if sport=='ncaam' else 'college-football'; out=[]
    for path in sorted((root/'research/ncaa/live'/folder).glob('*.json')):
        d=read(path)
        for gid,g in d.get("records",{}).items():
            kick=dt(g.get("kickoff"));final=g.get("final");teams=g.get("teams",[])
            if not kick or not isinstance(final,list) or len(final)!=2 or len(teams)!=2 or len(set(teams))!=2 or any(number(v) is None for v in final):continue
            for market,keys in (('margin',('spread','winner')),('total',('total',))):
                for key in keys:
                    a=g.get("markets",{}).get(key,{}) or {};models=a.get("models",{});q=a.get("quote",{});capt=dt(a.get("captured"));obs=dt(q.get("observed"));quoted=dt(q.get("quoted"));vals=q.get("values")
                    if not(capt and obs and quoted and quoted<=obs<=capt<kick and timedelta(minutes=10)<=kick-capt<=timedelta(minutes=55) and q.get("event_id") and isinstance(vals,list)):continue
                    if any(not isinstance(models.get(m),list) or len(models[m])!=2 for m in ('regular','ml')):continue
                    line=number(vals[0]) if key in ('spread','total') and len(vals)==1 else None
                    if key in ('spread','total') and line is None:continue
                    if key=='spread':line=-line
                    r=row(gid,d['season'],kick,models['regular'],models['ml'],(final[0]-final[1],sum(final)),market,line,capt)
                    if r:out.append(r);break
    return out


def upcoming(root,sport,now):
    """Live comparison rows; never invent unavailable markets or ML values."""
    file={'nfl':'live-v2','ncaaf':'college-football','ncaam':'college-basketball'}[sport]
    doc=read(root/f'data/{file}.json');generated=dt(doc.get('generated_at_utc') or doc.get('generated_at'))
    if not generated or not generated<=now or now-generated>timedelta(hours=36):return []
    if sport=='nfl':
        rotation=read(root/'data/ml-card-rotation.json');odds=read(root/'data/dk-game-odds.json')
        if rotation.get('research_only') is not True or dt(rotation.get('forecast_generated_at_utc'))!=generated:return []
        idx=defaultdict(list)
        for c in rotation.get('candidates',[]):
            if c.get('player_id')=='GAME':idx[(c.get('game_id'),c.get('market'))].append(c)
    out=[]
    for g in doc.get('games' if sport=='nfl' else 'upcoming',[]):
        kick=dt(g.get('kickoff_utc') or g.get('kickoff'));gid=str(g.get('game_id') or g.get('id') or '')
        if not gid or not kick or not now<kick<=now+timedelta(days=7) or not g.get('home') or not g.get('away') or g['home']==g['away']:continue
        quote_lines={}
        if sport=='nfl':
            regular=[number(g.get('projected_margin_home')),number(g.get('projected_total'))];ml=[]
            for market in ('game_margin_home','game_total'):
                candidates=idx.get((gid,market),[])
                if len(candidates)!=1:break
                c=candidates[0];selected=c.get('selected',{});model=selected.get('model');when=dt(c.get('generated_at_utc'));v=number(c.get('predictions',{}).get(model))
                if model not in ('current','ridge','random_forest','gradient_boosting','xgboost','research_efficiency_ridge_v1','combined_total_v1') or v is None or not when or not generated<=when<=now<kick or dt(c.get('kickoff_utc'))!=kick or dt(c.get('source_forecast_at_utc'))!=generated:break
                if model=='research_efficiency_ridge_v1':
                    p=c.get('expanded_margin_source',{})
                    if market!='game_margin_home' or selected.get('reason')!='approved_expanded_margin' or p.get('game_id')!=gid or p.get('projected_margin_home')!=v or p.get('home')!=g['home'] or p.get('away')!=g['away'] or dt(p.get('kickoff_utc'))!=kick:break
                if model=='combined_total_v1':
                    from research.select_combined_total import valid_selection
                    if not valid_selection(c):break
                ml.append(v)
            if len(ml)!=2:continue
            rows=[q for q in odds.get('games',[]) if odds.get('bookmaker')=='draftkings' and q.get('bookmaker')=='draftkings' and q.get('home')==g['home'] and q.get('away')==g['away'] and dt(q.get('commence_time'))==kick and q.get('provider_timestamp_status')=='valid']
            if len(rows)!=1:continue
            q=rows[0]
            for market,field in (('margin','home_spread'),('total','total')):
                line=number(q.get(field));quoted=dt(q.get(field+'_last_verified_at_utc'));obs=dt(q.get(field+'_observed_at_utc'))
                if line is not None and quoted and obs and quoted<=obs<=now<kick and now-obs<=timedelta(hours=36):quote_lines[market]=(-line if market=='margin' else line,obs.isoformat(),quoted.isoformat())
        else:
            regular=[number(g.get('regular',{}).get(k)) for k in ('home_margin','total')];ml=[number(g.get('ml',{}).get(k)) for k in ('home_margin','total')]
            q=g.get('lines',{})
            if q.get('source')!='DraftKings via ParlayAPI' or q.get('display_only') or not q.get('event_id'):continue
            obs=dt(q.get('observed_at'))
            for market,field in (('margin','home_spread'),('total','total')):
                line=number(q.get(field));quoted=dt(q.get(field+'_updated_at'))
                if line is not None and quoted and obs and quoted<=obs<=now<kick and now-obs<=timedelta(hours=36):quote_lines[market]=(-line if market=='margin' else line,obs.isoformat(),quoted.isoformat())
        if not quote_lines or any(n is None for n in (*regular,*ml)):continue
        out.append({'id':gid,'season':doc.get('season'),'home':g['home'],'away':g['away'],'kickoff':kick.isoformat(),'source_forecast_at':generated.isoformat(),'regular':regular,'ml':ml,'quote_lines':quote_lines})
    return out


def seed_forecast(row,market,sport,seed,now):
    """Separate historical proxy seed; used only prospectively after training."""
    if not isinstance(seed,dict) or seed.get('sport')!=sport:return None
    trained=dt(seed.get('trained_at'));m=seed.get('markets',{}).get(market,{})
    last=dt(m.get('last_available'))
    try:
        if not trained or not last or not last<=trained<=now or int(m.get('samples',0))<200:return None
        x=np.array(vector(row));mean=np.array(m['mean'],dtype=float);scale=np.array(m['scale'],dtype=float);coef=np.array(m['coef'],dtype=float)
        if not(x.shape==mean.shape==scale.shape==coef.shape) or not all(np.all(np.isfinite(a)) for a in (mean,scale,coef)) or np.any(scale<=0):return None
        correction=float(((x-mean)/scale)@coef + float(m['intercept']))
        if not math.isfinite(correction):return None
        return base(row,market,'ml')+float(np.clip(correction,-CAP[sport],CAP[sport]))
    except (TypeError,ValueError,KeyError):return None


def upcoming_forecasts(root,sport,rows,now):
    source=upcoming(root,sport,now)
    fits={m:fit_corrections(rows,m,sport,now) for m in MARKETS}
    seed_path=root/'lab/data/self-correcting-ncaaf-seed.json'
    seed=read(seed_path) if sport=='ncaaf' and seed_path.exists() else None
    out=[]
    for r in source:
        record={k:r[k] for k in ('id','season','home','away','kickoff','source_forecast_at')}
        record['markets']={}
        for market,(line,observed,quoted) in r['quote_lines'].items():
            fit=fits[market];values=forecast(r,market,sport,fit)
            seeded=seed_forecast(r,market,sport,seed,now)
            if seeded is not None:values['historical_seed']=seeded
            if fit is None and seeded is None:continue
            record['markets'][market]={'line':line,'quoted_at':quoted,'observed_at':observed,'trained_games':fit['n'] if fit else 0,'historical_seed_games':seed['markets'][market]['samples'] if seeded is not None else 0,'forecasts':{k:round(v,4) for k,v in values.items()}}
        if record['markets']:out.append(record)
    return {'status':'experimental' if out else 'insufficient_verified_history_or_current_quotes','training_games':{m:sum(r['market']==m and dt(r['available_at'])<now for r in rows) for m in MARKETS},'upcoming':out}


def snapshot_updates(existing,sport,candidates,now):
    """One immutable, early research snapshot per game-market; not an official lock."""
    indexed={str(r['key']):r for r in existing if isinstance(r,dict) and r.get('key')}
    for g in candidates['upcoming']:
        kickoff=dt(g['kickoff'])
        source=dt(g.get('source_forecast_at'))
        if not kickoff or not source or not source<=now or not timedelta(0)<kickoff-now<=timedelta(hours=24):continue
        for market,m in g['markets'].items():
            quoted=dt(m.get('quoted_at'));observed=dt(m.get('observed_at'))
            if not (quoted and observed and quoted<=observed<=now<kickoff and number(m.get('line')) is not None):continue
            key='|'.join((sport,g['id'],g['kickoff'],market))
            if key not in indexed:
                indexed[key]={'key':key,'sport':sport,'game_id':g['id'],'season':g['season'],'home':g['home'],'away':g['away'],'kickoff':g['kickoff'],'captured_at':now.isoformat(),'source_forecast_at':g['source_forecast_at'],'market':market,**copy.deepcopy(m)}
    return sorted(indexed.values(),key=lambda r:(r['kickoff'],r['key']))


def prospective_grades(records,actual_rows,sport,now):
    """Only if the same outcome has an independently verified frozen archive row."""
    observed={}
    for r in actual_rows:
        available=dt(r['available_at'])
        if available and available<now:observed[(r['id'],r['kickoff'],r['market'])]=r
    scored={}
    for market in MARKETS:
        rr=[];pp=[]
        for r in records:
            if r.get('sport')!=sport or r.get('market')!=market:continue
            k=dt(r.get('kickoff'));c=dt(r.get('captured_at'));src=dt(r.get('source_forecast_at'));obs=dt(r.get('observed_at'));q=dt(r.get('quoted_at'))
            if not(k and c and src and obs and q and src<=c<k and q<=obs<=c):continue
            final=observed.get((r.get('game_id'),r.get('kickoff'),market))
            if final and final['season']==r.get('season') and isinstance(r.get('forecasts'),dict) and number(r.get('line')) is not None:
                f={m:number(x) for m,x in r['forecasts'].items() if m in METHODS and number(x) is not None}
                if 'regular' not in f or 'ml' not in f:continue
                rr.append({**final,'line':r['line']});pp.append(f)
        scored[market]=summarize(rr,pp,market)
    return scored

def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path('.'));p.add_argument('--output',type=Path,default=Path('lab/data/self-correcting-game-lab.json'));p.add_argument('--snapshots',type=Path,default=Path('lab/data/self-correcting-snapshots.json'));a=p.parse_args()
    now=datetime.now(timezone.utc)
    previous=read(a.snapshots).get("records",[]) if a.snapshots.exists() else []
    report={"research_only":True,"generated_at_utc":now.isoformat(),"method":"Chronological capped residual ridge, bias and boosted challengers; no production changes. Fits use only completed earlier frozen forecasts; conservative eight-hour result delay; missing DK lines are never estimated.","sports":{}}
    for sport in SPORTS:
        rs=nfl_archive(a.root) if sport=='nfl' else college_archive(a.root,sport)
        report['sports'][sport]={'replay':replay(rs,sport)}
        candidates=upcoming_forecasts(a.root,sport,rs,now)
        report['sports'][sport]['forecast']=candidates
        previous=snapshot_updates(previous,sport,candidates,now)
        report['sports'][sport]['prospective']=prospective_grades(previous,rs,sport,now)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    old=read(a.output) if a.output.exists() else {}
    if {k:v for k,v in old.items() if k!='generated_at_utc'}!={k:v for k,v in report.items() if k!='generated_at_utc'}:
        a.output.write_text(json.dumps(report,separators=(',',':'))+'\n')
    a.snapshots.parent.mkdir(parents=True,exist_ok=True)
    new_snapshots={'research_only':True,'records':previous}
    if not a.snapshots.exists() or read(a.snapshots)!=new_snapshots:a.snapshots.write_text(json.dumps(new_snapshots,separators=(',',':'))+'\n')
    print('Research-only replay', {s:{m:r['heldout_games'] for m,r in v['replay'].items()} for s,v in report['sports'].items()})


if __name__=='__main__':main()
