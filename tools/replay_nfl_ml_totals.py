"""Reconstruct prior-week challengers, not historical forecasts or grades."""
import argparse, json
from pathlib import Path
from tools.nfl_ml_totals_features import load_inputs,build_features,replay,fit,predict
from tools.nfl_ml_totals_lab import (read,index,verified_lock,final_total,prior_pairs,cutoff,bounded,miss_correction,classifier,
    summary,clock,payload,PATH,sim_probability,signature)
from live.game_pregame_observations import dt
import numpy as np
from sklearn.metrics import brier_score_loss,log_loss

def main():
    p=argparse.ArgumentParser();p.add_argument("--work-dir",type=Path,required=True);p.add_argument("--output",type=Path,required=True);args=p.parse_args()
    rows=build_features(*load_inputs(args.work_dir));z=replay(rows)
    historical=[]
    for year,g in z.groupby("season"):
        d=g[g.actual!=g.line]
        y=(d.actual>d.line).astype(int)
        historical.append({"season":int(year),"games":len(g),"decisions":len(d),
          "simple_mae":round(abs(g.base-g.actual).mean(),4),"advanced_mae":round(abs(g.residual-g.actual).mean(),4),
          "market_mae":round(abs(g.line-g.actual).mean(),4),
          "simple_hits":int(((d.base>d.line)==y).sum()),"advanced_hits":int(((d.residual>d.line)==y).sum()),
          "direct_hits":int(((d.prob>.5)==y).sum()),"direct_brier":round(brier_score_loss(y,d.prob),6)})
    locks=read(Path("data/game-official-pregame-locks.json"),{})["records"]
    finals=read(Path("data/game-official-results.json"),{})["rows"];f=index(finals)
    rec=[]
    for r in index(locks).values():
        card=verified_lock(r);actual=final_total(r,f.get(r["game_id"]))
        if not card or actual is None:continue
        g=rows[rows.game_id==r["game_id"]]
        if len(g)!=1:continue
        if g.actual.notna().iloc[0] and float(g.actual.iloc[0])!=actual:continue
        y,w=cutoff(r);models=fit(rows,y,w);total,p=predict(g,models,r["dk_total"])
        ml=round(card["candidate"],2);candidate=float(total.iloc[0]);ppp=float(g.ppp.iloc[0]);line=r["dk_total"]
        candidates={"points_per_play":{"total":bounded(ml,ppp)},"advanced_scoring":{"total":bounded(ml,candidate)},
            "combined_scoring":{"total":bounded(ml,(ppp+candidate)/2)},"advanced_ou":{"over_probability":float(p[0])}}
        earlier=prior_pairs(locks,finals,(y,w),dt(r["forecast_at_utc"]))
        miss=miss_correction(earlier,line,ml);p2=classifier(earlier,line,ml)
        if miss is not None:candidates["learned_miss"]={"total":miss}
        if p2 is not None:candidates["direct_ou"]={"over_probability":p2}
        rec.append(dict(game_id=r["game_id"],season=y,week=w,line=line,ml=ml,actual=actual,ml_probability=sim_probability(r,card),candidates=candidates))
    report={"historical_walk_forward":historical,
        "strict_saved_line_counterfactual":{"matches":len(rec),"summary":summary(rec),
            "weekly":[{"season":s,"week":w,"summary":summary([r for r in rec if cutoff(r)==(s,w)])}
              for s,w in sorted({cutoff(r) for r in rec})]},
        "note":"Fixed choices; historical archives reconstructed retrospectively. Only explicit DraftKings/ParlayAPI official source with exact selected ML receipt and verified actual. No grade changes or prospective proof."}
    for s in [report["strict_saved_line_counterfactual"]["summary"]]+[x["summary"] for x in report["strict_saved_line_counterfactual"]["weekly"]]:
        for v in s.values():v["replayed"]=v.pop("frozen")
    args.output.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    print(json.dumps(report["strict_saved_line_counterfactual"]["summary"],indent=2))
if __name__=="__main__":main()
