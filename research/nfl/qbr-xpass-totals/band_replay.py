"""Research comparison: production band correction with/without QBR delta."""
import argparse,json,math,hashlib
from pathlib import Path
from datetime import timedelta
from collections import defaultdict
from qbr_xpass_totals import metric,paired,iso
from live.publish_regular_total import training,band,PRIOR,SHRINKAGE,CAP,VERSION,MAX_QUOTE_AGE
p=argparse.ArgumentParser();p.add_argument('--pbpdir',type=Path,required=True);p.add_argument('--observations',type=Path,required=True);p.add_argument('--predictions',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--cap',type=float);args=p.parse_args();a=args.pbpdir
locks=json.load(open(a/'game-official-pregame-locks.json'))['records'];finals=json.load(open(a/'game-official-results.json'))['rows']
observed=json.loads(args.observations.read_text())['records']
q=json.loads(args.predictions.read_text());preds={r['game_id']:r for r in q['rows']};archive={r['game_id']:r for r in q['archive']}
byid=defaultdict(list)
for r in observed+locks:byid[r.get('game_id')].append(r)
rows=[]
for r in locks:
 gid=r['game_id'];s=archive.get(gid)
 if s is None or gid not in preds:continue
 forecast=iso(r['forecast_at_utc']);kick=iso(r['kickoff_utc'])
 delta=preds[gid]['predictions']['ridge_qbr']-preds[gid]['predictions']['ridge_base']
 if args.cap is not None:delta=round(max(-args.cap,min(args.cap,delta)),2)
 existing=r.get('regular_total_calibration')
 # Exact historical quote available no later than forecast, with timestamps and identity.
 candidates=[]
 for o in byid[gid]:
  try:
   if o.get('source') not in ('DraftKings','DraftKings via ParlayAPI') or any(o.get(k)!=r.get(k) for k in ('home','away','kickoff_utc')):continue
   quote,obs=iso(o['dk_total_updated_at_utc']),iso(o['dk_total_observed_at_utc'])
   line=float(o['dk_total'])
   if not math.isfinite(line) or line<=0 or not forecast-MAX_QUOTE_AGE<=quote<=obs<=forecast<kick or obs-quote>timedelta(hours=2):continue
   candidates.append((obs,quote,line))
  except (KeyError,ValueError,TypeError):continue
 quote=max(candidates,default=None)
 tr=training(locks,finals,r['season'],r['week'])
 def correction(line):
  cohort=tr[band(line)]
  if not cohort:return 0.,0
  return round(SHRINKAGE*max(-CAP,min(CAP,sum(cohort)/(len(cohort)+PRIOR))),2),len(cohort)
 if isinstance(existing,dict) and existing.get('version')==VERSION and abs(existing['base_total']+existing['delta']-s['regular'])<.011:
  current=s['regular'];applied=existing['delta'];source='saved_band'
 elif quote:
  applied,n=correction(quote[2]);current=s['regular']+applied;source='replay_exact_preforecast' if n else 'no_prior_cohort'
 else:
  applied=0.;current=s['regular'];source='no_preforecast_quote'
 proxy_delta,n=correction(s['line'])
 proxy=(s['regular'] if source=='saved_band' else s['regular']+proxy_delta)
 rows.append({**s,'band_total':current,'band_qbr':current+delta,'qbr_delta':delta,'band_source':source,'band_delta':applied,'proxy_total':proxy,'proxy_qbr':proxy+delta})
def m(rs,b,c):
 a=[r['actual'] for r in rs];l=[r['line'] for r in rs];p=[r[b] for r in rs];q=[r[c] for r in rs]
 return {'base':metric(p,a,l),'new':metric(q,a,l),**paired(p,q,a,l)}
out={'full_exact_archive':m(rows,'band_total','band_qbr'),'exact_quote_band_applied':m([r for r in rows if r['band_source'] in ('saved_band','replay_exact_preforecast')],'band_total','band_qbr'),'final_lock_line_band_proxy_sensitivity':m(rows,'proxy_total','proxy_qbr'),'sources':{k:sum(r['band_source']==k for r in rows) for k in set(r['band_source'] for r in rows)}}
out['cap']=args.cap;out['source_sha256']={x.name:hashlib.sha256(x.read_bytes()).hexdigest() for x in (a/'game-official-pregame-locks.json',a/'game-official-results.json',args.observations,args.predictions)};args.output.write_text(json.dumps(out,indent=2)+'\n');print(json.dumps(out,indent=2))
