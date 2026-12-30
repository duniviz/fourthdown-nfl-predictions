"use strict";
(async()=>{
 const labels={base:"Original raw ML",recent_combined:"Recent-weighted combined scoring",recent_bias:"Recent weekly miss feedback",recent_advanced_ou:"Recent-weighted Over/Under probability",points_per_play:"Plays × points per play",learned_miss:"Learn from ML scoring misses",direct_ou:"Direct ML line probability",advanced_scoring:"Drive & matchup scoring",combined_scoring:"Combined scoring",advanced_ou:"Advanced Over/Under probability"};
 const el=(tag,txt,cls)=>{const n=document.createElement(tag);n.textContent=txt;if(cls)n.className=cls;return n};
 const render=(target,summary,historical=false)=>{for(const [key,label] of Object.entries(labels)){
  const x=summary?.[key];if(!x)continue;
  const card=el("section","");card.append(el("h2",label));
  if(x.paired_decisions>0)card.append(el("div","Base ML "+x.ml_hits+"/"+x.paired_decisions+" → "+x.candidate_hits+"/"+x.paired_decisions,"num"));
  else card.append(el("p","No paired decisions yet"));
  card.append(el("small",historical?(x.replayed??0)+" reconstructed · "+(x.pushes??0)+" pushes":(x.frozen??0)+" saved · "+(x.graded??0)+" graded · "+(x.pending??0)+" pending · "+(x.pushes??0)+" pushes"));
  if(x.ml_mae!=null)card.append(el("p","Average score error: "+x.ml_mae.toFixed(2)+" → "+x.candidate_mae.toFixed(2)+" pts"));
  if(x.paired_probabilities>0)card.append(el("p","Selected live ML probability error (lower is better): "+x.ml_brier.toFixed(3)+" → "+x.candidate_brier.toFixed(3)+" ("+x.paired_probabilities+" pairs)"));
  target.append(card);
 }};
 try{const r=await fetch("data/nfl-ml-totals-learning.json",{cache:"no-store"});if(!r.ok)throw Error();
 const d=await r.json();if(!d.research_only||d.automatic_promotion)throw Error();
 document.getElementById("status").textContent=d.records.length?d.records.length+" frozen games; scores graded after official completion.":"Waiting for the first eligible pregame lock.";
 render(document.getElementById("results"),d.summary);
 render(document.getElementById("historical"),d.historical_replay?.strict_saved_line_counterfactual?.summary,true);
 }catch(e){document.getElementById("status").textContent="Research report unavailable; no results guessed.";}
})();
