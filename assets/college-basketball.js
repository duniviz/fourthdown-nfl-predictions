"use strict";
(() => {
 const $=id=>document.getElementById(id);
 const date=new Intl.DateTimeFormat("en-US",{weekday:"short",month:"short",day:"numeric",hour:"numeric",minute:"2-digit",timeZone:"America/Chicago",timeZoneName:"short"});
 const relative="data/college-basketball.json";
 const primary=location.hostname==="duniviz.github.io"
  ?"https://raw.githubusercontent.com/duniviz/fourthdown-nfl-predictions/main/"+relative:relative;
 const read=url=>fetch(url,{cache:"no-store"}).then(r=>{if(!r.ok)throw Error(r.status);return r.json();});
 const historical=globalThis.FDHistoricalScoreline?.makeSelector
  ?fetch("data/college-basketball-scoreline-counts.json?v=1")
    .then(r=>{if(!r.ok)throw Error(r.status);return r.json();})
    .then(counts=>globalThis.FDHistoricalScoreline.makeSelector(counts,{maxTotalGap:4,maxMarginGap:4,totalScale:3.0,marginScale:2.5}))
    .catch(()=>null)
  :Promise.resolve(null);
 read(primary).catch(err=>{if(primary===relative)throw err;return read(relative);}).catch(()=>({upcoming:[],generated_at:null})).then(async data=>{
  const status=$("ncaam-status");
  status.textContent=data.generated_at?"Projections updated "+date.format(new Date(data.generated_at)):"Forecasts unavailable · live scores still update.";
  let games=collegeMatchup.selectBoardGames(data.upcoming,data.generated_at,null);
  if(games.length&&!games.some(g=>g.home_conference||g.away_conference)){
   $("ncaam-filter-count").textContent="Loading conferences…";
   const fallback=await read("data/college-basketball-conferences.json").catch(()=>null);
   if(fallback?.season===data.season) games=games.map(g=>{
    const entry=fallback.games?.[g.id];
    if(!Array.isArray(entry)||Date.parse(entry[0])!==Date.parse(g.kickoff)||entry[1]!==g.home||entry[2]!==g.away)return g;
    return {...g,home_conference:entry[3],away_conference:entry[4]};
   });
  }
  const setSelector=collegeMatchup.setupFilters(games,{prefix:"ncaam",target:"ncaam-games",liveCandidates:data.upcoming,generatedAt:data.generated_at});
  globalThis.FDCollegeBoardChanges?.mount(games,{target:"ncaam-games",sport:"college-basketball",season:data.season,generatedAt:data.generated_at});
  historical.then(value=>{if(value)setSelector(value);});
 }).catch(()=>{$("ncaam-status").textContent="Basketball projections are updating. Please check back soon.";});
})();
