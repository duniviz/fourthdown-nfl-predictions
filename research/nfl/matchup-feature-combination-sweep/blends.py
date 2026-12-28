"""Pairwise finalist blending. Select entirely on the original tuning seasons."""
import argparse, itertools,json
from pathlib import Path
import numpy as np
from threadpoolctl import threadpool_limits
from sweep import load,features,split,models,subset,tag,metrics,aggregate,criteria,archived,OBJECTIVES

def predictions(rows,year,candidates):
    x,xt,ma,to,a,b,sp,tl,test=split(rows,year)
    ps={}
    for mask in sorted({int(k.split('-')[0]) for k in candidates}):
        modes={k.split('-')[1] for k in candidates if int(k.split('-')[0])==mask}
        for mode,pred in models(x,xt,ma,to,subset(mask),modes).items():ps[tag(mask,mode)]=pred
    return ps,a,b,sp,tl,test

def run(rows,report):
    pool=sorted({report['baseline'],*[k for ls in report['tune_top'].values() for k in ls]})
    definitions={k:(k,k,1.) for k in pool}
    for a,b in itertools.combinations(pool,2):
        for w in (.25,.50,.75): definitions[f'{a}|{b}|{w:.2f}']=(a,b,w)
    def predict(ps,k):
        a,b,w=definitions[k];return w*ps[a]+(1-w)*ps[b]
    tune={};hold={};preds={}
    with threadpool_limits(limits=2):
        for y in [2022,2023]:
            ps,*targets,_=predictions(rows,y,pool)
            tune[str(y)]={k:metrics(*predict(ps,k),*targets) for k in definitions}
        scores={k:aggregate(tune,[2022,2023],k) for k in definitions}
        selected={o:min(definitions,key=lambda k:(criteria(o,scores[k]),k)) for o in OBJECTIVES}
        base=report['baseline'];finalists={base,*selected.values()}
        active=sorted({v for k in finalists for v in definitions[k][:2]})
        for y in [2024,2025,2026]:
            ps,*targets,test=predictions(rows,y,active);hold[str(y)]={}
            for k in finalists:
                p=predict(ps,k);hold[str(y)][k]=metrics(*p,*targets)
                for j,r in enumerate(test):preds.setdefault(r['game_id'],{})[k]=dict(win=float(p[0,j]),margin=float(p[1,j]),total=float(p[2,j]))
    archive=archived(rows,preds,base,selected,Path(__file__).resolve().parents[3])
    return dict(pool=pool,variants=len(definitions),new_pairwise_blends=len(definitions)-len(pool),selected=selected,baseline=base,tune={k:scores[k] for k in finalists},holdout_years=hold,holdout_aggregate={k:aggregate(hold,[2024,2025,2026],k) for k in finalists},official_archive_replay=archive)

def main():
    p=argparse.ArgumentParser();p.add_argument('--cache',type=Path,required=True);p.add_argument('--sweep',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    s,o,c=load(a.cache);rows=features(s,o);r=run(rows,json.loads(a.sweep.read_text()))
    a.output.write_text(json.dumps(r,indent=2)+'\n')
    print(json.dumps(r,indent=2),flush=True)
if __name__=='__main__':main()
