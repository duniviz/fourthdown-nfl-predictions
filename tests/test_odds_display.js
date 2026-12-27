const assert=require('node:assert/strict');
const fs=require('node:fs');
const api=require('../assets/fd-betting-board.js');
const forecast={home:'BAL',away:'LAC',projected_home_score:24,projected_away_score:20};
const quote={home_spread:-3.5,home_spread_price:-110,away_spread_price:-105,total:46,over_price:105,under_price:-125,home_moneyline_price:-180,away_moneyline_price:155};
const rows=api.gameEdgeRows(forecast,quote,{});
assert.equal(rows.find(x=>x.kind==='Spread').odds,'-110');
assert.equal(rows.find(x=>x.kind==='Total').odds,'-125');
assert.equal(rows.find(x=>x.kind==='Winner').odds,'-180');
assert.match(api.table(rows,10),/DraftKings -125/);
assert.ok(api.gameEdgeRows(forecast,{home_spread:-3.5,total:46},{}).every(x=>x.odds===null));
const player=[{player:'Derrick Henry',team:'BAL',market:'Rushing yards',projection:69.1}];
const line={player:'Derrick Henry',market_key:'player_rushing_yards',line:80.5,under_price:-115,home_team:'Baltimore Ravens',away_team:'Los Angeles Chargers'};
assert.equal(api.propEdgeRows(player,[line])[0].odds,'-115');
assert.equal(api.propEdgeRows(player,[{...line,under_price:undefined}])[0].odds,null);
const board=fs.readFileSync('assets/fd-betting-board.js','utf8');
assert.match(board,/data-home-team=/);
const compact=fs.readFileSync('assets/fd-compact-desk.js','utf8');
assert.match(compact,/attachSlateCards/);
assert.match(compact,/replaceChildren\(card\)/);
const html=fs.readFileSync('index.html','utf8');
assert.match(html,/document\.addEventListener\('click',fdHandleMatchupClick\)/);
assert.match(html,/document\.addEventListener\('toggle',e=>/);
assert.match(fs.readFileSync('assets/fd-betting-board.css','utf8'),/fd-bb-odds/);
console.log('Odds and inline matchup checks passed');

// Older official histories contain the player and market, but no position.
// The verified-starter fallback must not create a second copy without odds.
const vm=require('node:vm');
const helpers=html.slice(html.indexOf('const fdStarterPropMarket='),html.indexOf('async function fdOpenMatchup(g){'));
const setup=html.slice(html.indexOf(' const playerKey=x=>',html.indexOf('async function fdOpenMatchup(g){')),html.indexOf(' const confirmedQbTeams='));
const starter={game_id:'2026_13_DAL_SEA',player:'Dak Prescott',team:'DAL',position:'QB',status:'confirmed'};
const archive={player_id:'00-0033077',player:'Dak Prescott',team:'DAL',stat_key:'passing_yards',projection:278.1,dk_line:255.5};
async function execute(basePlayers,gameStarters=[starter],allowQuote=true){
 const gameId=starter.game_id,date='2026-12-08T01:15:00Z',before='2026-12-08T00:20:00Z';
 const starters=gameStarters.map(s=>({...s,season:2026,week:13,confirmed_at_utc:before,source_url:'https://www.dallascowboys.com/confirmed',espn_athlete_id:'1234'}));
 const roster=basePlayers.map(r=>({...r,game_id:gameId,opponent:r.team==='DAL'?'SEA':'DAL'}));
 const g={date,state:'pre',home:{abbr:'SEA'},away:{abbr:'DAL'}},p={game_id:gameId};
 const dkIndex={market:x=>x==='passing_yards'?'player_pass_yds':x,team:x=>x,find:()=>allowQuote?{player:'Dak Prescott',market_key:'player_pass_yds',home_team:'SEA',away_team:'DAL',commence_time:date,line:255.5,observed_at_utc:before,last_update:Date.parse(before),provider_last_update:Date.parse(before)}:null};
 const window={FDStarterFallback:require('../assets/fd-starter-fallback.js')};
 // Match the explicitly pregame fixture clock rather than wall-clock date.
 const fakeDate=class extends Date{static now(){return Date.parse('2026-12-08T00:30:00Z');}};
 // The helper runs in this process and also needs an explicit deterministic now.
 const api=window.FDStarterFallback;window.FDStarterFallback={build:args=>api.build({...args,now:fakeDate.now()})};
 return vm.runInNewContext('(async()=>{'+helpers+setup+'\nreturn rawPlayers;})()',
  {basePlayers:roster,gameStarters:starters,verifiedStarterFeed:{starters},started:false,window,dkIndex,canon:x=>String(x||'').toUpperCase(),away:'DAL',home:'SEA',g,p,fdSavedScore:()=>null,getProjection:()=>p,archivedPlayers:[],playerResearch:roster,Date:fakeDate});
}
(async()=>{
 const deduped=await execute([archive,{...archive,stat_key:'rushing_yards',dk_line:9.5}]);
 assert.equal(deduped.length,2);
 assert.equal(deduped.filter(row=>row.stat_key==='passing_yards').length,1);
 assert.equal(deduped[0].dk_line,255.5);
 assert.equal(deduped[0].projection,278.1);
 assert.equal(deduped[0].starter_status,'confirmed_starter');
 const missing=await execute([{...archive,stat_key:'rushing_yards'}]);
 assert.equal(missing[1].verified_starter_only,true);assert.equal(missing[1].projection,null);
 assert.equal((await execute([{...archive,team:'SEA'}]))[1].verified_starter_only,true);
 assert.equal((await execute([], [starter], false)).length,0,'No fallback card from a name alone without a verified quote');
 const quoted=await execute([]);assert.equal(quoted[0].dk_line,255.5);assert.equal(quoted[0].projection,null);
 console.log('Saved player market is not repeated by the verified quoted starter-only fallback.');
})().catch(e=>{console.error(e);process.exit(1)});
