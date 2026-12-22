const assert=require('assert');
const {create}=require('../assets/fd-ml-rotation.js');
const now=Date.parse('2026-11-18T12:00:00Z');
const live={season:2026,week:11,generated_at_utc:'2026-11-18T11:00:00Z'};
const players={generated_at_utc:'2026-11-18T11:01:00Z'},counts={generated_at_utc:'2026-11-18T10:00:00Z'};
const rotation={research_only:true,season:2026,week:11,generated_at_utc:'2026-11-18T11:02:00Z',forecast_generated_at_utc:live.generated_at_utc,player_generated_at_utc:players.generated_at_utc,count_generated_at_utc:counts.generated_at_utc,decisions:{passing_yards:{model:'xgboost',samples:20,week:10,season:2026}},candidates:[{game_id:'g',player_id:'p',market:'passing_yards',selected:{model:'xgboost',samples:20,week:10,season:2026},kickoff_utc:'2026-11-19T18:00:00Z',predictions:{xgboost:245}}]};
assert.strictEqual(create(rotation,live,players,counts,now)('g','p','passing_yards').candidate,245);
assert.strictEqual(create(rotation,{...live,generated_at_utc:'different'},players,counts,now)('g','p','passing_yards'),null);
assert.strictEqual(create(rotation,live,{generated_at_utc:'different'},counts,now)('g','p','passing_yards'),null);
assert.strictEqual(create({...rotation,candidates:[...rotation.candidates,...rotation.candidates]},live,players,counts,now)('g','p','passing_yards'),null);
assert.strictEqual(create(rotation,live,players,counts,Date.parse('2026-11-19T19:00:00Z'))('g','p','passing_yards'),null);
console.log('ML card rotation tests passed');

const recent={...rotation,candidates:[{...rotation.candidates[0],selected:{model:'xgboost_recent',samples:20,week:10,season:2026},predictions:{xgboost_recent:242}}]};
assert.strictEqual(create(recent,live,players,counts,now)('g','p','passing_yards').candidate,242);

const formRecent={...rotation,candidates:[{...rotation.candidates[0],selected:{model:'xgboost_form_recent',samples:20,week:10,season:2026},predictions:{xgboost_form_recent:240}}]};
assert.strictEqual(create(formRecent,live,players,counts,now)('g','p','passing_yards').candidate,240);

const expandedModel='research_efficiency_ridge_v1';
const expandedMargin={game_id:'g',player_id:'GAME',market:'game_margin_home',
 kickoff_utc:'2026-11-19T18:00:00Z',selected:{model:expandedModel,reason:'approved_expanded_margin',samples:800},
 predictions:{[expandedModel]:-7.2,current:3},
 expanded_margin_source:{game_id:'g',kickoff_utc:'2026-11-19T18:00:00Z',training_rows:800,projected_margin_home:-7.2}};
const oneML={...rotation,candidates:[...rotation.candidates,expandedMargin]};
assert.strictEqual(create(oneML,live,players,counts,now)('g','GAME','game_margin_home').candidate,-7.2);
assert.strictEqual(create(oneML,live,players,counts,now)('g','p','passing_yards').candidate,245);
assert.strictEqual(create({...oneML,candidates:[{...expandedMargin,expanded_margin_source:{...expandedMargin.expanded_margin_source,projected_margin_home:100}}]},live,players,counts,now)('g','GAME','game_margin_home'),null);
