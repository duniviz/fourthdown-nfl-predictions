"use strict";
(() => {
 const $=id=>document.getElementById(id);
 const fmt=x=>Number.isFinite(Number(x))?Number(x).toFixed(1):"—";
 const date=new Intl.DateTimeFormat("en-US",{weekday:"short",month:"short",day:"numeric",hour:"numeric",minute:"2-digit",timeZone:"America/Chicago",timeZoneName:"short"});
 const filterDate=new Intl.DateTimeFormat("en-CA",{year:"numeric",month:"2-digit",day:"2-digit",timeZone:"America/Chicago"});
 function card(g){
  const el=document.createElement("article");el.className="game-card";
  const title=document.createElement("h2");title.textContent=g.away+" at "+g.home;el.append(title);
  const kickoff=document.createElement("p");kickoff.className="kickoff";kickoff.textContent=date.format(new Date(g.kickoff))+(g.neutral?" · Neutral site":"");el.append(kickoff);
  const scores=document.createElement("div");scores.className="score-grid";
  for(const [label,model,cls] of [["Our projection",g.regular,"score-our"],["ML projection",g.ml,"score-ml"]]){
   const box=document.createElement("section");box.className="score-tile "+cls;
   const cap=document.createElement("span");cap.className="score-label";cap.textContent=label;box.append(cap);
   for(const [team,val] of [[g.away,model.away_points],[g.home,model.home_points]]){
    const row=document.createElement("div");row.className="score-team";
    const name=document.createElement("span");name.textContent=team;
    const pts=document.createElement("strong");pts.textContent=fmt(val);
    row.append(name,pts);box.append(row);
   }
   const meta=document.createElement("small");meta.className="score-meta";
   meta.textContent="Spread "+(model.home_margin>0?g.home+" by ":g.away+" by ")+fmt(Math.abs(model.home_margin))+" · Total "+fmt(model.total);
   box.append(meta);scores.append(box);
  }
  el.append(scores);
  const table=document.createElement("table");table.innerHTML="<thead><tr><th>Market</th><th>DraftKings line</th><th>Our pick</th><th>ML pick</th></tr></thead>";
  const body=document.createElement("tbody");
  for(const [label,key] of [["Winner","winner"],["Spread","spread"],["Over / under","total"]]){
   const tr=document.createElement("tr"),th=document.createElement("th");th.scope="row";th.textContent=label;tr.append(th);
   const signed=x=>(Number(x)>0?"+":"")+String(x);
   const line=key==="winner"&&g.lines.home_moneyline!==undefined?g.home+" "+signed(g.lines.home_moneyline)+" / "+g.away+" "+signed(g.lines.away_moneyline):key==="spread"&&g.lines.home_spread!==undefined?g.home+" "+signed(g.lines.home_spread):key==="total"&&g.lines.total!==undefined?String(g.lines.total):"—";
   for(const value of [line,(g.picks.regular[key]||"No pick"),(g.picks.ml[key]||"No pick")]){
    const td=document.createElement("td");td.textContent=value==="home"?g.home:value==="away"?g.away:value==="over"?"Over":value==="under"?"Under":value;tr.append(td);
   }
   body.append(tr);
  }
  table.append(body);el.append(table);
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
  return el;
 }
 function setupFilters(games){
  const conference=$("ncaam-conference"),from=$("ncaam-date-from"),through=$("ncaam-date-through"),count=$("ncaam-filter-count"),grid=$("ncaam-games");
  const names=[...new Set(games.flatMap(g=>[g.home_conference,g.away_conference]).filter(Boolean))].sort((a,b)=>a.localeCompare(b));
  conference.replaceChildren(new Option("All conferences",""));
    conference.disabled=!names.length;
    conference.title=names.length?"":"Conference labels aren’t in this feed yet";
  for(const name of names)conference.add(new Option(name,name));
  function day(value){const parts=Object.fromEntries(filterDate.formatToParts(new Date(value)).map(p=>[p.type,p.value]));return `${parts.year}-${parts.month}-${parts.day}`;}
  function apply(){
   const selected=conference.value,start=from.value,end=through.value;
   const visible=games.filter(g=>(!selected||g.home_conference===selected||g.away_conference===selected)&&(!start||day(g.kickoff)>=start)&&(!end||day(g.kickoff)<=end));
   count.textContent=`Showing ${visible.length} of ${games.length} games`;
   if(visible.length)grid.replaceChildren(...visible.map(card));
   else{const empty=document.createElement("p");empty.className="empty";empty.textContent=games.length?"No games match those filters. Try another conference or date range.":"No scheduled games in the next 10 days.";grid.replaceChildren(empty);}
  }
  conference.addEventListener("change",apply);from.addEventListener("change",apply);through.addEventListener("change",apply);
  $("ncaam-filter-clear").addEventListener("click",()=>{conference.value="";from.value="";through.value="";apply();});
  apply();
 }
 const relative="data/college-basketball.json";
 const primary=location.hostname==="duniviz.github.io"
  ?"https://raw.githubusercontent.com/duniviz/fourthdown-nfl-predictions/main/"+relative:relative;
 const read=url=>fetch(url,{cache:"no-store"}).then(r=>{if(!r.ok)throw Error(r.status);return r.json();});
 read(primary).catch(err=>{if(primary===relative)throw err;return read(relative);}).then(data=>{
  const status=$("ncaam-status");
  status.textContent=data.training_games.toLocaleString()+" historical games · "+data.training.first_season+"–"+data.training.latest_season+" seasons · updated "+date.format(new Date(data.generated_at));
  setupFilters(data.upcoming.filter(g=>Date.parse(g.kickoff)>Date.now()));
 }).catch(()=>{$("ncaam-status").textContent="Basketball projections are updating. Please check back soon.";});
})();
