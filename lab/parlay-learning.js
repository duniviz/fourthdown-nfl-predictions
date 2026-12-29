"use strict";
(async()=>{
const $=id=>document.getElementById(id);
const el=(tag,t)=>{let x=document.createElement(tag);if(t!==undefined)x.textContent=t;return x};
const pct=x=>Number.isFinite(x)?(100*x).toFixed(1)+"%":"—";
const fmt=x=>Number.isFinite(x)?x.toFixed(3):"—";
const labels={passing_yards:"passing yards",receiving_yards:"receiving yards",completions:"completions",receptions:"receptions"};
const title=l=>{
 if(l.market==="game_winner")return l.team+" · win";
 if(l.market==="game_spread"){const n=l.side==="over"?-l.line:l.line;return l.team+" · "+(n>0?"+":"")+n+" spread";}
 if(l.market==="game_total")return "Game total · "+l.side+" "+l.line;
 if(l.market==="anytime_td")return l.player+" · anytime TD";
 return l.player+" · "+l.side+" "+l.line+" "+(labels[l.market]||l.market);
};
const data=await fetch("data/parlay-learning.json",{cache:"no-cache"}).then(r=>{if(!r.ok)throw Error();return r.json()});
if(!data.research_only)throw Error();
$("updated").textContent="Updated "+new Date(data.generated_at_utc).toLocaleString()+" · "+data.training_games+" prior games.";
const r=data.replay,p=data.prospective;
$("metrics").append(
 el("p","Held-out weekly replay: "+r.hits+"/"+r.games+" ranked combinations hit. Average estimated probability: "+pct(r.average_probability)+"."),
 el("p","Joint error (Brier): "+fmt(r.joint_brier)+" · independence baseline: "+fmt(r.independent_brier)+". Lower is better."),
 el("p",Number.isFinite(r.joint_brier)&&Number.isFinite(r.independent_brier)&&r.joint_brier<r.independent_brier?"Early research only: more unseen games are needed.":"The joint estimate has not established an advantage over the independence baseline. Research only."),
 el("p","Prospective frozen combinations: "+p.graded+"/"+p.frozen+" graded; "+p.hits+" hit. Brier: "+fmt(p.brier)+".")
);
if(Array.isArray(p.settlements)){
 const counts={};for(const receipt of p.settlements)counts[receipt.status]=(counts[receipt.status]||0)+1;
 const unresolved=Object.entries(counts).filter(([status])=>!["hit","miss"].includes(status)).map(([status,n])=>n+" "+({missing:"missing final player stats",ambiguous:"ambiguous match",pending:"pending",void:"void",push:"push",invalid:"invalid receipt"}[status]||status));
 if(unresolved.length)$("metrics").append(el("p","Awaiting or excluded from three-leg hit rates: "+unresolved.join(" · ")+". Missing stats are not counted as misses or zero yards."));
 $("metrics").append(el("p","Research results use the original saved lines and verified final player stats, independent of official pick grading."));
}
const now=Date.now(), fresh=(t)=>Number.isFinite(Date.parse(t))&&now-Date.parse(t)>=0&&now-Date.parse(t)<=12*3600000;
const expanded=data.expanded;
if(expanded){
 const e=expanded.replay,s=expanded.scoring_training;
 $("metrics").append(el("p","Expanded scoring trial: "+e.hits+"/"+e.games+" held-out combinations hit; joint Brier "+fmt(e.joint_brier)+"."),
 el("p","Completed training games: winners "+s.game_winner+", spreads "+s.game_spread+", totals "+s.game_total+", anytime TD "+s.anytime_td+"."),
 el("p","Expanded trial: "+expanded.prospective.graded+"/"+expanded.prospective.ranked+" frozen ranked combinations graded. Touchdown forecasts enter joint ranking only after sufficient matching completed games."));
}
const future=fresh(data.generated_at_utc)?(expanded?.upcoming||data.upcoming).filter(g=>Date.parse(g.kickoff)>now).sort((a,b)=>Date.parse(a.kickoff)-Date.parse(b.kickoff)):[];
const picks=$("picks");
if(!future.length)picks.append(el("p","No fresh upcoming research combinations. Check back after the next refresh."));
for(const g of future){
 const card=el("article");card.className="sport";card.append(el("h3",g.away+" @ "+g.home),el("p",new Date(g.kickoff).toLocaleString()));
 const x=g.top;
 if(expanded&&g.scoring_candidates?.length){
  const available=g.scoring_candidates.filter(l=>fresh(l.quote_updated_at)&&fresh(l.quote_observed_at));
  if(available.length){
   const details=el("details"),list=el("ul");details.append(el("summary","Scoring candidates ("+available.length+")"));
   for(const l of available)list.append(el("li",title(l)+(l.market==="anytime_td"?" · Our TD forecast "+pct(l.probability_model)+" (no paired ML yet)":" · model agreement")));
   details.append(list);card.append(details);
  }
 }
 if(!x||!x.legs.every(l=>fresh(l.quote_updated_at)&&fresh(l.quote_observed_at))){
  card.append(el("p","No supported three-leg combination yet. More verified quotes or matching prior games are needed."));
 }else{
  const ul=el("ul");x.legs.forEach((l,i)=>ul.append(el("li",title(l)+" · Prior-game estimate "+pct(x.marginal[i]))));
  card.append(ul,el("p","Joint historical estimate: "+pct(x.probability)+" · independence baseline: "+pct(x.independent)+" · "+x.training_games+" matching prior games."));
 }
 picks.append(card);
}
})().catch(()=>{document.getElementById("updated").textContent="Research report unavailable. No estimates displayed."});
