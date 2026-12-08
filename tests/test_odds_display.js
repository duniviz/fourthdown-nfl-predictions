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
const execute=(basePlayers,gameStarters=[starter])=>vm.runInNewContext(helpers+setup+'\nrawPlayers;',
  {basePlayers,gameStarters,canon:x=>String(x||'').toUpperCase(),away:'DAL',home:'SEA'});
const deduped=execute([archive,{...archive,stat_key:'rushing_yards',dk_line:9.5}]);
assert.equal(deduped.length,2);
assert.equal(deduped.filter(row=>row.stat_key==='passing_yards').length,1);
assert.equal(deduped[0].dk_line,255.5);
assert.equal(deduped[0].projection,278.1);
assert.equal(deduped[0].starter_status,'confirmed_starter');
assert.equal(execute([{...archive,stat_key:'rushing_yards'}])[1].verified_starter_only,true);
assert.equal(execute([{...archive,team:'SEA'}])[1].verified_starter_only,true);
assert.equal(execute([])[0].dk_line,null);
console.log('Saved player market is not repeated by the starter-only fallback.');
