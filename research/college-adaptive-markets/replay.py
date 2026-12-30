"""Research only: replay frozen prior models using exact verified archived markets."""
import argparse, hashlib, json, math
from datetime import timedelta
from pathlib import Path
from collections import Counter
import numpy as np
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression, Ridge
from college.market_trial import timestamp, LOCK_START,LOCK_END,MAX_QUOTE_AGE,price_prob
from college_basketball import adaptive_markets as weekly
def rows_for(market, source):
 rows=[]
 d=json.loads(Path(source).read_text())['records']
 for gid,r in d.items():
  l=r['markets'].get(market)
  if not l or 'final' not in r:continue
  k=timestamp(r['kickoff']); c=timestamp(l['captured']); q=l['quote']; qt=timestamp(q['quoted']); qo=timestamp(q['observed'])
  if not (k-LOCK_START<=c<=k-LOCK_END and qo-MAX_QUOTE_AGE<=qt<=qo<=c<k):continue
  h,a=r['final']; i=1 if market=='total' else 0; line= q['values'][0] if i else -q['values'][0] if market=='spread' else 0
  actual=h+a if i else h-a
  if actual==line:continue
  e=l.get('input') if market!='winner' else l.get('earlier_spread_quote')
  early=None
  if e and e['event_id']==q['event_id'] and timestamp(e['quoted'])<=timestamp(e['observed'])<c:
   early=e['values'][0]*(1 if i else -1)
  if early is None:continue
  r0,m0=l['models']['regular'][i],l['models']['ml'][i]
  # line known at decision time; winner market log odds scaled to typical margin
  p=0.5 if market!='winner' else price_prob(q['values'][0])/(price_prob(q['values'][0])+price_prob(q['values'][1]))
  current_spread=(-r['markets']['spread']['quote']['values'][0] if market!='winner' else 0) if r['markets'].get('spread') and timestamp(r['markets']['spread']['captured'])<=c else 0
  x=[r0-line,m0-line,early-line,abs(r0-m0),abs(m0-line),abs(r0-line),line,abs(current_spread)]
  if market=='winner':x+=[math.log(p/(1-p))]
  rows.append(dict(k=k,c=c,act=actual,line=line,r=r0,m=m0,e=early,y=int(actual>line),x=x,variant=l['variant'],p=p))
 return sorted(rows,key=lambda r:r['c'])
def hit(v,x):return int((v-x['line'])*(x['act']-x['line'])>1e-10)
def probhit(v,x):return int((v-.5)*(x['y']-.5)>1e-10)
def available_history(rows, target):
 return [h for h in rows if h['k']+timedelta(hours=8)<=target['c']]
def calculate(market, source):
 rows=rows_for(market, source)
 results=[]
 for x in rows:
  hist=available_history(rows,x)
  if len(hist)<100 or len(set(h['y'] for h in hist))<2:continue
  X=np.array([h['x'] for h in hist]); Y=np.array([h['y'] for h in hist]); Z=np.array([h['act']-h['line'] for h in hist])
  weights=np.array([max(.2,.5**((x['c']-h['k']).total_seconds()/86400/14)) for h in hist])
  outcomes={'regular':hit(x['r'],x),'ml':hit(x['m'],x),'equal_model':hit((x['m']+x['r'])/2,x),'ml_early':hit((x['m']+x['e'])/2,x)}
  if market=='winner':outcomes['draftkings']=probhit(x['p'],x)
  # single predeclared conservative penalty; no grid-search on evaluation.
  for recency,w in [('all',np.ones(len(hist))),('recent',weights)]:
   for mode,cols in [('simple',[0,1,2]),('context',list(range(X.shape[1])))]:
    xs=X[:,cols]; vector=np.array(x['x'])[cols].reshape(1,-1)
    model=make_pipeline(StandardScaler(),LogisticRegression(C=.10,max_iter=1000));model.fit(xs,Y,logisticregression__sample_weight=w)
    outcomes[f'logit_{recency}_{mode}']=probhit(model.predict_proba(vector)[0,1],x)
    model=make_pipeline(StandardScaler(),Ridge(alpha=30));model.fit(xs,Z,ridge__sample_weight=w)
    outcomes[f'ridge_{recency}_{mode}']=hit(x['line']+model.predict(vector)[0],x)
  # adaptive simple blend: choose among fixed alternatives based on prior hit frequency with shrinkage to ML
  opts=[(0,0),(.25,0),(.5,0),(.75,0),(1,0),(1,.25),(1,.5),(1,.75)]
  def pred(z,a,b):return (1-b)*((1-a)*z['r']+a*z['m'])+b*z['e']
  a,b=max(opts,key=lambda p:sum(w*(hit(pred(h,*p),h)-hit(h['m'],h)) for h,w in zip(hist,weights))-2*(abs(1-p[0])+p[1]))
  outcomes['adaptive_blend']=hit(pred(x,a,b),x)
  results.append((x['k'].isoformat()[:10],outcomes,x['variant']))
 print(market,'all',len(rows),'eval',len(results),'from',results[0][0] if results else None)
 summary={}
 for label,f in [('all',lambda z:True),('first',lambda z:z[0]<='2026-12-20'),('second',lambda z:z[0]>'2026-12-20')]:
  part=[r for r in results if f(r)]; sums=Counter()
  for _,o,_ in part:sums.update(o)
  print(label,len(part),dict(sums))
  summary[label]={'games':len(part),'hits':dict(sums)}
 return {'market':market,'total':len(rows),'evaluated_variants':dict(Counter(z[2] for z in results)),'summary':summary}
def weekly_replay(source):
    records=json.loads(Path(source).read_text())["records"]
    results={}
    for market in weekly.MARKETS:
        cache={}; summaries={}
        for x in rows_for(market,source):
            week=weekly.week_start(x["c"]).isoformat()
            if week not in cache:cache[week]=weekly.prepare(records,None,x["c"],2027)
            model=cache[week]["models"].get(market)
            if not model:continue
            p=weekly.estimate(model,x["x"])
            result=summaries.setdefault(week,Counter())
            result.update({"games":1,"regular":hit(x["r"],x),"ml":hit(x["m"],x),"learned":probhit(p,x)})
            if market=="winner":result["draftkings"]+=probhit(x["p"],x)
        results[market]=summaries
    return results
if __name__=='__main__':
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('--source',default='research/ncaa/live/college-basketball/2027.json')
 parser.add_argument('--output',required=True)
 args=parser.parse_args()
 result={'source_sha256':hashlib.sha256(Path(args.source).read_bytes()).hexdigest(),'method':'Prior-only eight-hour availability guard; minimum 100 training games per market; archived locked pregame forecasts; no production changes.','markets':[calculate(m,args.source) for m in ('winner','spread','total')], 'weekly_replay':weekly_replay(args.source)}
 Path(args.output).write_text(json.dumps(result,indent=2)+'\n')
