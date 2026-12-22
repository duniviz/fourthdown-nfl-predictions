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

// Expanded margin is an explicit research comparison, never accepted blindly.
const expandedGame={...game,home:"PHI",away:"HOU"};
const expandedModel="research_efficiency_ridge_v1";
const expanded={
 ...rows[0],
 selected:{model:expandedModel,reason:"approved_expanded_margin",samples:1071},
 predictions:{...rows[0].predictions,[expandedModel]:7},
 expanded_margin_source:{
  game_id:game.game_id,home:expandedGame.home,away:expandedGame.away,kickoff_utc:game.kickoff_utc,
  training_rows:1071,projected_margin_home:7,
  source_forecast_at_utc:"2099-01-03T18:20:00Z",forecast_at_utc:"2099-01-03T18:35:00Z",generated_at_utc:"2099-01-03T18:35:01Z"
 }
};
const checkExpanded=(candidate=expanded,total=rows[1],extras=[])=>selectedNFL(forecast,{
 research_only:true,candidates:[candidate,total,...extras]
},expandedGame);
assert.deepEqual(checkExpanded(),{away:17,home:24,algorithms:["Research efficiency ridge","XGBoost"]});
assert.equal(checkExpanded({...expanded,expanded_margin_source:null}),null);
for(const patch of [
 {game_id:"different"},{home:"different"},{away:"different"},{training_rows:1},{projected_margin_home:8},
 {kickoff_utc:"2099-01-03T20:01:00Z"},{forecast_at_utc:null},{generated_at_utc:"2099-01-03T19:30:00Z"},
 {source_forecast_at_utc:"2099-01-03T19:10:00Z"}
]) assert.equal(checkExpanded({...expanded,expanded_margin_source:{...expanded.expanded_margin_source,...patch}}),null);
for(const patch of [{samples:149},{reason:"unknown"},{model:"unknown"}])
 assert.equal(checkExpanded({...expanded,selected:{...expanded.selected,...patch}}),null);
assert.equal(checkExpanded({...expanded,source_forecast_at_utc:"2099-01-03T18:00:00Z"}),null);
assert.equal(checkExpanded({...expanded,generated_at_utc:game.kickoff_utc}),null);
assert.equal(checkExpanded(expanded,rows[1],[{...expanded,source_forecast_at_utc:"2099-01-03T18:00:00Z"}]),null);
assert.equal(checkExpanded(expanded,{...expanded,market:"game_total"}),null);

const ncaam=require("../data/college-basketball.json");
assert.ok(Object.hasOwn(pairedCollege(ncaam).winner,"captured"));
assert.ok(!Object.hasOwn(pairedCollege(ncaam).winner,"regular_hits"));
console.log("Dev Lab rejects mismatched NFL ML and avoids treating blend coverage as a paired pick record.");
