"use strict";
(async()=>{
 const $=id=>document.getElementById(id),el=(tag,t)=>{const x=document.createElement(tag);if(t!==undefined)x.textContent=t;return x;};
 const fmt=x=>Number.isFinite(x)?String(x):"—";
 const counts=x=>[x?.hit||0,x?.miss||0,x?.push||0,x?.no_pick||0].join("/");
 const d=await fetch("data/team-simulation-summary.json",{cache:"no-cache"}).then(r=>{if(!r.ok)throw Error();return r.json()});
 if(!d.research_only)throw Error();
 $("status").textContent="Updated "+new Date(d.generated_at).toLocaleString()+" · Historical majority from exact archived counts; numeric median/mode only from frozen same-draw summaries.";
 for(const [sport,rows] of Object.entries(d.sports)){
   const box=el("section");box.className="sport";box.append(el("h2",sport));
   if(!rows.some(r=>r.method!=="majority"&&r.paired))box.append(el("p","No finalized paired numeric median/mode observations yet. Historical majority can be tested from the archived counts."));
   for(const r of [...rows].sort((a,b)=>["total","spread","winner","team_scores"].indexOf(a.market)-["total","spread","winner","team_scores"].indexOf(b.market))){
     const line=el("p");line.textContent=(r.model==="regular"?"Our model":"ML")+" · "+r.market.replaceAll("_"," ")+" · "+r.method.replaceAll("_"," ")+": "+r.paired+" paired, "+r.pending+" pending, "+r.missing+" without a unique saved statistic. Average miss: "+fmt(r.projection_mae)+" original / "+fmt(r.simulation_mae)+" simulated"+(r.market==="team_scores"?"":"; hit rate "+fmt(r.projection_hit_rate)+"% original / "+fmt(r.simulation_hit_rate)+"% simulated; H/M/push/no pick "+counts(r.projection)+" original / "+counts(r.simulation)+" simulated")+(r.method==="majority"?"; disagreements "+(r.disagreements||0)+" (original "+[r.disagreement_projection_hit||0,r.disagreement_projection_miss||0,r.disagreement_projection_push||0,r.disagreement_projection_no_pick||0].join("/")+", simulation "+[r.disagreement_simulation_hit||0,r.disagreement_simulation_miss||0,r.disagreement_simulation_push||0,r.disagreement_simulation_no_pick||0].join("/")+")":"")+".";box.append(line);
   }
   $("results").append(box);
 }
})().catch(()=>document.getElementById("status").textContent="Research report unavailable.");
