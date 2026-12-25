"use strict";
(async()=>{
const $=id=>document.getElementById(id);
const el=(tag,t)=>{let x=document.createElement(tag);if(t!==undefined)x.textContent=t;return x};
const pct=x=>Number.isFinite(x)?(100*x).toFixed(1)+"%":"—";
const fmt=x=>Number.isFinite(x)?x.toFixed(3):"—";
const labels={passing_yards:"passing yards",receiving_yards:"receiving yards",completions:"completions",receptions:"receptions"};
const key=l=>[l.player_id,l.market,l.side,l.line].join("|");
const title=l=>l.player+" · "+l.side+" "+l.line+" "+labels[l.market];
const data=await fetch("data/parlay-learning.json",{cache:"no-cache"}).then(r=>{if(!r.ok)throw Error();return r.json()});
if(!data.research_only)throw Error();
$("updated").textContent="Updated "+new Date(data.generated_at_utc).toLocaleString()+" · "+data.training_games+" prior games.";
const r=data.replay,p=data.prospective;
$("metrics").append(
 el("p","Held-out weekly replay: "+r.hits+"/"+r.games+" ranked combinations hit. Average estimated probability: "+pct(r.average_probability)+"."),
 el("p","Joint error (Brier): "+fmt(r.joint_brier)+" · independence baseline: "+fmt(r.independent_brier)+". Lower is better."),
 el("p",r.joint_brier<r.independent_brier?"Early research only: more unseen games are needed.":"The joint estimate has not beaten the independence baseline. Research only."),
 el("p","Prospective frozen combinations: "+p.graded+"/"+p.frozen+" graded; "+p.hits+" hit. Brier: "+fmt(p.brier)+".")
);
const now=Date.now(), fresh=(t)=>Number.isFinite(Date.parse(t))&&now-Date.parse(t)>=0&&now-Date.parse(t)<=12*3600000;
const future=fresh(data.generated_at_utc)?data.upcoming.filter(g=>Date.parse(g.kickoff)>now).map(g=>({...g,combinations:g.combinations.filter(c=>c.legs.every(l=>fresh(l.quote_updated_at)&&fresh(l.quote_observed_at)))})):[];

for(const [i,g] of future.entries()){const o=el("option",g.away+" @ "+g.home+" · "+new Date(g.kickoff).toLocaleString());o.value=String(i);$("game").append(o)}
function showEstimate(x,target){
 target.replaceChildren();
 if(!x){target.append(el("p","Not enough matching historical evidence for these three legs."));return}
 const ul=el("ul");x.legs.forEach((l,i)=>ul.append(el("li",title(l)+" · Prior-game marginal estimate "+pct(x.marginal[i]))));
 target.append(ul,el("p","Joint historical estimate: "+pct(x.probability)+" · independent baseline: "+pct(x.independent)+" · "+x.training_games+" matching prior games."));
 if(Array.isArray(x.distribution)&&x.distribution.length===8&&x.distribution.every(p=>Number.isFinite(p)&&p>=0)){
  const button=el("button","Sample 10,000 joint outcomes"), result=el("p","");result.setAttribute("role","status");
  button.type="button";button.addEventListener("click",()=>{
   let hits=0;for(let i=0;i<10000;i++){let z=Math.random(),sum=0,state=7;for(let k=0;k<8;k++){sum+=x.distribution[k];if(z<sum){state=k;break}}if(state===7)hits++}
   result.textContent=hits.toLocaleString()+" of 10,000 historical-analogue draws hit all three. This samples the learned joint outcome distribution, not play-by-play football games.";
  });target.append(button,result);
 }
}
function refresh(){
 const g=future[Number($("game").value)],picks=$("picks"),chooser=$("chooser"),estimate=$("estimate");
 picks.replaceChildren();chooser.replaceChildren();estimate.replaceChildren();
 if(!g||!g.combinations.length){picks.append(el("p","No supported three-leg combination yet. More verified quotes or prior games are needed."));return}
 picks.append(el("h3","Highest-ranked research combination"));let top=el("div");picks.append(top);showEstimate(g.combinations[0],top);
 const map=new Map();g.combinations.forEach(x=>x.legs.forEach(l=>map.set(key(l),l)));
 chooser.append(el("h3","Try your own three legs"));
 const selects=[];
 for(let i=0;i<3;i++){
  const label=el("label","Leg "+(i+1)+" ");const select=el("select");
  select.setAttribute("aria-label","Leg "+(i+1));select.style.cssText="display:block;width:100%;padding:.7rem;margin-bottom:.6rem;background:#152435;color:white;border-radius:.5rem";
  for(const [id,l] of map){let op=el("option",title(l));op.value=id;select.append(op)}
  select.value=key(g.combinations[0].legs[i]);label.append(select);chooser.append(label);selects.push(select);
 }
 function calc(){
  const ids=selects.map(s=>s.value).sort();
  if(new Set(ids).size!==3){estimate.replaceChildren(el("p","Select three different legs."));return}
  showEstimate(g.combinations.find(x=>x.legs.map(key).sort().join("~")===ids.join("~")),estimate);
 }
 selects.forEach(x=>x.addEventListener("change",calc));calc();
}
$("game").addEventListener("change",refresh);refresh();
})().catch(()=>{document.getElementById("updated").textContent="Research report unavailable. No estimates displayed."});
