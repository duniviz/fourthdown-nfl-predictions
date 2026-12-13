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
  const read = url => fetch(url,{cache:"no-store",
    ...(typeof AbortSignal!=="undefined"&&typeof AbortSignal.timeout==="function"?{signal:AbortSignal.timeout(5000)}:{})
  }).then(r=>{if(!r.ok)throw Error(r.status);return r.json();});
  function freshness(feed){
    if(!Array.isArray(feed?.upcoming)||!Number.isFinite(Date.parse(feed.generated_at)))return -Infinity;
    return feed.upcoming.reduce((newest,g)=>{
      for(const quote of [g.lines,g.display_lines]){
        const seen=Date.parse(quote?.observed_at),kickoff=Date.parse(g.kickoff);
        if(Number.isFinite(seen)&&seen<=Date.now()&&seen<kickoff&&collegeMatchup.hasDkLine(g))
          newest=Math.max(newest,seen);
      }
      return newest;
    },Date.parse(feed.generated_at));
  }
  async function load(){
    if(primary===relative)return read(relative);
    // Branch CDN and Pages deploy can each lag independently. A fresh market-only
    // snapshot can be newer without pretending the forecasts were regenerated.
    const [branch,site]=await Promise.all([read(primary).catch(()=>null),read(relative).catch(()=>null)]);
    if(!Number.isFinite(Math.max(freshness(branch),freshness(site))))throw Error("No valid football feed");
    return freshness(site)>freshness(branch)?site:branch;
  }
  load()
    .then(draw).catch(()=>{get("cf-status").textContent="College forecasts are temporarily unavailable.";});
})();
