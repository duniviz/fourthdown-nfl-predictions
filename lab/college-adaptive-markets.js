"use strict";
(async()=>{
 const root=document.getElementById("weekly-results");
 const relative="../data/college-basketball.json";
 const primary=location.hostname==="duniviz.github.io"
  ?"https://raw.githubusercontent.com/duniviz/fourthdown-nfl-predictions/main/data/college-basketball.json":relative;
 const read=url=>fetch(url,{cache:"no-store"}).then(r=>{if(!r.ok)throw Error(r.status);return r.json();});
 const add=text=>{const p=document.createElement("p");p.textContent=text;root.append(p)};
 try{
  const data=await read(primary).catch(()=>read(relative));
  const info=data.adaptive_ml;
  root.replaceChildren();
  if(!info?.policy){add("Waiting for the first weekly training update.");return;}
  const stamp=new Date(info.policy.week);
  add("Weekly baseline: "+stamp.toLocaleDateString("en-US",{timeZone:"America/Chicago",month:"short",day:"numeric",year:"numeric"}));
  for(const [market,name] of [["winner","Winner"],["total","Over/under"]]){
   const r=info.results?.[market],model=info.policy.models?.[market];
   if(!model||!r){add(name+": waiting for eligible training data.");continue;}
   add(name+": "+model.games+" training games · "+r.saved+" officially saved · "+r.hit+"/"+(r.hit+r.miss)+" learned hits · "+r.baseline_hit+"/"+(r.baseline_hit+r.baseline_miss)+" score ML hits · "+r.push+" pushes · "+r.pending+" pending.");
  }
  for(const [week,record] of Object.entries(info.weekly_results||{})){
   add("Week of "+new Date(week).toLocaleDateString("en-US",{timeZone:"America/Chicago",month:"short",day:"numeric"})+": "+["winner","total"].map((market)=>{const r=record[market];return (market==="winner"?"Winners ":"Totals ")+r.hit+"/"+(r.hit+r.miss)}).join(" · "));
  }
 }catch{root.textContent="Weekly results unavailable; check again after the next refresh.";}
})();
