"use strict";
(() => {
 const $=id=>document.getElementById(id);
 const date=new Intl.DateTimeFormat("en-US",{weekday:"short",month:"short",day:"numeric",hour:"numeric",minute:"2-digit",timeZone:"America/Chicago",timeZoneName:"short"});
 const filterDate=new Intl.DateTimeFormat("en-CA",{year:"numeric",month:"2-digit",day:"2-digit",timeZone:"America/Chicago"});
  function setupFilters(games,historical){
  let selector=null, rendered=[];
  const conference=$("ncaam-conference"),from=$("ncaam-date-from"),through=$("ncaam-date-through"),count=$("ncaam-filter-count"),grid=$("ncaam-games");
  const names=[...new Set(games.flatMap(g=>[g.home_conference,g.away_conference]).filter(Boolean))].sort((a,b)=>a.localeCompare(b));
  conference.replaceChildren(new Option("All conferences",""));
  conference.disabled=!names.length;
  for(const name of names)conference.add(new Option(name,name));
  function day(value){const parts=Object.fromEntries(filterDate.formatToParts(new Date(value)).map(p=>[p.type,p.value]));return `${parts.year}-${parts.month}-${parts.day}`;}
  function apply(){
   const selected=conference.value,start=from.value,end=through.value;
   const visible=games.filter(g=>(!selected||g.home_conference===selected||g.away_conference===selected)&&(!start||day(g.kickoff)>=start)&&(!end||day(g.kickoff)<=end));
   count.textContent=`Showing ${visible.length} of ${games.length} games` +
    (games.length&&!names.length?" · Conference labels are unavailable. You can still filter by date.":"");
   rendered=visible.map(game=>[collegeMatchup.render(game,selector),game]);
   if(visible.length)grid.replaceChildren(...rendered.map(([card])=>card));
   else{const empty=document.createElement("p");empty.className="empty";empty.textContent=games.length?"No games match those filters. Try another conference or date range.":"No upcoming games with DraftKings lines yet.";grid.replaceChildren(empty);}
  }
  conference.addEventListener("change",apply);from.addEventListener("change",apply);through.addEventListener("change",apply);
  $("ncaam-filter-clear").addEventListener("click",()=>{conference.value="";from.value="";through.value="";apply();});
  apply();
  historical.then(value=>{if(value){selector=value;for(const [card,game] of rendered)collegeMatchup.updateScores(card,game,selector);}});
 }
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
  status.textContent=data.training_games.toLocaleString()+" historical games · "+data.training.first_season+"–"+data.training.latest_season+" seasons · updated "+date.format(new Date(data.generated_at));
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
  setupFilters(games,historical);
  const n=data.odds_coverage?.espn_display_only||0, p=data.odds_coverage?.postseason_projections||0;
  $("ncaam-coverage").textContent=(n ? games.length+" upcoming with DraftKings lines, including "+n+
    " via ESPN (not graded)." : collegeRecord.coverage(data,games.length))+
    (p?" "+p+" postseason matchups projected; games without DraftKings lines stay hidden.":"");
  collegeRecord.summary($("ncaam-trial"),data);
 }).catch(()=>{$("ncaam-status").textContent="Basketball projections are updating. Please check back soon.";});
})();
