"use strict";
const assert=require("node:assert/strict");
const {selectedNFL,pairedCollege}=require("../lab/lab.js");
const feed=require("../data/live-v2.json"),rotation=require("../data/ml-card-rotation.json");
const sample=feed.games.map(g=>selectedNFL(feed,rotation,g)).find(Boolean);
if(sample){
  assert.equal(sample.algorithms.length,2);
  assert.ok(sample.home>=0&&sample.away>=0);
}
const game={game_id:"test",kickoff_utc:"2099-01-03T20:00:00Z"};
const forecast={generated_at_utc:"2099-01-03T19:00:00Z"};
const pick=(market,prediction)=>({
 game_id:game.game_id,kickoff_utc:game.kickoff_utc,source_forecast_at_utc:forecast.generated_at_utc,
 generated_at_utc:"2099-01-03T19:15:00Z",player_id:"GAME",market,predictions:{xgboost:prediction},selected:{model:"xgboost"}
});
const rows=[pick("game_margin_home",7),pick("game_total",41)];
assert.deepEqual(selectedNFL(forecast,{research_only:true,candidates:rows},game),{away:17,home:24,algorithms:["XGBoost","XGBoost"]});
assert.equal(selectedNFL(forecast,{research_only:true,candidates:[...rows,rows[0]]},game),null);
assert.equal(selectedNFL(forecast,{research_only:true,candidates:[{...rows[0],generated_at_utc:game.kickoff_utc},rows[1]]},game),null);
assert.equal(selectedNFL(forecast,{research_only:false,candidates:rows},game),null);
assert.equal(selectedNFL({generated_at_utc:"2099-01-03T19:01:00Z"},{research_only:true,candidates:rows},game),null);
const ncaam=require("../data/college-basketball.json");
assert.ok(Object.hasOwn(pairedCollege(ncaam).winner,"captured"));
assert.ok(!Object.hasOwn(pairedCollege(ncaam).winner,"regular_hits"));
console.log("Dev Lab rejects mismatched NFL ML and avoids treating blend coverage as a paired pick record.");
