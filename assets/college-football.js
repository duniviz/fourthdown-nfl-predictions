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
  const filterDate = new Intl.DateTimeFormat("en-CA", {year:"numeric",month:"2-digit",day:"2-digit",timeZone:"America/Chicago"});
  const fmt = v => typeof v === "number" ? String(v) : "—";
  const signed = v => typeof v === "number" ? (v > 0 ? "+" : "")+v : "—";
  const side = (g, p) => p==="home" ? g.home : p==="away" ? g.away : p==="over" ? "Over" : p==="under" ? "Under" : "—";
  const visibleLines = g => g.display_lines?.display_only ? g.display_lines : (g.lines||{});
  const lines = g => {
    const l=visibleLines(g);
    return [
      l.home_moneyline !== undefined ? g.away+" "+signed(l.away_moneyline)+" / "+g.home+" "+signed(l.home_moneyline) : "—",
      l.home_spread !== undefined ? g.home+" "+signed(l.home_spread) : "—",
      fmt(l.total)
    ];
  };
  function projectedScore(label, away, awayPoints, home, homePoints, model) {
    const tile=mk("div"); tile.className="cf-projection cf-projection-"+model;
    const title=mk("span",label); title.className="cf-projection-label";
    const teams=mk("div"); teams.className="cf-projection-teams";
    for(const [team,points] of [[away,awayPoints],[home,homePoints]]){
      const row=mk("div"); row.className="cf-projection-team";
      row.append(mk("span",team),mk("strong",fmt(points)));
      teams.append(row);
    }
    tile.append(title,teams);
    return tile;
  }
  function match(g) {
    const el=mk("article"); el.className="card";
    el.append(mk("h3",g.away+" at "+g.home),
      mk("p",date.format(new Date(g.kickoff))+(g.neutral?" · Neutral site":"")+(g.postseason_label?" · "+g.postseason_label:"")+
        (g.locked_at && !visibleLines(g).display_only ? " · Locked pregame" : "")));
    const scores=mk("div"); scores.className="cf-score-projections";
    scores.append(projectedScore("Our projection",g.away,g.regular.away_points,g.home,g.regular.home_points,"regular"),
      projectedScore("ML projection",g.away,g.ml.away_points,g.home,g.ml.home_points,"ml"));
    el.append(scores);
    const tbl=mk("table"), head=mk("thead"), tr=mk("tr");
    for(const label of ["Market","Sportsbook line","Our pick","ML pick"]){const th=mk("th",label);th.scope="col";tr.append(th);}
    head.append(tr);tbl.append(head);
    const body=mk("tbody"), dk=lines(g);
    for(const [[key,label],i] of markets.map((m,i)=>[m,i])){
      const row=mk("tr"), th=mk("th",label); th.scope="row"; row.append(th,mk("td",dk[i]));
      for(const model of ["regular","ml"]){
        row.append(mk("td",side(g,g.picks[model][key])));
      }
      body.append(row);
    }
    tbl.append(body); el.append(tbl);
    if(g.advanced){
      const details=mk("details");details.className="advanced";
      details.append(mk("summary","Team stats that shape the projection"));
      details.append(mk("p","Pregame averages per play from earlier games. Higher offensive EPA is better; lower defensive EPA allowed is better."));
      const stats=mk("table");stats.className="advanced-table";const head=mk("thead"),hrow=mk("tr");
      for(const label of ["Team","Off EPA / play","Off success","Def EPA allowed","Def success"]){const th=mk("th",label);th.scope="col";hrow.append(th);}
      head.append(hrow);stats.append(head);const sb=mk("tbody");
      for(const [name,m] of [[g.away,g.advanced.away],[g.home,g.advanced.home]]){
        const row=mk("tr"),team=mk("th",name);team.scope="row";row.append(team);
        const show=(v,d)=>Number.isFinite(Number(v))?Number(v).toFixed(d):"—";
        const values=m?.available?[show(m.off_epa,2),show(Number(m.off_success)*100,0)+"%",show(m.def_epa,2),show(Number(m.def_success)*100,0)+"%"]:["—","—","—","—"];
        for(const v of values)row.append(mk("td",v));sb.append(row);
      }
      stats.append(sb);details.append(stats);el.append(details);
    }
    if(g.ml_variant==="pace_v1")el.append(mk("p","ML includes drive and snap pace."));
    const l=visibleLines(g), t=l.observed_at;
    if(t)el.append(mk("p",(l.display_only?"DraftKings via ESPN, not used for grading · checked ":"DraftKings checked ")+date.format(new Date(t))));
    const simulation=globalThis.collegeSim?.(g);if(simulation)el.append(simulation);
    return el;
  }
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
  function hasDkLine(g){
   const l=visibleLines(g);
   return (typeof l.home_spread==="number"&&Number.isFinite(l.home_spread))
    ||(typeof l.total==="number"&&Number.isFinite(l.total)&&l.total>0)
    ||[l.home_moneyline,l.away_moneyline].every(x=>typeof x==="number"&&Number.isFinite(x)&&Math.abs(x)>=100);
  }
  function setupFilters(games) {
    const conference=get("cf-conference"), from=get("cf-date-from"), through=get("cf-date-through"), count=get("cf-filter-count");
    const names=[...new Set(games.flatMap(g=>[g.home_conference,g.away_conference]).filter(Boolean))].sort((a,b)=>a.localeCompare(b));
    conference.replaceChildren(mk("option","All conferences"));conference.options[0].value="";
    conference.disabled=!names.length;
    conference.title=names.length?"":"Conference labels aren’t in this feed yet";
    for(const name of names){const option=mk("option",name);option.value=name;conference.append(option);}
    function day(value){const parts=Object.fromEntries(filterDate.formatToParts(new Date(value)).map(p=>[p.type,p.value]));return `${parts.year}-${parts.month}-${parts.day}`;}
    function apply(){
      const selected=conference.value, start=from.value, end=through.value;
      const visible=games.filter(g=>(!selected||g.home_conference===selected||g.away_conference===selected)&&(!start||day(g.kickoff)>=start)&&(!end||day(g.kickoff)<=end));
      count.textContent=`Showing ${visible.length} of ${games.length} games` +
        (games.length&&!names.length?" · Conference labels are unavailable. You can still filter by date.":"");
      const cards=visible.length?visible.map(match):[mk("p",games.length?"No games match those filters. Try another conference or date range.":"No upcoming games with DraftKings lines yet.")];
      get("cf-up").replaceChildren(...cards);
    }
    conference.addEventListener("change",apply);from.addEventListener("change",apply);through.addEventListener("change",apply);
    get("cf-filter-clear").addEventListener("click",()=>{conference.value="";from.value="";through.value="";apply();});
    apply();
  }
  async function draw(d) {
    const now=Date.now();
    let upcoming=d.upcoming.filter(g=>!g.final&&now<Date.parse(g.kickoff)&&hasDkLine(g));
    const results=(d.results||[]).filter(hasDkLine);
    if(upcoming.length&&!upcoming.some(g=>g.home_conference||g.away_conference)){
      get("cf-filter-count").textContent="Loading conferences…";
      const fallback=await read("data/college-football-conferences.json").catch(()=>null);
      if(fallback?.season===d.season) upcoming=upcoming.map(g=>{
        const entry=fallback.games?.[g.id];
        if(!Array.isArray(entry)||Date.parse(entry[0])!==Date.parse(g.kickoff)||entry[1]!==g.home||entry[2]!==g.away)return g;
        return {...g,home_conference:entry[3],away_conference:entry[4]};
      });
    }
    get("cf-status").textContent="Forecasts updated "+date.format(new Date(d.generated_at))+
      " · "+d.training_games.toLocaleString()+" FBS training games"+
      (d.training ? " ("+d.training.first_season+"–"+d.training.latest_season+"), latest training result: "+
        date.format(new Date(d.training.latest_completed_kickoff))+" kickoff." : ".")+
      (upcoming.some(g=>hasDkLine(g))?"":" No verified DraftKings lines in this update.");
    setupFilters(upcoming);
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
