"""Research-only exhaustive group subset search, tune 2022–23, untouched test 2024–26."""
import argparse, itertools, json, sys, math
from pathlib import Path
from datetime import datetime,timedelta
from collections import defaultdict
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier,HistGradientBoostingRegressor
from sklearn.linear_model import Ridge,LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'qb-power-competitive-efficiency'))
from study import load, features, metrics, norm, finite

# The 4 context variables are always included. The seven remaining feature groups
# cover every other column of the independently built QB/competitive experiment.
GROUPS={'rating':[4,5],
        'scoring':[6,7,20,21],
        'overall_efficiency':[8,9,14,15,22,23,28,29],
        'pace_red_zone':[10,11,18,24,25,32],
        'passing_rushing_detail':[12,13,16,17,19,26,27,30,31,33],
        'qb_power':list(range(34,38)),
        'competitive':list(range(38,54))}
STRENGTHS=[('light',25,.2),('medium',100,.05),('heavy',400,.0125)]
PROB_BLEND=[0.,.5,1.]
OBJECTIVES=['winner_hits','brier','ats_hits','ou_hits','margin_mae','total_mae']
VARIANTS=640
def subset(mask):
    return [0,1,2,3]+sorted(x for i,indices in enumerate(GROUPS.values()) if mask&(1<<i) for x in indices)
def tag(mask,mode):return f'{mask:03d}-{mode}'
def split(rows,year):
    train=[r for r in rows if r['season']<year];test=[r for r in rows if r['season']==year]
    x=np.array([r['both'] for r in train]);xt=np.array([r['both'] for r in test])
    ma=np.array([r['actual_margin'] for r in train]);to=np.array([r['actual_total'] for r in train])
    a=np.array([r['actual_margin'] for r in test]);b=np.array([r['actual_total'] for r in test])
    sp=np.array([r['spread'] for r in test],float);tl=np.array([r['total_line'] for r in test],float)
    return x,xt,ma,to,a,b,sp,tl,test

def models(x,xt,ma,to,cols,requested=None):
    xx=x[:,cols];xt=xt[:,cols];res={}
    def lin(alpha,c):
        m=make_pipeline(StandardScaler(),Ridge(alpha=alpha)).fit(xx,ma).predict(xt)
        t=make_pipeline(StandardScaler(),Ridge(alpha=alpha)).fit(xx,to).predict(xt)
        p=make_pipeline(StandardScaler(),LogisticRegression(C=c,max_iter=1000)).fit(xx[ma!=0],ma[ma!=0]>0).predict_proba(xt)[:,1]
        return np.array([p,m,t])
    for name,a,c in STRENGTHS:
        if requested is None or name in requested or (name=='medium' and 'blend' in requested):res[name]=lin(a,c)
    if requested is None or any(k in requested for k in ['tree','blend']):
        kw=dict(max_iter=80,max_leaf_nodes=7,min_samples_leaf=30,l2_regularization=20,random_state=42)
        p=HistGradientBoostingClassifier(**kw).fit(xx[ma!=0],ma[ma!=0]>0).predict_proba(xt)[:,1]
        m=HistGradientBoostingRegressor(**kw).fit(xx,ma).predict(xt)
        t=HistGradientBoostingRegressor(**kw).fit(xx,to).predict(xt)
        res['tree']=np.array([p,m,t])
        if 'medium' in res:res['blend']=.5*res['medium']+.5*res['tree']
    return res if requested is None else {k:v for k,v in res.items() if k in requested}

def aggregate(reports,years,tag):
    rr=[reports[str(y)][tag] for y in years]
    out={k:sum(r[k] for r in rr) for k in ['games','decisive','winner_hits','ats_n','ats_hits','ou_n','ou_hits']}
    for k,n in [('brier','decisive'),('margin_mae','games'),('total_mae','games')]:
        out[k]=sum(r[k]*r[n] for r in rr)/out[n]
    return out
def criteria(obj,s):
    if obj=='winner_hits':return (-s['winner_hits'],s['brier'])
    if obj=='ats_hits':return (-s['ats_hits'],s['margin_mae'])
    if obj=='ou_hits':return (-s['ou_hits'],s['total_mae'])
    return (s[obj],)
def run(rows):
    tune={};hold={};preds={}
    assert sorted([i for v in GROUPS.values() for i in v])==list(range(4,54))
    with threadpool_limits(limits=2):
        for y in (2022,2023):
            x,xt,ma,to,a,b,sp,tl,_=split(rows,y);summary={}
            for mask in range(128):
                for mode,pr in models(x,xt,ma,to,subset(mask)).items():
                    summary[tag(mask,mode)]=metrics(*pr,a,b,sp,tl)
                if mask%32==0:print('tune',y,mask,len(summary),flush=True)
            tune[str(y)]=summary
        all_tags=list(tune['2022']);assert len(all_tags)==VARIANTS
        aggregates={k:aggregate(tune,(2022,2023),k) for k in all_tags}
        top={o:sorted(all_tags,key=lambda k:(criteria(o,aggregates[k]),k))[:3] for o in OBJECTIVES}
        selected={o:ls[0] for o,ls in top.items()};baseline=tag(31,'medium')
        finalists=sorted({baseline,*selected.values()})
        print('selected',selected,'finalists',finalists,flush=True)
        for y in (2024,2025,2026):
            x,xt,ma,to,a,b,sp,tl,test=split(rows,y);summary={}
            for mask in sorted({int(k.split('-')[0]) for k in finalists}):
                modes={k.split('-')[1] for k in finalists if int(k.split('-')[0])==mask}
                for mode,pr in models(x,xt,ma,to,subset(mask),modes).items():
                    k=tag(mask,mode);summary[k]=metrics(*pr,a,b,sp,tl)
                    for j,r in enumerate(test):
                        preds.setdefault(r['game_id'],{})[k]=dict(win=float(pr[0,j]),margin=float(pr[1,j]),total=float(pr[2,j]))
            hold[str(y)]=summary
        return tune,top,selected,baseline,hold,preds

def archived(rows,preds,baseline,selected,root):
    locks=json.loads((root/'data/game-official-pregame-locks.json').read_text())['records']
    finals={r['game_id']:r for r in json.loads((root/'data/game-official-results.json').read_text())['rows']}
    by={r['game_id']:r for r in rows}
    def dt(v):return datetime.fromisoformat(v.replace('Z','+00:00'))
    res=defaultdict(list)
    for r in locks:
        gid=r.get('game_id');f=finals.get(gid);t=by.get(gid);p=preds.get(gid)
        if not f or not t or not p or r.get('source')!='DraftKings' or r.get('lock_status')!='official':continue
        try:
            k,fc,c=map(dt,[r['kickoff_utc'],r['forecast_at_utc'],r['captured_at_utc']])
            if dt(t['kickoff'])!=k or not fc<=c<k or not timedelta(minutes=10)<=k-c<=timedelta(minutes=65):continue
            if any(f.get(v)!=r.get(v) for v in ('kickoff_utc','lock_status','forecast_at_utc','dk_at_utc','season','week')):continue
            if norm(r['home'])!=t['home'] or norm(r['away'])!=t['away'] or t['actual_margin']!=f['home_score']-f['away_score'] or t['actual_total']!=f['home_score']+f['away_score']:continue
        except (KeyError,ValueError,TypeError):continue
        for target,market,field,objlist in [('margin','game_margin_home','dk_home_spread',['winner_hits','brier','ats_hits','margin_mae']),('total','game_total','dk_total',['ou_hits','total_mae'])]:
            try:
                q,o=map(dt,[r[field+'_updated_at_utc'],r[field+'_observed_at_utc']])
                if not q<=o<=c or o-q>timedelta(hours=2) or f.get(field)!=r.get(field):continue
                line=float(r[field])*(-1 if target=='margin' else 1)
            except (KeyError,ValueError,TypeError):continue
            for model in ('regular','ml'):
                base=r.get('projected_margin_home' if target=='margin' else 'projected_total')
                if model=='ml':
                    e=r.get('game_ml_card_evidence',{}).get(market,{})
                    try:
                        if not(e.get('game_id')==gid and dt(e['kickoff_utc'])==k and dt(e['source_forecast_at_utc'])==fc and fc<=dt(e['generated_at_utc'])<=dt(e['published_at_utc'])<=c):continue
                        base=e['predictions'][e['selected']['model']]
                    except (KeyError,TypeError,ValueError):continue
                if not finite(base):continue
                actual=t['actual_'+target]
                for obj in objlist:
                    ch=p[selected[obj]];delta=ch[target]-p[baseline][target]
                    item=dict(actual=actual,baseline=base,candidate=base+delta,line=line)
                    if target=='margin' and actual!=0:
                        w=r.get('pregame_simulation',{}).get('models',{}).get(model,{}).get('winner',{})
                        if r.get('pregame_simulation',{}).get('draws')==10000 and sum(w.get(z,0) for z in ('home','away','push'))==10000 and w.get('home',0)+w.get('away',0)>0:
                            prob=w['home']/(w['home']+w['away'])
                            if 0<prob<1:
                                logit=lambda x:math.log(x/(1-x))
                                nv=1/(1+math.exp(-(logit(prob)+logit(ch['win'])-logit(p[baseline]['win']))))
                                item.update(prob=prob,new_prob=nv)
                    res[obj,model].append(item)
    report={}
    for (obj,model),ls in res.items():
        a=np.array([r['actual'] for r in ls]);b=np.array([r['baseline'] for r in ls]);n=np.array([r['candidate'] for r in ls]);l=np.array([r['line'] for r in ls]);w=(a!=0)&(b!=0)&(n!=0);h=(a!=l)&(b!=l)&(n!=l)
        pr=[r for r in ls if 'prob' in r]
        r=dict(n=len(ls),mae_base=float(np.mean(abs(b-a))),mae_candidate=float(np.mean(abs(n-a))),decisions=int(h.sum()),market_base=int((h&(np.sign(b-l)==np.sign(a-l))).sum()),market_candidate=int((h&(np.sign(n-l)==np.sign(a-l))).sum()))
        if obj in ('winner_hits','brier','ats_hits','margin_mae'):
            r.update(winner_n=int(w.sum()),winner_base=int((w&(np.sign(b)==np.sign(a))).sum()),winner_candidate=int((w&(np.sign(n)==np.sign(a))).sum()),probability_n=len(pr),
                     brier_base=float(np.mean([(v['prob']-(v['actual']>0))**2 for v in pr])) if pr else None,
                     brier_candidate=float(np.mean([(v['new_prob']-(v['actual']>0))**2 for v in pr])) if pr else None,
                     probability_winner_base=sum((v['prob']>=.5)==(v['actual']>0) for v in pr),
                     probability_winner_candidate=sum((v['new_prob']>=.5)==(v['actual']>0) for v in pr))
        report.setdefault(obj,{})[model]=r
    return report

def main():
    p=argparse.ArgumentParser();p.add_argument('--cache',type=Path,required=True);p.add_argument('--output',type=Path,required=True);arg=p.parse_args()
    sched,obs,cov=load(arg.cache);rows=features(sched,obs)
    tune,top,selected,base,hold,preds=run(rows)
    archive=archived(rows,preds,base,selected,Path(__file__).resolve().parents[3])
    agg={k:aggregate(hold,(2024,2025,2026),k) for k in hold['2024']}
    out=dict(research_only=True,production_changed=False,scope='7 binary feature groups x 5 model/regularization variants =640 per target. 2022–23 tune only; evaluate only selected six objective winners and fixed baseline on 2024–26. Separate logistic winner, margin and total ridge; HGB and 50/50 blend. No target-week data. QB prior primary only.',groups=GROUPS,coverage=cov,baseline=base,variants=VARIANTS,tune_top=top,tune_selected=selected,tune_aggregates={k:aggregate(tune,(2022,2023),k) for k in {base,*[k for a in top.values() for k in a]}},holdout_years=hold,holdout_aggregate=agg,official_archive_replay=archive)
    arg.output.write_text(json.dumps(out,indent=2)+'\n')
    print(json.dumps(dict(agg=agg,archive=archive),indent=2),flush=True)
if __name__=='__main__':main()
