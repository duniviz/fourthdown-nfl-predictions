"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs");
const {endpoint,dayKeys,normalizeEvent,validate,selectRows,statusLabel}=require("../assets/fd-score-ticker.js");
assert.deepEqual(dayKeys(Date.parse("2026-01-01T01:30:00Z")),["20251230","20251231","20260101"]);
assert.match(endpoint("ncaaf","20261228"),/football\/college-football\/scoreboard\?dates=20261228.*groups=80/);
assert.match(endpoint("ncaam","20261228"),/basketball\/mens-college-basketball\/scoreboard\?dates=20261228.*groups=50/);
assert.match(endpoint("nfl","20261228"),/football\/nfl\/scoreboard\?/);
assert.equal(endpoint("fake","20261228"),null);
const now=Date.parse("2026-12-27T20:00Z"),sample=(state,id="123",date="2026-12-27T19:00Z")=>({id,date,competitions:[{status:{type:{state,completed:state==="post",shortDetail:state==="in"?"3rd 8:12":state==="post"?"Final":""}},competitors:[
 {homeAway:"home",score:"7",team:{shortDisplayName:"Home",abbreviation:"H"}},
 {homeAway:"away",score:"3",team:{shortDisplayName:"Away",abbreviation:"A"}}
]}]});
const live=normalizeEvent(sample("in")),final=normalizeEvent(sample("post","124")),future=normalizeEvent(sample("pre","125","2026-12-28T19:00Z"));
assert.equal(live.home.score,"7");assert.match(statusLabel(live),/Live · 3rd 8:12/);
assert.match(statusLabel(live,true),/^Last known/);
assert.equal(final.away.score,"3");assert.equal(statusLabel(final),"Final");
assert.equal(future.away.score,null);assert.match(statusLabel(future),/Mon, Dec 28/);
assert.equal(normalizeEvent({...sample("in"),competitions:[]}),null);
assert.deepEqual(selectRows([future,final,live],now).map(g=>g.id),["123","125","124"]);
assert.deepEqual(selectRows([normalizeEvent(sample("pre","130")),live],now).map(g=>g.id),["123"]);
assert.equal(validate({...live,home:{name:"Home",score:false}}).away.score,null);
for(const [file,sport] of [["index.html","nfl"],["college-football.html","ncaaf"],["college-basketball.html","ncaam"]]){
 const html=fs.readFileSync(file,"utf8");
 assert.equal([...html.matchAll(/data-fd-score-ticker="([^"]+)"/g)].map(m=>m[1]).join(),sport);
 assert.match(html,/fd-score-ticker\.js\?v=(?:1|live-board-1)/);
}
assert.match(fs.readFileSync("index.html","utf8"),/fdTickerNflFeed=\{games:realGames,/);
console.log("Score ticker normalization, actual-only display, sport isolation, Central dates, and ordering passed.");
