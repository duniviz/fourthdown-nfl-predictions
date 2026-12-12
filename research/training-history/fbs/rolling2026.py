"""Replay three disjoint late 2026 blocks, retraining through each block cutoff."""
from datetime import datetime,timezone
from pathlib import Path
import argparse,json
import fbs_history as m

def utc(month,day): return datetime(2026,month,day,0,tzinfo=timezone.utc)

def main(cache,output):
    schedules,rows,p_rows,drives,signals = m.load(cache)
    out={}
    for cutoff,upper in [(utc(9,28),utc(10,26)),(utc(10,26),utc(11,23)),(utc(11,23),m.NOW)]:
        tests=[r for r in rows if cutoff<=r[0].time<upper]
        train=m.past_rows(rows,cutoff)
        pace_ok={r[0].id for r in tests if m.pace.ineligible_reason(r[0],schedules[2026],drives,signals,m.NOW,m.f.FINAL_GUARD) is None}
        base=m.model_preds(train,tests,p_rows,pace_ok)
        report={}
        for name,first in [('2014_plus',2014),('last_10',2017),('last_5',2022)]:
            # Includes the as-of part of 2026: 2017–26 is 10 season labels,
            # 2022–26 is 5 season labels. Earlier blocks only had full seasons.
            window=m.past_rows(rows,cutoff,first=first)
            pred=m.model_preds(window,tests,p_rows,pace_ok)
            report[name]={**m.assess(tests,pred,base),'training':len(window),'first_season':first}
        out[cutoff.date().isoformat()]={'all_training':len(train),'pace_count':len(pace_ok),'variants':report}
        output.write_text(json.dumps(out,indent=2)+'\n')
        print(cutoff.date(),report,flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cache',type=Path,default=Path('cache'))
    p.add_argument('--output',type=Path,default=Path('fbs_history_rolling2026.json'))
    a=p.parse_args()
    main(a.cache,a.output)
