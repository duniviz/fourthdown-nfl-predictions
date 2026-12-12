"""Research only: season-forward FBS group weighting and direct Regular sensitivity."""
import argparse
from collections import defaultdict
from pathlib import Path
import json
import numpy as np
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits
import fbs_history as historic
f=historic.f

# Multiplying a standardized column by sqrt(w) corresponds to an alpha / w
# L2 penalty on its coefficient in standardized units. Score form includes the
# first four component averages, Elo, and the derived Regular margin/total.
GRID={
    'live':({},.55),
    'form_favor':({'form':3},.55),
    'form_shrink':({'form':.35},.55),
    'advanced_favor':({'advanced':3},.55),
    'advanced_shrink':({'advanced':.35},.55),
    'pace_favor':({'pace':3},.55),
    'pace_shrink':({'pace':.35},.55),
    'ridge_30':({},.30),
    'ridge_80':({},.80),
}
REGULAR_WEIGHTS=(.30,.50,.70,.90,1.)
DEV=(2023,2024)
HOLDOUT=(2025,2026)
def feature_scale(width,weights):
    if width not in (26,39):raise ValueError(f'Unexpected FBS vector width {width}')
    # Missingness indicators stay at weight 1.
    groups={'form':(0,1,2,3,8,10,11),'advanced':(*range(12,18),*range(19,25)),
            'pace':(26,27,28,29,31,32,33,34,36,37) if width==39 else ()}
    scale=np.ones(width)
    for name,weight in weights.items(): scale[list(groups[name])]=np.sqrt(weight)
    return scale

def train_predict(train, tests):
    if not tests:return {}
    live=f.train(train)
    train_x=np.asarray([r[1] for r in train],dtype=float)
    test_x=np.asarray([r[1] for r in tests],dtype=float)
    score=np.asarray([g.scores for g,_,_ in train],dtype=float)
    targets=np.column_stack((score[:,0]-score[:,1],score.sum(axis=1)))
    year=np.asarray([r[0].season for r in train])
    recency=np.exp2((year-year.max())/f.HISTORY_HALF_LIFE)
    scaler=StandardScaler().fit(train_x)
    x=scaler.transform(train_x); t=scaler.transform(test_x)
    predictors={}
    with threadpool_limits(limits=2):
        boost=np.column_stack([b.predict(test_x) for _,b in live])
        base_ridge=np.column_stack([r.predict(test_x) for r,_ in live])
        for name,(groups,ridge_share) in GRID.items():
            if not groups:
                rid=base_ridge
            else:
                scale=feature_scale(x.shape[1],groups)
                rid=Ridge(alpha=35).fit(x*scale,targets,sample_weight=recency).predict(t*scale)
            mix=ridge_share*rid+(1-ridge_share)*boost
            predictors[name]={r[0].id:f.prediction(v) for r,v in zip(tests,mix,strict=True)}
    expected={r[0].id:f.prediction(v) for r,v in zip(tests,f.predict(live,tests),strict=True)}
    if predictors['live']!=expected:raise RuntimeError('Live recreation differs from production prediction')
    return predictors

def regular(g,x,old,weight):
    score_edge=(x[0]+x[3]-x[2]-x[1])/2
    return f.prediction((weight*score_edge+(1-weight)*x[8]/20+(0 if g.neutral else 2.4),old[1]))

def select(dev,name,mode):
    # Use both development years only, line-free: count no-pick as incorrect
    # in winner objective. Identical folds for score MAE, break all ties to live.
    out={}; baseline='live' if name=='ml' else '0.7'
    for y in DEV:
        for k, stats in dev[y][name].items():
            if k not in out:out[k]=[0,0.,0.]
            out[k][0]+=stats['dev_winner_count']
            out[k][1]+=stats['games']*stats['mae_margin'][1]
            out[k][2]+=stats['games']*stats['mae_total'][1]
    return min(out,key=lambda k:((-out[k][0],out[k][1]) if mode=='margin' else (out[k][2],))+(k!=baseline,k))

def grade(rows,picks,base):
    a=historic.assess(rows,picks,base)
    a['dev_winner_count']=sum((p:=picks[g.id]['home_margin'])!=0 and (g.scores[0]-g.scores[1])!=0
      and (p>0)==(g.scores[0]>g.scores[1]) for g,_,_ in rows)
    return a

def run(cache,output):
    schedules,rows,pace_rows,drives,sig=historic.load(cache)
    dev={}; result={}; selection=None
    for y in (*DEV,*HOLDOUT):
        test=[r for r in rows if r[0].season==y]
        train=historic.past_rows(rows,test[0][0].time,before_season=y)
        pace=[r for r in test if historic.pace.ineligible_reason(r[0],schedules[y],drives,sig,historic.NOW,f.FINAL_GUARD) is None]
        eligible={r[0].id for r in pace}
        base=[r for r in test if r[0].id not in eligible]
        preds=defaultdict(dict)
        for a,b in ((train,base),([pace_rows[r[0].id] for r in train],[pace_rows[r[0].id] for r in pace])):
            for k,maps in train_predict(a,b).items():preds[k].update(maps)
        regs={str(w):{g.id:regular(g,x,prev,w) for g,x,prev in test} for w in REGULAR_WEIGHTS}
        assert all(regs['0.7'][g.id]==f.prediction(prev) for g,_,prev in test)
        meta={'train_games':len(train),'test_games':len(test),'pace_games':len(eligible)}
        if y in DEV:
            dev[y]={**meta,'ml':{k:grade(test,v,preds['live']) for k,v in preds.items()},
                   'regular':{k:grade(test,v,regs['0.7']) for k,v in regs.items()}}
        if y==DEV[-1]:
            selection={family:{target:select(dev,family,target) for target in ('margin','total') if target=='margin' or family=='ml'} for family in ('ml','regular')}
            print('dev-selected',selection,flush=True)
        if y in HOLDOUT:
            m=preds[selection['ml']['margin']]
            t=preds[selection['ml']['total']]
            # Only keep each development-picked method on its chosen target.
            merged={g.id:f.prediction((m[g.id]['home_margin'],t[g.id]['total'])) for g,_,_ in test}
            result[y]={**meta,'ml':grade(test,merged,preds['live']),
                       'regular':grade(test,regs[selection['regular']['margin']],regs['0.7'])}
            print('holdout',y,result[y],flush=True)
        output.write_text(json.dumps({'development':dev,'selection':selection,'holdout':result},indent=2)+'\n')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cache',type=Path,default=Path('cache'))
    p.add_argument('--output',type=Path,default=Path('fbs_feature_weights_results.json'))
    a=p.parse_args();run(a.cache,a.output)
