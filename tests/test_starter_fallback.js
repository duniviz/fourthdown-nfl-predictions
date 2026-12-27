const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const api=require("../assets/fd-starter-fallback.js");
const kickoff="2026-12-27T18:00:00Z",gid="2026_16_CAR_PIT",starter={game_id:gid,season:2026,week:16,team:"PIT",player:"Will Howard",position:"QB",status:"projected",depth_rank:1,source:"ESPN depth chart",source_url:"https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/23/depthcharts",observed_at_utc:"2026-12-27T16:06:02Z"};
const quote={player:"Will Howard",market_key:"player_pass_yds",line:177.5,home_team:"PIT",away_team:"CAR",commence_time:kickoff,last_update:Date.parse("2026-12-27T17:18:42Z"),provider_last_update:Date.parse("2026-12-27T17:18:18Z"),observed_at_utc:"2026-12-27T17:18:42Z"};
const roster={team:{id:"23",abbreviation:"PIT"},season:{year:2026},athletes:[{items:[{displayName:"Will Howard",id:"4429955",position:{abbreviation:"QB"}}]}]};
const index=q=>({find:()=>q,team:x=>x,market:x=>x});
const input={starters:[starter],existing:[],roster:[],gameId:gid,game:{date:kickoff,state:"in",home:{abbr:"PIT"},away:{abbr:"CAR"}},quoteIndex:index(quote),now:Date.parse(kickoff)+1000,fetchRoster:async id=>{assert.equal(id,"23");return roster;}};
(async()=>{
 const result=await api.build(input);
 assert.equal(result.length,1);assert.equal(result[0].espn_athlete_id,"4429955");assert.equal(result[0].dk_line,177.5);
 assert.equal(result[0].projection,null);assert.equal(result[0].starter_status,"projected_starter");assert.equal(result[0].starter_fallback,true);
 assert.match(result[0].late_projection_note,/No saved pregame projection/);
 for(const q of [{...quote,player:"Will Howard Jr."},{...quote,commence_time:"2026-12-27T18:01:00Z"},{...quote,observed_at_utc:kickoff},{...quote,provider_last_update:Date.parse(kickoff)},{...quote,away_team:"CLE"},null]){
  assert.equal((await api.build({...input,quoteIndex:index(q)})).length,0);
 }
 assert.equal((await api.build({...input,starters:[{...starter,observed_at_utc:kickoff}]})).length,0);
 assert.equal((await api.build({...input,starters:[{...starter,depth_rank:2}]})).length,0);
 assert.equal((await api.build({...input,starters:[starter,{...starter,player:"Another QB"}]})).length,0);
 assert.equal((await api.build({...input,fetchRoster:async()=>({...roster,team:{id:"23",abbreviation:"CLE"}})})).length,0);
 assert.equal((await api.build({...input,fetchRoster:async()=>({...roster,athletes:[{items:[...roster.athletes[0].items,{displayName:"Will Howard",id:"123",position:{abbreviation:"QB"}}]}]})})).length,0);
 assert.equal((await api.build({...input,fetchRoster:async()=>null})).length,0);
 assert.equal((await api.build({...input,existing:[{...starter,opponent:"CAR",market_key:"player_pass_yds",projection:180}]})).length,0);
 assert.equal((await api.build({...input,starters:[{...starter,espn_athlete_id:"4429955",espn_team_id:"23",kickoff_utc:kickoff}],fetchRoster:async()=>{throw Error("Explicit source ID needs no roster fetch");}})).length,1);
 // Live tracker requires exact ESPN identity for these special cards.
 const tracker=fs.readFileSync("live-player-tracker.js","utf8");
 const start=tracker.indexOf("function matchActual("),end=tracker.indexOf("function cardGameId",start);
 const ctx={teamKey:x=>x,playerKey:x=>x,samePlayer:(a,b)=>a===b};vm.createContext(ctx);vm.runInContext(tracker.slice(start,end),ctx);
 const rows=[{player:"Will Howard",player_id:"999",team:"PIT",market:"passing_yards",game_id:"game1",actual:200}];
 assert.equal(ctx.matchActual(rows,"Will Howard","PIT","passing_yards","4429955","game1",true),null);
 rows[0].player_id="4429955";assert.equal(ctx.matchActual(rows,"Will Howard","PIT","passing_yards","4429955","game1",true).actual,200);
 console.log("Starter fallback: exact role receipt, quote, ESPN ID and live actual guards passed");
})().catch(e=>{console.error(e);process.exit(1)});
