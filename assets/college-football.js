"use strict";
(() => {
  const get = id => document.getElementById(id);
  const date = new Intl.DateTimeFormat("en-US", {month:"short",day:"numeric",hour:"numeric",minute:"2-digit",timeZone:"America/Chicago",timeZoneName:"short"});
  async function draw(d) {
    const now=Date.now();
    let upcoming=d.upcoming.filter(g=>!g.final&&now<Date.parse(g.kickoff)&&collegeMatchup.hasDkLine(g));
    if(upcoming.length&&!upcoming.some(g=>g.home_conference||g.away_conference)){
      get("cf-filter-count").textContent="Loading conferences…";
      const fallback=await read("data/college-football-conferences.json").catch(()=>null);
      if(fallback?.season===d.season) upcoming=upcoming.map(g=>{
        const entry=fallback.games?.[g.id];
        if(!Array.isArray(entry)||Date.parse(entry[0])!==Date.parse(g.kickoff)||entry[1]!==g.home||entry[2]!==g.away)return g;
        return {...g,home_conference:entry[3],away_conference:entry[4]};
      });
    }
    get("cf-status").textContent="Projections updated "+date.format(new Date(d.generated_at))+
      (upcoming.length?"":" · No DraftKings lines to show");
    const setSelector=collegeMatchup.setupFilters(upcoming,{prefix:"cf",target:"cf-up",defaultRange:"all",now});
    globalThis.FDCollegeBoardChanges?.mount(upcoming,{target:"cf-up",sport:"college-football",season:d.season,generatedAt:d.generated_at});
    if(upcoming.length&&typeof globalThis.FDHistoricalScoreline?.makeSelector==="function"){
      // Optional static enhancement. The board still renders if history is unavailable.
      read("assets/fd-fbs-scoreline-counts.json").then(counts=>{
        setSelector(globalThis.FDHistoricalScoreline.makeSelector(counts,{
          maxTotalGap:5,maxMarginGap:5,totalScale:3.5,marginScale:2.6
        }));
      }).catch(()=>{});
    }
  }
  const relative = "data/college-football.json";
  // Main-branch commits from Actions do not necessarily trigger a Pages rebuild.
  const primary = location.hostname==="duniviz.github.io"
    ? "https://raw.githubusercontent.com/duniviz/fourthdown-nfl-predictions/main/"+relative
    : relative;
  const read = url => fetch(url,{cache:"no-store"}).then(r=>{if(!r.ok)throw Error(r.status);return r.json();});
  read(primary).catch(e=>{if(primary===relative)throw e;return read(relative);})
    .then(draw).catch(()=>{get("cf-status").textContent="College forecasts are temporarily unavailable.";});
})();
