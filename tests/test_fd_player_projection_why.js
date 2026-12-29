const assert=require("node:assert/strict");
const api=require("../assets/fd-player-projection-why.js");
const row={
 game_id:"2026_16_TB_ATL",player_id:"00-0034855",team:"TB",opponent:"ATL",position:"QB",stat_key:"passing_yards",projection:227.4,
 last_5:[187,323,234,306,167],last_5_avg:243.4,last_5_opportunities_avg:37.4,opportunity_type:"attempts",expected_opportunities:35,
 expected_yards_per_opportunity:6.52,opponent_adjustment:1.01,opponent_adjustment_basis:"position_market",game_script_adjustment:.9945,
 method:"Team-volume and teammate-share allocation, recency-weighted player efficiency, season shrinkage, capped opponent and game-script adjustments",
 opponent_position_context:{position:"QB",stat_key:"passing_yards",season_allowed_per_game:243.8,last_5_allowed_per_game:248.4,games:14,last_5_games:5,rank:20,ranked_teams:32},
 player_ml_shadow:{family:"free-nfl-advanced-ridge-v1",candidate:224.5,features_used:["snap"]}
};
const game={date:"2026-12-27T18:00:00Z",state:"pre",away:{abbr:"TB"},home:{abbr:"ATL"}};
const input={row,game,gameId:row.game_id,feedAt:"2026-12-27T16:06:08Z",now:Date.parse("2026-12-27T17:30:00Z")};
const d=api.build(input), html=api.render(input);
assert.deepEqual(d.recent.values,[187,323,234,306,167]);assert.equal(d.recent.avg,243.4);
assert.match(html,/35 attempts.*37\.4.*6\.52 yards per attempt/);
assert.match(html,/position-group defense \+1\.0%/);assert.match(html,/243\.8 passing yards to opposing quarterbacks/);
assert.match(html,/248\.4 per game/);assert.match(html,/playing time/);assert.match(html,/Individual contributions aren’t saved/);
assert.doesNotMatch(html,/97\.6%/,"Do not imply quarterback workload is a simultaneous team share");
assert.equal(api.build({...input,gameId:"2026_15_TB_ATL"}),null);
assert.equal(api.build({...input,row:{...row,opponent:"NO"}}),null);
assert.equal(api.build({...input,feedAt:game.date}),null);
assert.equal(api.build({...input,game:{...game,state:"in"},now:Date.parse(game.date)+1000}),null,"live needs explicit archive capture");
const captured="2026-12-27T17:30:00Z",arch={game_id:row.game_id,player_id:row.player_id,team:row.team,opponent:row.opponent,stat_key:row.stat_key,projection:row.projection,forecast_captured_at_utc:captured};
const live={...input,row:arch,game:{...game,state:"in"},now:Date.parse(game.date)+1000,supplement:{row,feedAt:input.feedAt}};
assert.match(api.render(live),/35 attempts/);
assert.doesNotMatch(api.render({...live,supplement:{row:{...row,projection:250},feedAt:input.feedAt}}),/35 attempts/);
assert.doesNotMatch(api.render({...live,supplement:{row,feedAt:game.date}}),/35 attempts/);
assert.doesNotMatch(api.render({...live,supplement:{row:{...row,player_id:"different"},feedAt:input.feedAt}}),/35 attempts/);
// Count model baseline and factors; ESPN context only for same-season prior weeks and stable player id.
const count={...arch,stat_key:"player_pass_completions",projection:22.5,recent_5_avg:24.4,base_projection:22.24,defense_factor:1.0121,workload_factor:1};
const recentFeed={source:"ESPN final box scores",season:2026,through_week:15,updated_at_utc:"2026-12-26T18:00:00Z",players:{[count.player_id+"|player_pass_completions"]:{games:[{week:11,actual:20},{week:12,actual:25},{week:13,actual:26},{week:14,actual:31},{week:15,actual:20}]}}};
const countInput={...live,row:count,recentFeed,supplement:null};
assert.match(api.render(countInput),/24\.4 completions/);assert.match(api.render(countInput),/Starts at 22\.2 completions.*opponent \+1\.2%/);
assert.match(api.render(countInput),/ESPN final stat logs/);
assert.doesNotMatch(api.render({...countInput,recentFeed:{...recentFeed,updated_at_utc:game.date}}),/ESPN final stat logs/);
assert.doesNotMatch(api.render({...countInput,recentFeed:{...recentFeed,season:2025}}),/ESPN final stat logs/);
assert.doesNotMatch(api.render({...countInput,recentFeed:{...recentFeed,through_week:16}}),/ESPN final stat logs/);
// A newer opponent file is never a substitute for saved pregame context.
const defenseRow={...arch,position:"QB",player_ml_shadow:{candidate:224.5}};
const df={source:"nflverse",season:2026,generated_at_utc:"2026-12-27T16:58:50Z",contexts:{"2026|16|ATL|QB|passing_yards":row.opponent_position_context}};
assert.match(api.render({...live,row:defenseRow,supplement:null,defensiveFeed:df}),/243\.8 passing yards/);
assert.doesNotMatch(api.render({...live,row:defenseRow,supplement:null,defensiveFeed:{...df,generated_at_utc:game.date}}),/243\.8 passing yards/);
assert.doesNotMatch(api.render({...live,row:defenseRow,supplement:null,defensiveFeed:{...df,contexts:{"2026|16|NO|QB|passing_yards":row.opponent_position_context}}}),/243\.8 passing yards/);
console.log("Player projection context: model inputs, recent stats, archived identity, pregame sources, count factors, and ML attribution verified.");
const skattebo={...row,player:"Cam Skattebo",position:"RB",stat_key:"receiving_yards",market_key:"player_rec_yds",projection:15.1,dk_line:8.5,last_5:[44,14,10,7,5],last_5_avg:16,opponent_position_context:{position:"RB",stat_key:"receiving_yards",rank:31,ranked_teams:32,season_allowed_per_game:41.8,last_5_allowed_per_game:65.8,games:14,last_5_games:5}};
const scout=api.build({...input,row:skattebo});
assert.match(scout.scouting[0],/second-most receiving yards to running backs \(41.8 per game\).*65.8 per game/);
assert.match(scout.scouting[1],/3 of 5 recent games.*less in 2/);
assert.doesNotMatch(api.render({...input,row:{...skattebo,opponent_position_context:{...skattebo.opponent_position_context,ranked_teams:12,rank:11}}}),/second-most/);
const runner={...row,stat_key:"rushing_yards",market_key:"player_rush_yds",last_5:[-1,4,0,6,10],dk_line:4,projection:5};
assert.deepEqual(api.build({...input,row:runner}).recent.values,[-1,4,0,6,10]);
assert.match(api.render({...input,row:runner}),/2 of 5 recent games and less in 2; 1 exactly matched it/);
