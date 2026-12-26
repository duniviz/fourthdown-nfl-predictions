"use strict";
(async ()=>{
 const root=document.getElementById("opportunity-weekly");
 function node(tag,s){const n=document.createElement(tag);n.textContent=s;return n;}
 const fmt=n=>Number.isFinite(n)?n.toLocaleString("en-US",{maximumFractionDigits:3}):"—";
 try{
  const response=await fetch("data/player-opportunity-learning-latest.json",{cache:"no-cache"});
  if(!response.ok)throw Error("Unavailable");
  const data=await response.json();
  if(data.research_only!==true||data.production_changed!==false||data.automatic_promotion!==false)throw Error("Invalid research report");
  root.replaceChildren(node("p","Last refit: "+new Date(data.generated_at_utc).toLocaleString("en-US",{timeZone:"America/Chicago"})+" CT"));
  const table=node("table","");table.className="data-table";const thead=node("thead",""),h=node("tr","");
  for(const text of ["Market","Latest evaluated week","Rows","Baseline → candidate error"])h.append(node("th",text));
  thead.append(h);table.append(thead);const body=node("tbody","");
  for(const [market,r] of Object.entries(data.markets||{})){
   const row=node("tr",""),x=r.recent_weekly_refit?.at(-1);
   row.append(node("th",market.replaceAll("_"," ")));
   if(x)row.append(node("td",x.season+" W"+x.week),node("td",fmt(x.paired_rows)),node("td",fmt(x.scores?.[0])+" → "+fmt(x.scores?.[1])));
   else row.append(node("td","Baseline retained"),node("td","—"),node("td","—"));
   body.append(row);
  }
  table.append(body);root.append(table);
 }catch{root.textContent="No verified recurring research report is available yet.";}
})();
