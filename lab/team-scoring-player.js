"use strict";
(async()=>{
 const labels={passing_yards:"Passing yards",attempts:"Pass attempts",completions:"Completions",passing_tds:"Passing TD",interceptions:"Interceptions",rushing_yards:"Rushing yards",carries:"Rush attempts",rushing_tds:"Rushing TD",receiving_yards:"Receiving yards",receptions:"Receptions",receiving_tds:"Receiving TD",anytime_td:"Anytime TD probability"};
 const el=(tag,text)=>{const e=document.createElement(tag);e.textContent=text;return e;};
 try{
  const response=await fetch("data/team-scoring-player-latest.json",{cache:"no-store"});if(!response.ok)throw Error("Unavailable");
  const d=await response.json();
  if(d.research_only!==true||d.production_changed!==false||d.automatic_promotion!==false)throw Error("Invalid report");
  document.getElementById("sample").textContent=d.holdout_player_rows.toLocaleString()+" held-out player forecasts, "+d.holdout_players.toLocaleString()+" players, "+d.holdout_games+" games; cutoff "+d.cutoff+". This is a reconstructed historical test, not an official archived forecast.";
  for(const [key,row] of Object.entries(d.metrics)){
   const a=row.holdout.baseline,b=row.holdout.selected,p=(a-b)/Math.max(a,1e-9)*100;
   if(![a,b,p].every(Number.isFinite))continue;
   const t=el("tr","");t.append(el("th",labels[key]??key),el("td",a.toFixed(2+(key==="anytime_td"?4:0))),el("td",b.toFixed(2+(key==="anytime_td"?4:0))));
   const delta=el("td",(p>0?"+":"")+p.toFixed(2)+"%");delta.className=p>0?"good":p<0?"bad":"";t.append(delta);document.getElementById("metrics").append(t);
  }
  for(const [key,row] of Object.entries(d.saved_line_replay)){
   const [model,market]=key.split(":");if(![row.baseline_hits,row.candidate_hits,row.paired_nonpush].every(Number.isInteger))continue;
   const t=el("tr","");t.append(el("th",(model==="regular"?"Our":"ML")+" · "+(labels[market]??market)),el("td",row.baseline_hits),el("td",row.candidate_hits),el("td",row.paired_nonpush));document.getElementById("archive").append(t);
  }
 }catch(error){document.getElementById("sample").textContent="The latest research report is currently unavailable.";}
})();
