"use strict";
(() => {
  const sports = {
    nfl: {name:"NFL", board:"index.html"},
    ncaaf: {name:"College Football", board:"college-football.html", feed:"college-football"},
    ncaam: {name:"College Basketball", board:"college-basketball.html", feed:"college-basketball"}
  };
  const names = {winner:"Winner",spread:"Spread",total:"Over / under"};
  const isNumber = x => typeof x === "number" && Number.isFinite(x);
  const isGameScore = x => Array.isArray(x) && x.length === 2 && x.every(n => Number.isInteger(n) && n >= 0);
  const paired = x => x === "hit" || x === "miss";
  const counters = () => ({matched:0,our:0,ml:0,pushes:0,missing:0,noPair:0});
  const newTallies = () => Object.fromEntries(Object.keys(names).map(k => [k,counters()]));
  const ms = x => typeof x === "string" && /(?:Z|[+-]\d\d:\d\d)$/.test(x) ? Date.parse(x) : NaN;
  function add(tally, our, ml, push = false) {
    if (push) { tally.pushes++; return; }
    if (!(paired(our) && paired(ml))) { tally.noPair++; return; }
    tally.matched++;
    tally.our += Number(our === "hit");
    tally.ml += Number(ml === "hit");
  }
  function grade(projected, actual) {
    if (Math.abs(projected) < 1e-9) return "no_pick";
    return Math.sign(projected) === Math.sign(actual) ? "hit" : "miss";
  }
  function unique(rows, key) {
    const values = new Map(), ambiguous = new Set();
    for(const row of rows) {
      const id = key(row);
      if(!id || ambiguous.has(id))continue;
      if(values.has(id)) { values.delete(id);ambiguous.add(id); }
      else values.set(id,row);
    }
    return values;
  }
  function nflResults(comparison, finals, week = "all") {
    if(!Array.isArray(comparison?.weeks) || !Array.isArray(finals?.rows))throw Error("NFL evidence unavailable");
    const tallies = newTallies();
    const metadata = comparison.weeks.filter(w=>Number.isInteger(w?.season)&&Number.isInteger(w?.week));
    const season = Math.max(...metadata.map(w=>w.season), ...finals.rows.filter(r=>Number.isInteger(r?.season)).map(r=>r.season));
    const rows = [...unique(finals.rows.filter(r=>r?.season===season&&isGameScore([r.home_score,r.away_score])), r=>r.game_id).values()];
    const weeks = [...new Set([...rows,...metadata.filter(w=>w.season===season)].map(w=>w.week))].sort((a,b)=>b-a);
    const evidence = metadata.filter(w=>w.season===season && (week==="all"||String(w.week)===week))
      .flatMap(w=>Array.isArray(w.markets)?w.markets:[])
      .filter(m=>["game_margin_home","game_total"].includes(m?.market))
      .flatMap(m=>Array.isArray(m.details)?m.details.filter(r=>r?.market===m.market):[]);
    const saved = unique(evidence.filter(r=>["official_lock","recovered_pregame_observation"].includes(r.evidence_source) &&
      [r.regular,r.ml,r.actual].every(isNumber)), r=>r.game_id+"|"+r.market);
    const seen = rows.filter(r=>week==="all"||String(r.week)===week);
    for(const r of seen) {
      const margin = r.home_score-r.away_score,total = r.home_score+r.away_score;
      for(const key of Object.keys(names)) {
        const rec = saved.get(r.game_id+"|"+(key==="total"?"game_total":"game_margin_home"));
        const actual = key==="total"?total:margin;
        const tally = tallies[key];
        if(!rec || Math.abs(rec.actual-actual)>1e-6 || (key!=="winner"&&!isNumber(rec.dk_line)) ||
           (key==="total"&&rec.dk_line<=0)) { tally.missing++; continue; }
        if(key==="winner")add(tally,grade(rec.regular,actual),grade(rec.ml,actual),actual===0);
        else {
          const relative = key==="spread"?actual+rec.dk_line:actual-rec.dk_line;
          // Use the official hit/miss verdicts computed before projection rounding.
          add(tally,rec.regular_pick_result,rec.ml_pick_result,Math.abs(relative)<1e-9);
        }
      }
    }
    return {tallies,weeks,season,finals:seen.length};
  }
  function goodCollegeMarket(key, lock, kickoff) {
    const q = lock?.quote,capture = ms(lock?.captured), checked = ms(q?.observed), quoted = ms(q?.quoted);
    if(typeof q?.event_id!=="string" || !q.event_id.trim() || !(quoted<=checked && checked-quoted<=7200000 && checked<=capture))return false;
    if([capture,checked].some(t=>!(kickoff-t>=600000&&kickoff-t<=3300000)))return false;
    if(!Array.isArray(q.values)||q.values.length!==(key==="winner"?2:1)||!q.values.every(isNumber))return false;
    if(key==="winner"&&!q.values.every(x=>Math.abs(x)>=100))return false;
    if(key==="total"&&q.values[0]<=0)return false;
    return true;
  }
  function collegeResults(archive) {
    if(!archive?.records||typeof archive.records!=="object"||Array.isArray(archive.records)||!Number.isInteger(archive.season))throw Error("College archive unavailable");
    const tallies = newTallies();
    let finals=0;
    for(const r of Object.values(archive.records)) {
      const kickoff=ms(r?.kickoff);
      if(!isGameScore(r?.final)||!Array.isArray(r?.teams)||r.teams.length!==2||r.teams.some(x=>typeof x!=="string"||!/^[0-9]+$/.test(x))||
         r.teams[0]===r.teams[1]||!(kickoff<Date.now()))continue;
      finals++;
      const [home,away] = r.final, margin=home-away, total=home+away;
      for(const key of Object.keys(names)) {
        const tally=tallies[key], lock=r.markets?.[key];
        if(!goodCollegeMarket(key,lock,kickoff)){tally.missing++;continue;}
        const [line]=lock.quote.values;
        const actual=key==="winner"?margin:key==="spread"?margin+line:total-line;
        const edge = model => {
          const p=lock.models?.[model];
          return Array.isArray(p)&&p.length===2&&p.every(isNumber)?
            key==="winner"?p[0]:key==="spread"?p[0]+line:p[1]-line:NaN;
        };
        const our=edge("regular"),ml=edge("ml");
        if(![our,ml].every(isNumber)){tally.missing++;continue;}
        // Mirror the archive grader's six-place tie boundary for market projections.
        add(tally,grade(key==="winner"?our:Math.round(our*1e6)/1e6,actual),grade(key==="winner"?ml:Math.round(ml*1e6)/1e6,actual),actual===0);
      }
    }
    return {tallies,season:archive.season,finals};
  }
  if(typeof module!=="undefined"&&module.exports) { module.exports={nflResults,collegeResults}; return; }
  const params=new URLSearchParams(location.search),requested=params.get("sport");
  const sport=Object.hasOwn(sports,requested)?requested:"nfl",info=sports[sport];
  const $=id=>document.getElementById(id);
  const el=(tag,label)=>{const x=document.createElement(tag);if(label!==undefined)x.textContent=label;return x;};
  const status=$("results-status"),summary=$("results-summary"),scope=$("results-scope");
  $("results-"+sport).setAttribute("aria-current","page");
  $("result-title").textContent=info.name+" results";
  $("results-back").href=info.board;
  $("results-back").textContent="Back to "+info.name;
  if(sport==="nfl")$("results-history").hidden=false;
  async function read(path) {
    const main="https://raw.githubusercontent.com/duniviz/fourthdown-nfl-predictions/main/";
    const get=async url=>{const r=await fetch(url,{cache:"no-cache"});if(!r.ok)throw Error("Results not available");return r.json();};
    return location.hostname==="duniviz.github.io"?get(main+path).catch(()=>get(path)):get(path);
  }
  function show(result) {
    status.textContent = result.finals ?
      result.finals+" finished "+(result.finals===1?"game":"games")+" in the available records." :
      "No verified final results available for this view yet.";
    scope.textContent = result.finals ?
      "“No capture” only counts finished games we can verify from the archive. Games absent from the archive are not included." :
      "No-capture totals aren’t known without verified finals in the archive.";
    if(!result.finals){ summary.replaceChildren();return; }
    const table=el("table");table.className="results-table";
    const head=el("thead"), header=el("tr"), body=el("tbody");
    for(const text of ["Market","Our Model","ML","Matched"]){const th=el("th",text);th.scope="col";header.append(th);}
    head.append(header);
    for(const [key,label] of Object.entries(names)){
      const n=result.tallies[key], row=el("tr"),th=el("th",label);th.scope="row";
      row.append(th);
      for(const value of [n.our,n.ml]){const td=el("td",n.matched?value+"/"+n.matched:"—");td.className="results-hit";row.append(td);}
      row.append(el("td",String(n.matched)));
      const second=el("tr"), detail=el("td",n.pushes+" "+(key==="winner"?"ties":"pushes")+" · "+n.missing+" no capture"+(n.noPair?" · "+n.noPair+" no comparison":""));
      detail.colSpan=4;second.className="results-coverage";second.append(detail);
      body.append(row,second);
    }
    table.append(head,body);summary.replaceChildren(table);
  }
  async function load() {
    if(sport==="nfl"){
      const [comparison,finals]=await Promise.all([read("data/weekly-card-comparison.json"),read("data/game-official-results.json")]);
      const all=nflResults(comparison,finals),select=$("results-week");
      if(all.weeks.length){
        select.append(el("option","All available weeks"));select.options[0].value="all";
        for(const week of all.weeks){const o=el("option","Week "+week);o.value=String(week);select.append(o);}
        $("results-week-control").hidden=false;
        select.addEventListener("change",()=>show(nflResults(comparison,finals,select.value)));
      }
      show(all);
    } else {
      const feed=await read("data/"+info.feed+".json");
      if(!Number.isInteger(feed.season)||feed.season<2000||feed.season>2100)throw Error("Unknown season");
      const archive=await read("research/ncaa/live/"+info.feed+"/"+feed.season+".json");
      if(archive.season!==feed.season)throw Error("Wrong archive season");
      show(collegeResults(archive));
    }
  }
  load().catch(()=>{status.textContent="Verified results couldn’t be loaded. Try again later.";});
})();
