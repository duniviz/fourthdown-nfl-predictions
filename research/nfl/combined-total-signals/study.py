"""Research-only combined totals residual test. Fixed 2023 selection; no production write."""
import argparse,json,itertools,hashlib
from pathlib import Path
import numpy as np,pandas as pd
def metric(pred,actual,line):
    p=np.asarray(pred,float); a=np.asarray(actual,float); l=np.asarray(line,float)
    ok=np.isfinite(p)&np.isfinite(a); g=ok&np.isfinite(l)&(a!=l)&(p!=l)
    return dict(n=int(ok.sum()),mae=round(float(np.mean(abs(p[ok]-a[ok]))),6),bias=round(float(np.mean(p[ok]-a[ok])),6),hits=int(((p-l)*(a-l)>0)[g].sum()),misses=int(g.sum()-((p-l)*(a-l)>0)[g].sum()),pushes=int((ok&(a==l)).sum()),no_pick=int((ok&(p==l)&(a!=l)).sum()))
def main():
    p=argparse.ArgumentParser();p.add_argument('--qbr',type=Path,required=True);p.add_argument('--fg',type=Path,required=True);p.add_argument('--context',type=Path,required=True);p.add_argument('--officials',type=Path,required=True);p.add_argument('--fourth',type=Path);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    q=json.loads(a.qbr.read_text()); b=pd.DataFrame([dict(id=r['game_id'],season=r['season'],week=r['week'],actual=r['actual_total'],line=r['market'],base=r['predictions']['ridge_base'],qbr=r['predictions']['ridge_qbr']-r['predictions']['ridge_base']) for r in q['rows']])
    def attach(x,cols):
        nonlocal b
        v=x[['id','season','week','actual','line']+cols].rename(columns={k:k+'_source' for k in ['actual','line','season','week']})
        b=b.merge(v,on='id',how='inner',validate='one_to_one')
        for k in ['actual','line','season','week']:
            b=b[np.isclose(b[k],b[k+'_source'],rtol=0,atol=1e-6)].drop(columns=k+'_source')
    f=pd.read_csv(a.fg);f['fg_opportunity']=f.opportunity-f.base;f['fg_recent_kicker']=f.recent_kicker-f.base;attach(f,['fg_opportunity','fg_recent_kicker'])
    c=pd.read_csv(a.context).rename(columns={'pace_delta':'pace'});attach(c,['pace'])
    r=pd.read_csv(a.officials).rename(columns={'team_delta':'team_penalties'});attach(r,['team_penalties'])
    signals=['qbr','fg_opportunity','fg_recent_kicker','pace','team_penalties']
    if a.fourth:
        t=pd.read_csv(a.fourth).rename(columns={'game_id':'id','total':'line','delta':'fourth_down'});attach(t,['fourth_down']);signals.append('fourth_down')
    b=b[b.season.between(2023,2026)].dropna(subset=['base','actual','line']+signals).sort_values(['season','week','id'])
    # Predeclared finite simple grid: baseline, single or pair residuals from 0.25, 0.5, 1.0;
    # never choose both FG-related residuals. No group weights selected using held-out games.
    combos=[{}]
    for size in [1,2]:
        for cols in itertools.combinations(signals,size):
            if 'fg_opportunity' in cols and 'fg_recent_kicker' in cols:continue
            combos += [dict(zip(cols,w)) for w in itertools.product([.25,.5,1.],repeat=size)]
    def pred(z,weights):return sum([z[k]*v for k,v in weights.items()],start=pd.Series(0.,index=z.index))
    tune=b[b.season==2023]
    def ranking(w):
        r=metric(tune.base+pred(tune,w),tune.actual,tune.line)
        return (-r['hits'],r['mae'],len(w),sum(w.values()),str(w))
    best=min(combos,key=ranking);fgq=[w for w in combos if 'qbr'in w and bool(set(w)&{'fg_opportunity','fg_recent_kicker'})]
    best_fgq=min(fgq,key=ranking); fixed={"qbr_only":{"qbr":1.},"fg_recent_only":{"fg_recent_kicker":1.},"equal_qbr_fg":{"qbr":.5,"fg_recent_kicker":.5},"full_qbr_fg":{"qbr":1.,"fg_recent_kicker":1.},"selected":best,"selected_qbr_fg":best_fgq,"base":{}}
    reports={}; archive={}; archive_rows=pd.DataFrame(q['archive']).rename(columns={'game_id':'id','line':'dk_line','actual':'dk_actual'})
    ar=b.merge(archive_rows,on='id',how='inner',validate='one_to_one');ar=ar[np.isclose(ar.actual,ar.dk_actual,rtol=0,atol=1e-6)]
    for name,w in fixed.items():
        reports[name]={'weights':w,'seasons':{str(y):metric(z.base+pred(z,w),z.actual,z.line) for y,z in b.groupby('season')}}
        h=b[b.season>=2024];reports[name]['holdout']=metric(h.base+pred(h,w),h.actual,h.line)
        archive[name]={}
        for k in ['regular','ml']:
            ss=ar.dropna(subset=[k]);archive[name][k]=metric(ss[k]+pred(ss,w),ss.dk_actual,ss.dk_line)
    result={"study":"Combined NFL totals residual replay (research only)","inputs_sha256":{k:hashlib.sha256(v.read_bytes()).hexdigest() for k,v in vars(a).items() if isinstance(v,Path) and k!="output"},"signals":signals,"sample":b.groupby('season').size().to_dict(),"tune":2023,"holdouts":[2024,2025,2026],"grid_size":len(combos),"primary":"maximum O/U hits in 2023; tie-break MAE, fewer signals, smaller total weight","results":reports,"official":archive,"caveats":["Strict priors independently constructed before targets by each source; baseline is QBR research Ridge, not production", "This joint selection does not use 2024–26 results; earlier standalone explorations had already inspected these years", "Schedule market lines used solely to grade, not verified DK; exact archive separate", "Archive overlays are retrospective forecasts, not frozen candidate snapshots", "Current game observed weather, untimestamped injuries and actual official assignments excluded; no future data in team-penalty or pace inputs", "Promote only after independently frozen prospective evidence; no production changes."]}
    a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
if __name__=='__main__':main()
