"use strict";
globalThis.collegeRecord = {
  coverage(d, visible) {
    const c=d.odds_coverage;
    if(!c) return visible+" scheduled game"+(visible===1?"":"s")+" with DraftKings lines in this update.";
    if(c.status!=="checked") return "DraftKings was not verified in this update ("+c.status.replaceAll("_"," ")+").";
    const unmatched=c.unmatched_events ? " · "+c.unmatched_events+" sportsbook events not matched to a verified game in this slate" : "";
    return visible+" upcoming with DraftKings lines · "+c.draftkings_events+" DraftKings events returned at refresh"+unmatched+".";
  },
  summary(node, d) {
    const labels={winner:"Winner",spread:"Spread",total:"Over/under"};
    const lines=[];
    if(d.market_trial) for(const [key,label] of Object.entries(labels)){
      const s=d.market_trial[key];
      if(!s?.captured) continue;
      const p=s.paired,n=p.games;
      const paired=n ? " · Same-game hits: Regular "+p.regular_hits+"/"+n+", ML "+p.ml_hits+"/"+n+
        ", line-blend "+p.hybrid_hits+"/"+n+(key==="winner"?", DK favorite "+p.draftkings_hits+"/"+n:"") : " · No comparable final picks yet";
      const m=s.models.hybrid;
      const baseline=n ? "" : ["regular","ml"].map(model=>{
        const g=s.models[model], total=g.hit+g.miss;
        return total ? " · "+(model==="ml"?"ML":"Regular")+" "+g.hit+"/"+total : "";
      }).join("");
      lines.push(label+": "+s.graded+"/"+s.captured+" locks graded"+paired+baseline+
        (m.push?" · "+m.push+" pushes":"")+(m.no_pick?" · "+m.no_pick+" blend no-picks":"")+
        (m.unavailable?" · "+m.unavailable+" without an earlier line":""));
    }
    if(!lines.length) lines.push("No verified DraftKings pregame locks for the comparison yet.");
    node.replaceChildren(...lines.map(t=>{const p=document.createElement("p");p.textContent=t;return p;}));
  }
};
