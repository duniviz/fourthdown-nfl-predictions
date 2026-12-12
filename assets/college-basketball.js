"use strict";
(() => {
 const $=id=>document.getElementById(id);
 const fmt=x=>Number.isFinite(Number(x))?Number(x).toFixed(1):"—";
 const date=new Intl.DateTimeFormat("en-US",{weekday:"short",month:"short",day:"numeric",hour:"numeric",minute:"2-digit",timeZone:"America/Chicago",timeZoneName:"short"});
 const filterDate=new Intl.DateTimeFormat("en-CA",{year:"numeric",month:"2-digit",day:"2-digit",timeZone:"America/Chicago"});
 function book(g){return g.display_lines?.display_only ? g.display_lines : (g.lines||{});}
 function exampleFor(g,model,selector){
  const dk=book(g), forecast=g[model], pick=g.picks?.[model];
  if(!selector||!Number.isFinite(forecast?.home_margin)||!Number.isFinite(forecast?.total)||dk.display_only||
    dk.source!=="DraftKings via ParlayAPI"||typeof dk.event_id!=="string"||!dk.event_id.trim())return null;
  const seen=Date.parse(dk.observed_at),kickoff=Date.parse(g.kickoff);
  if(!(seen<kickoff))return null;
  const fresh=field=>{
   const age=seen-Date.parse(dk[field+"_updated_at"]);
   return age>=0&&age<=2*60*60*1000;
  };
  const {home_margin:margin,total}=forecast;
  const spread=Number.isFinite(dk.home_spread)?dk.home_spread:null;
  const line=Number.isFinite(dk.total)&&dk.total>0?dk.total:null;
  if((spread!==null&&!fresh("home_spread"))||(line!==null&&!fresh("total"))||
     (spread===null&&line===null&&!fresh("moneyline")))return null;
  if(!margin||pick?.winner!==(margin>0?"home":"away"))return null;
  if(spread!==null&&pick.spread!==(margin+spread>0?"home":margin+spread<0?"away":null))return null;
  if(line!==null&&pick.total!==(total>line?"over":total<line?"under":null))return null;
  return selector.choose({margin,total,spread,line});
 }
 function card(g,selector){
  const el=document.createElement("article");el.className="game-card";
  const title=document.createElement("h2");title.textContent=g.away+" at "+g.home;el.append(title);
  const kickoff=document.createElement("p");kickoff.className="kickoff";kickoff.textContent=date.format(new Date(g.kickoff))+(g.neutral?" · Neutral site":"")+(g.postseason_label?" · "+g.postseason_label:"");el.append(kickoff);
  const scores=document.createElement("div");scores.className="score-grid";
  for(const [label,model,cls] of [["Our projection",g.regular,"score-our"],["ML projection",g.ml,"score-ml"]]){
   const box=document.createElement("section");box.className="score-tile "+cls;
   const cap=document.createElement("span");cap.className="score-label";cap.textContent=label;box.append(cap);
   const example=exampleFor(g,cls==="score-our"?"regular":"ml",selector);
   const kind=document.createElement("small");kind.className=example?"score-example":"score-kind";
   kind.textContent=example?"Example score":"Model average";
   if(example)kind.title="Nearby historical score. Model averages: "+g.away+" "+fmt(model.away_points)+", "+g.home+" "+fmt(model.home_points)+".";
   box.append(kind);
   for(const [team,val] of [[g.away,example?.away??model.away_points],[g.home,example?.home??model.home_points]]){
    const row=document.createElement("div");row.className="score-team";
    const name=document.createElement("span");name.textContent=team;
    const pts=document.createElement("strong");pts.textContent=example?String(val):fmt(val);
    row.append(name,pts);box.append(row);
   }
   const meta=document.createElement("small");meta.className="score-meta";
   meta.textContent="Spread "+(model.home_margin>0?g.home+" by ":g.away+" by ")+fmt(Math.abs(model.home_margin))+" · Total "+fmt(model.total);
   box.append(meta);
   scores.append(box);
  }
  el.append(scores);
  if(g.regular_input?.source==="opponent-adjusted-plus-trank-35"){
   const note=document.createElement("p");note.className="advanced-note";
   const link=document.createElement("a");link.href="https://barttorvik.com/trank-time-machine.php";link.textContent="Bart Torvik T-Rank";
   note.append("Regular includes ",link," · snapshot "+g.regular_input.ratings_date);
   el.append(note);
  }
  const table=document.createElement("table");table.innerHTML="<thead><tr><th>Market</th><th>DraftKings line</th><th>Our pick</th><th>ML pick</th></tr></thead>";
  const l=book(g);
  const body=document.createElement("tbody");
  for(const [label,key] of [["Winner","winner"],["Spread","spread"],["Over / under","total"]]){
   const tr=document.createElement("tr"),th=document.createElement("th");th.scope="row";th.textContent=label;tr.append(th);
   const signed=x=>(Number(x)>0?"+":"")+String(x);
   const line=key==="winner"&&l.home_moneyline!==undefined?g.home+" "+signed(l.home_moneyline)+" / "+g.away+" "+signed(l.away_moneyline):key==="spread"&&l.home_spread!==undefined?g.home+" "+signed(l.home_spread):key==="total"&&l.total!==undefined?String(l.total):"—";
   for(const value of [line,(g.picks.regular[key]||"No pick"),(g.picks.ml[key]||"No pick")]){
    const td=document.createElement("td");td.textContent=value==="home"?g.home:value==="away"?g.away:value==="over"?"Over":value==="under"?"Under":value;tr.append(td);
   }
   body.append(tr);
  }
  table.append(body);el.append(table);
  if(l.display_only){
   const source=document.createElement("p");source.className="muted";
   source.textContent="DraftKings via ESPN, not used for grading · checked "+date.format(new Date(l.observed_at));
   el.append(source);
  }
  const stats=g.advanced;
  if(stats){
   const details=document.createElement("details");details.className="advanced";
   const summary=document.createElement("summary");summary.textContent="Team stats that shape the projection";details.append(summary);
   const note=document.createElement("p");note.className="advanced-note";note.textContent="Pregame averages from prior box scores; per 100 possessions where noted.";details.append(note);
   const t=document.createElement("table");t.className="advanced-table";
   t.innerHTML="<thead><tr><th>Team</th><th>Pts / 100</th><th>Opp pts / 100</th><th>eFG%</th><th>Turnovers</th><th>O-reb%</th><th>Pace</th></tr></thead>";
   const tb=document.createElement("tbody");
   for(const [name,m] of [[g.away,stats.away],[g.home,stats.home]]){
    const tr=document.createElement("tr");const team=document.createElement("th");team.scope="row";team.textContent=name;tr.append(team);
    const values=m?.games? [fmt(m.off_efficiency),fmt(m.def_efficiency),fmt(m.efg_pct)+"%",fmt(m.turnover_pct)+"%",fmt(m.off_rebound_pct)+"%",fmt(m.pace)] : ["—","—","—","—","—","—"];
    for(const v of values){const td=document.createElement("td");td.textContent=v;tr.append(td);}
    tb.append(tr);
   }
   t.append(tb);details.append(t);el.append(details);
  }
  const simulation=globalThis.collegeSim?.(g);if(simulation)el.append(simulation);
  return el;
 }
 function hasDkLine(g){
   const l=book(g);
   return (typeof l.home_spread==="number"&&Number.isFinite(l.home_spread))
    ||(typeof l.total==="number"&&Number.isFinite(l.total)&&l.total>0)
    ||[l.home_moneyline,l.away_moneyline].every(x=>typeof x==="number"&&Number.isFinite(x)&&Math.abs(x)>=100);
  }
  function setupFilters(games,historical){
  let selector=null;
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
   if(visible.length)grid.replaceChildren(...visible.map(g=>card(g,selector)));
   else{const empty=document.createElement("p");empty.className="empty";empty.textContent=games.length?"No games match those filters. Try another conference or date range.":"No upcoming games with DraftKings lines yet.";grid.replaceChildren(empty);}
  }
  conference.addEventListener("change",apply);from.addEventListener("change",apply);through.addEventListener("change",apply);
  $("ncaam-filter-clear").addEventListener("click",()=>{conference.value="";from.value="";through.value="";apply();});
  apply();
  historical.then(value=>{if(value){selector=value;apply();}});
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
  let games=data.upcoming.filter(g=>!g.final&&Date.parse(g.kickoff)>Date.now()&&hasDkLine(g));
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
