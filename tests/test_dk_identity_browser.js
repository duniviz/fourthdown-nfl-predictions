const assert = require('assert');
const fs = require('fs');
global.window = global;
global.fetch = async () => ({ok:true,json:async()=>JSON.parse(fs.readFileSync('assets/dk-markets.json'))});
require('../assets/dk-lines.js');
(async()=>{
 const contract=await FDDraftKings.ready;
 const now=Date.parse('2026-11-08T16:00:00Z');
 const kickoff='2026-11-08T18:00:00Z';
 const player={player:'Alex Smith',player_id:'one',team:'GB',opponent:'CHI',market_key:'player_rec_yds',kickoff_utc:kickoff};
 const quote={player:'Alex Smith Sr.',home_team:'Green Bay Packers',away_team:'Chicago Bears',market_key:'player_receiving_yards',commence_time:kickoff,last_update:'2026-11-08T15:00:00Z',line:43.5};
 assert.strictEqual(FDDraftKings.create(contract,[quote],now,[player]).find(player,kickoff).line,43.5);
 const rival={...player,player:'Alex Smith Jr.',player_id:'two',team:'CHI',opponent:'GB'};
 assert.strictEqual(FDDraftKings.create(contract,[quote],now,[player,rival]).find(player,kickoff),null);
 const milton={...player,player:'Joe Milton III',player_id:'milton',team:'PHI',opponent:'DAL',market_key:'player_pass_yds'};
 const miltonQuote={...quote,player:'Joe Milton III',home_team:'Dallas Cowboys',
   away_team:'Philadelphia Eagles',market_key:'player_pass_yds'};
 assert.strictEqual(FDDraftKings.create(contract,[miltonQuote],now,[milton]).find(milton,kickoff).line,43.5);
 const wrongSuffix={...miltonQuote,player:'Joe Milton Jr.'};
 assert.strictEqual(FDDraftKings.create(contract,[wrongSuffix],now,[milton]).find(milton,kickoff),null);
 const aliasPairs=[['Cam Skattebo','Cameron Skattebo'],['Chig Okonkwo','Chigoziem Okonkwo'],
  ['Jacory Croskey-Merritt','Jacory Merritt'],['KC Concepcion','Kevin Concepcion']];
 for(const [a,b] of aliasPairs){
   const p={...player,player:a},q={...quote,player:b};
   assert.equal(FDDraftKings.create(contract,[q],now,[p]).find(p,kickoff).line,43.5);
   assert.equal(FDDraftKings.create(contract,[q],now,[p]).find(p,'2026-11-08T17:00:00Z'),null);
   assert.equal(FDDraftKings.create(contract,[q],now,[p,{...rival,player:b}]).find(p,kickoff),null);
   assert.equal(FDDraftKings.create(contract,[q,{...q,player:a,line:44.5}],now,[p]).find(p,kickoff),null);
 }
 console.log('Verified alias, exact game, suffix and ambiguous identity checks');
})().catch(error=>{console.error(error);process.exitCode=1});
