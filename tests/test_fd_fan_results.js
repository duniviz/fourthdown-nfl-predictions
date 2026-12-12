"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs");
const {collegeResults,nflResults}=require("../assets/fd-fan-results.js");
const win={matched:1,our:1,ml:0,pushes:0,missing:0,noPair:0};
const archive={season:2027,records:{}};
const kickoff="2026-12-09T21:00:00Z",final=[55,50];
const quote={event_id:"event-a",observed:"2026-12-09T20:30:00Z",quoted:"2026-12-09T20:29:00Z"};
const lock={captured:"2026-12-09T20:30:01Z",quote,models:{regular:[8,100],ml:[-4,104],hybrid:[90,1]}};
const r={kickoff,final,teams:["5","7"],early:{winner:quote},markets:{
 winner:{...lock,quote:{...quote,values:[-120,110]}},
 spread:{...lock,quote:{...quote,values:[-5]}},
 total:{...lock,quote:{...quote,values:[104.5]}}
}};
archive.records.first=r;
archive.records.earlyOnly={...r,final:undefined,markets:{}};
assert.deepEqual(collegeResults(archive).tallies,{
 winner:win,spread:{matched:0,our:0,ml:0,pushes:1,missing:0,noPair:0},
 total:{matched:1,our:0,ml:0,pushes:0,missing:0,noPair:0}
});
archive.records.bad={...r,markets:{winner:{...r.markets.winner,captured:kickoff},spread:{...r.markets.spread,quote:{...r.markets.spread.quote,values:[-3],quoted:"2026-12-09T00:00:00Z"}},total:{...r.markets.total,models:{regular:[0,10]}}}};
const failed=collegeResults(archive).tallies;
for(const name of ["winner","spread","total"])assert.equal(failed[name].missing,1);
assert.equal(collegeResults(archive).finals,2);
const nfl={weeks:[{season:2026,week:14,markets:[{market:"game_margin_home",details:[
 {market:"game_margin_home",game_id:"a",regular:2,ml:-3,actual:3,dk_line:-3,evidence_source:"recovered_pregame_observation",regular_pick_result:"push",ml_pick_result:"push"},
 {market:"game_margin_home",game_id:"b",regular:2,ml:-3,actual:3,dk_line:-3,evidence_source:"display_only"},
]},{market:"game_total",details:[
 {market:"game_total",game_id:"a",regular:43,ml:44,actual:31,dk_line:36,evidence_source:"official_lock",regular_pick_result:"miss",ml_pick_result:"no_pick"},
]}]}]};
const nflFinals={rows:["a","b"].map(game_id=>({game_id,season:2026,week:14,home_score:17,away_score:14}))};
const nf=nflResults(nfl,nflFinals);
assert.deepEqual(nf.tallies.winner,{...win,missing:1});
assert.equal(nf.tallies.spread.pushes,1);
assert.equal(nf.tallies.total.noPair,1);
assert.equal(nf.tallies.total.missing,1);
assert.equal(nflResults(nfl,nflFinals,"13").finals,0);
assert.throws(()=>nflResults(null,nflFinals));
assert.throws(()=>collegeResults({records:{}}));
for(const s of ["nfl","ncaaf","ncaam"])assert.match(fs.readFileSync("lab/results.html","utf8"),new RegExp("sport="+s));

const fullNFL=nflResults(require("../data/weekly-card-comparison.json"),require("../data/game-official-results.json"));
for(const row of Object.values(fullNFL.tallies))assert.equal(row.matched+row.pushes+row.missing+row.noPair,fullNFL.finals);
for(const [name,season] of [["college-football",2026],["college-basketball",2027]]){
 const c=collegeResults(require(`../research/ncaa/live/${name}/${season}.json`));
 for(const row of Object.values(c.tallies))assert.equal(row.matched+row.pushes+row.missing+row.noPair,c.finals);
}
console.log("Fan results preserve paired denominators, separate pushes and uncaptured markets, and reject unverified evidence.");
