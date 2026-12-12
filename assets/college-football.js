"use strict";
(() => {
  const get = id => document.getElementById(id);
  const mk = (name, value) => {
    const el = document.createElement(name);
    if (value !== undefined) el.textContent = value;
    return el;
  };
  const markets = [["winner", "Winner"], ["spread", "Spread"], ["total", "Total"]];
  const date = new Intl.DateTimeFormat("en-US", {month:"short",day:"numeric",hour:"numeric",minute:"2-digit",timeZone:"America/Chicago",timeZoneName:"short"});
  function record(results, key, tally) {
    if(tally) return tally.games||tally.pushes ? "Regular "+tally.regular_hits+"/"+tally.games+
      " vs. ML "+tally.ml_hits+"/"+tally.games+(tally.pushes?" · "+tally.pushes+" pushes":"") : null;
    const matched=results.filter(r=>["regular","ml"].every(m=>["hit","miss"].includes(r.grades?.[m]?.[key])));
    const pushes=results.filter(r=>["regular","ml"].every(m=>r.grades?.[m]?.[key]==="push")).length;
    if(!matched.length&&!pushes)return null;
    return "Regular "+matched.filter(r=>r.grades.regular[key]==="hit").length+"/"+matched.length+
      " vs. ML "+matched.filter(r=>r.grades.ml[key]==="hit").length+"/"+matched.length+
      (pushes?" · "+pushes+" push"+(pushes===1?"":"es"):"");
  }
  async function draw(d) {
    const now=Date.now();
    let upcoming=d.upcoming.filter(g=>!g.final&&now<Date.parse(g.kickoff)&&collegeMatchup.hasDkLine(g));
    const results=(d.results||[]).filter(collegeMatchup.hasDkLine);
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
    get("cf-training-context").textContent=d.training_games.toLocaleString()+" FBS training games"+
      (d.training ? " ("+d.training.first_season+"–"+d.training.latest_season+"), latest training result: "+
        date.format(new Date(d.training.latest_completed_kickoff))+" kickoff." : ".");
    const setSelector=collegeMatchup.setupFilters(upcoming,{prefix:"cf",target:"cf-up",defaultRange:"all",now});
    if(upcoming.length&&typeof globalThis.FDHistoricalScoreline?.makeSelector==="function"){
      // Optional static enhancement. The board still renders if history is unavailable.
      read("assets/fd-fbs-scoreline-counts.json").then(counts=>{
        setSelector(globalThis.FDHistoricalScoreline.makeSelector(counts,{
          maxTotalGap:5,maxMarginGap:5,totalScale:3.5,marginScale:2.6
        }));
      }).catch(()=>{});
    }
    const n=d.odds_coverage?.espn_display_only||0, p=d.odds_coverage?.postseason_projections||0;
    get("cf-coverage").textContent=(n ? upcoming.length+" upcoming with DraftKings lines, including "+n+
      " via ESPN (not graded)." : collegeRecord.coverage(d,upcoming.length))+
      (p?" "+p+" postseason matchups projected; games without DraftKings lines stay hidden.":"");
    collegeRecord.summary(get("cf-trial"),d);
    const summary=markets.map(([key,label])=>{const result=record(results,key,d.record?.[key]);return result?label+": "+result:null}).filter(Boolean);
    get("cf-record").textContent=summary.length?summary.join(" | "):"No matched, graded pregame picks yet.";
    if(d.backtest){
      const b=d.backtest;
      get("cf-backtest").hidden=false;
      get("cf-test").textContent=b.season+" held-out season: Regular "+b.regular.winner_hits+"/"+b.regular.winner_decisions+
        " winners vs. ML "+b.ml.winner_hits+"/"+b.ml.winner_decisions+
        ". Average margin error: "+b.regular.margin_mae+" vs. "+b.ml.margin_mae+
        " points. Average total error: "+b.regular.total_mae+" vs. "+b.ml.total_mae+
        " points. Not a live record; historical spreads and totals were not graded.";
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
