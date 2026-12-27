"use strict";
(async()=>{
 const $=id=>document.getElementById(id),el=(tag,t)=>{const x=document.createElement(tag);if(t!==undefined)x.textContent=t;return x;};
 const fmt=x=>Number.isFinite(x)?String(x):"—";
 const counts=x=>[x?.hit||0,x?.miss||0,x?.push||0,x?.no_pick||0].join("/");
 const d=await fetch("data/team-simulation-summary.json",{cache:"no-cache"}).then(r=>{if(!r.ok)throw Error();return r.json()});
 if(!d.research_only)throw Error();
 $("status").textContent="Updated "+new Date(d.generated_at).toLocaleString()+" · Historical majority from exact archived counts; numeric median/mode only from frozen same-draw summaries.";
 const pct=v=>Number.isFinite(v)?(100*v).toFixed(1)+"%":"—";
 const interval=v=>Array.isArray(v)?v.map(pct).join(" to "):"—";
 const label=m=>m==="regular"?"Our model":"ML";
 const markets={winner:"Winner",spread:"Spread",total:"Over / Under"};
 if(!d.reliability) $("reliability-results").append(el("p","Waiting for the first exact probability report."));
 for(const [sport,rows] of Object.entries(d.reliability||{})){
   const box=el("section");box.className="sport";box.append(el("h3",sport));
   for(const market of ["winner","spread","total"]){
     const heading=el("h4",markets[market]);box.append(heading);
     const grid=el("div");grid.className="grid";
     for(const r of rows.filter(x=>x.market===market)){
       const card=el("div");card.className="tile";
       card.append(el("h4",label(r.model)));
       const sentence=r.decisive_picks?
           r.hits+" / "+r.decisive_picks+" leans hit ("+pct(r.hit_rate)+").":
           "No graded decisive leans yet.";
       card.append(el("p",sentence));
       if(r.small_sample){const caution=el("p","Small sample — too early to draw a conclusion.");caution.className="muted";card.append(caution);}
       if(r.brier_n) card.append(el("p","Brier score: "+fmt(r.brier)+" ("+r.brier_n+" decisive games, including 50/50 forecasts)."));
       if(r.priced_n) card.append(el("p","With saved prices: "+r.priced_n+" leans, "+pct(r.priced_observed_rate)+" hit; average break-even "+pct(r.average_break_even)+"."));
       else card.append(el("p","No matched prices for a break-even comparison."));
       const detail=el("details"),summary=el("summary","Confidence ranges & coverage");detail.append(summary);
       detail.append(el("p",r.exact_receipts+" exact pregame receipts; "+r.missing_exact_receipt+" locked markets missing exact proof; "+r.market_not_locked+" markets not locked. "+r.pending_or_unmatched_final+" pending or unmatched finals, "+r.actual_push+" actual pushes, "+r.no_pick+" coin flips, "+r.no_decisive_simulations+" all-push simulations."));
       if(r.decisive_picks)detail.append(el("p","95% hit-rate interval: "+interval(r.wilson_95)+"."));
       for(const b of r.bins||[]){
         detail.append(el("p",b.range.join("–")+"% range: "+b.hits+"/"+b.n+" ("+pct(b.observed_rate)+"), average chance "+pct(b.average_chance)+", 95% interval "+interval(b.wilson_95)+(b.small_sample?" · small sample":"")+"."));
       }
       card.append(detail);grid.append(card);
     }
     box.append(grid);
   }
   $("reliability-results").append(box);
 }
 for(const [sport,rows] of Object.entries(d.sports)){
   const box=el("section");box.className="sport";box.append(el("h2",sport));
   if(!rows.some(r=>r.method!=="majority"&&r.paired))box.append(el("p","No finalized paired numeric median/mode observations yet. Historical majority can be tested from the archived counts."));
   for(const r of [...rows].sort((a,b)=>["total","spread","winner","team_scores"].indexOf(a.market)-["total","spread","winner","team_scores"].indexOf(b.market))){
     const line=el("p");line.textContent=(r.model==="regular"?"Our model":"ML")+" · "+r.market.replaceAll("_"," ")+" · "+r.method.replaceAll("_"," ")+": "+r.paired+" paired, "+r.pending+" pending, "+r.missing+" without a unique saved statistic. Average miss: "+fmt(r.projection_mae)+" original / "+fmt(r.simulation_mae)+" simulated"+(r.market==="team_scores"?"":"; hit rate "+fmt(r.projection_hit_rate)+"% original / "+fmt(r.simulation_hit_rate)+"% simulated; H/M/push/no pick "+counts(r.projection)+" original / "+counts(r.simulation)+" simulated")+(r.method==="majority"?"; disagreements "+(r.disagreements||0)+" (original "+[r.disagreement_projection_hit||0,r.disagreement_projection_miss||0,r.disagreement_projection_push||0,r.disagreement_projection_no_pick||0].join("/")+", simulation "+[r.disagreement_simulation_hit||0,r.disagreement_simulation_miss||0,r.disagreement_simulation_push||0,r.disagreement_simulation_no_pick||0].join("/")+")":"")+".";box.append(line);
   }
   $("results").append(box);
 }
})().catch(()=>document.getElementById("status").textContent="Research report unavailable.");
