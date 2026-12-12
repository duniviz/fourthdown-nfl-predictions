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
 read(primary).catch(err=>{if(primary===relative)throw err;return read(relative);}).then(async data=>{
  const status=$("ncaam-status");
  status.textContent="Projections updated "+date.format(new Date(data.generated_at));
  $("ncaam-training-context").textContent=data.training_games.toLocaleString()+" historical games · "+data.training.first_season+"–"+data.training.latest_season+" seasons";
  let games=data.upcoming.filter(g=>!g.final&&Date.parse(g.kickoff)>Date.now()&&collegeMatchup.hasDkLine(g));
  if(games.length&&!games.some(g=>g.home_conference||g.away_conference)){
   $("ncaam-filter-count").textContent="Loading conferences…";
   const fallback=await read("data/college-basketball-conferences.json").catch(()=>null);
   if(fallback?.season===data.season) games=games.map(g=>{
    const entry=fallback.games?.[g.id];
    if(!Array.isArray(entry)||Date.parse(entry[0])!==Date.parse(g.kickoff)||entry[1]!==g.home||entry[2]!==g.away)return g;
    return {...g,home_conference:entry[3],away_conference:entry[4]};
   });
  }
  const setSelector=collegeMatchup.setupFilters(games,{prefix:"ncaam",target:"ncaam-games"});
  historical.then(value=>{if(value)setSelector(value);});
  const n=data.odds_coverage?.espn_display_only||0, p=data.odds_coverage?.postseason_projections||0;
  $("ncaam-coverage").textContent=(n ? games.length+" upcoming with DraftKings lines, including "+n+
    " via ESPN (not graded)." : collegeRecord.coverage(data,games.length))+
    (p?" "+p+" postseason matchups projected; games without DraftKings lines stay hidden.":"");
  collegeRecord.summary($("ncaam-trial"),data);
 }).catch(()=>{$("ncaam-status").textContent="Basketball projections are updating. Please check back soon.";});
})();
