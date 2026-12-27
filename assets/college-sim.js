"use strict";
globalThis.collegeSim = (game, options={}) => {
  const s=game.simulation;
  if(s?.draws!==10000 || !s.models?.regular || (!options.allowPartial&&!s.models?.ml)) return null;
  const el=(tag,txt)=>{const e=document.createElement(tag);if(txt!==undefined)e.textContent=txt;return e;};
  const pct=n=>(100*n/s.draws).toFixed(1)+"%";
  const signed=n=>n>0?"+"+n:String(n);
  const details=el(options.inline?"div":"details");details.className="college-sim";
  details.append(el(options.inline?"h3":"summary",options.summary||"10,000 simulations"));
  const note=el("p","How often each outcome happened in the simulation. These are estimates, not guarantees.");note.className="college-sim-note";
  if(!options.summary)details.append(note);
  for(const text of options.notes||[]){
    const n=el("p",text); n.className="college-sim-note"; details.append(n);
  }
  if(game.display_lines?.display_only){
    const source=el("p","Spread and total use the DraftKings line shown via ESPN.");source.className="college-sim-note";
    details.append(source);
  }
  const wrap=el("div");wrap.className="college-sim-grid";
  for(const [m,name] of [["regular","Our projection"],["ml","ML projection"]]){
    const x=s.models[m]; if(!x)continue;
    const section=el("section");
    section.append(el("h4",name));
    const list=el("dl");
    function add(label,value){list.append(el("dt",label),el("dd",value));}
    if(x.winner){
      add(game.away+" wins",pct(x.winner.away));
      add(game.home+" wins",pct(x.winner.home));
      if(options.winnerPushLabel&&x.winner.push)add(options.winnerPushLabel,pct(x.winner.push));
    }
    if(x.spread){
      add(game.away+" "+signed(-s.line.home_spread)+" covers",pct(x.spread.away));
      add(game.home+" "+signed(s.line.home_spread)+" covers",pct(x.spread.home));
      if(x.spread.push)add("Spread push",pct(x.spread.push));
    }
    if(x.total){
      add("Over "+s.line.total,pct(x.total.over));add("Under "+s.line.total,pct(x.total.under));
      if(x.total.push)add("Total push",pct(x.total.push));
    }
    const med=x.score_draw_summary?.median;
    if(Number.isFinite(med?.total))add("Typical simulated total (median)",String(med.total));
    if(Number.isFinite(med?.home)&&Number.isFinite(med?.away))add("Separate team medians",game.away+" "+med.away+" · "+game.home+" "+med.home);
    if(Array.isArray(x.total_range))add("Middle 80% of combined scores",x.total_range.join("–"));
    section.append(list);wrap.append(section);
  }
  details.append(wrap);return details;
};
