const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const api=require('../assets/fd-similar-matchups.js');
const report=JSON.parse(fs.readFileSync('data/nfl-similar-matchups.json','utf8'));
const [id,r]=Object.entries(report.games).find(([id,r])=>Object.keys(r.teams).length&&Object.keys(r.players).length&&Date.parse(r.kickoff_utc)>Date.parse(report.generated_at_utc));
const now=Date.parse(report.generated_at_utc);
const p={game_id:id,home:r.home,away:r.away,week:r.week,season:report.season,kickoff_utc:r.kickoff_utc};
const g={state:'pre',date:r.kickoff_utc,home:{abbr:r.home},away:{abbr:r.away}};
test('match only exact upcoming slate and current historical context',()=>{
 assert.equal(api.match(report,p,g,now),r);
 assert.equal(api.match(report,p,{...g,state:'post'},now),null);
 assert.equal(api.match(report,{...p,week:p.week-1},g,now),null);
 assert.equal(api.match(report,{...p,away:'OTHER'},g,now),null);
 assert.equal(api.match(report,p,{...g,date:new Date(Date.parse(g.date)+3600000).toISOString()},now),null);
 assert.equal(api.match(report,p,g,Date.parse(g.date)),null);
 assert.equal(api.match({...report,generated_at_utc:new Date(now-5*86400000).toISOString()},p,g,now),null);
});
test('matching player ID, team and exact market, sample counts, escaped HTML',()=>{
 const [pid,player]=Object.entries(r.players)[0],market=Object.keys(player.markets)[0];
 const row={player_id:pid,team:player.team,stat_key:market,projection:20};
 const out=api.renderPlayer(r,row);
 assert.match(out,/Similar matchups/);
 assert.match(out,/games/);
 assert.equal(api.renderPlayer(r,{...row,player_id:'missing'}),'');
 assert.equal(api.renderPlayer(r,{...row,team:'WRONG'}),'');
 const copied=structuredClone(r);copied.players[pid].name='<script>bad</script>';
 const candidateMarket=Object.keys(player.markets).find(k=>k.endsWith('_yards'));
 if(candidateMarket)assert.doesNotMatch(api.render(copied,[{...row,stat_key:candidateMarket}]),/<script>/);
 assert.match(api.render(r,[row]),/Prior completed games only/);
});
test('data contains only earlier-week comparisons and bounded samples',()=>{
 for(const g of Object.values(report.games)){
  for(const t of Object.values(g.teams)){assert(t.games>=3&&t.games<=5);assert(t.examples.every(e=>e.week<g.week));}
  for(const p of Object.values(g.players))for(const m of Object.values(p.markets))for(const k of ['similar_defenses','similar_players']){
   if(m[k]){assert(m[k].games>=3&&m[k].games<=5);assert(m[k].examples.every(e=>e.week<g.week));}
  }
 }
});
test('index loads renderer and inserts context into the matchup and player analysis',()=>{
 const h=fs.readFileSync('index.html','utf8');
 assert.match(h,/assets\/fd-similar-matchups.js/);
 assert.match(h,/FDSimilarMatchups\?\.render\(similarContext/);
 assert.match(h,/FDSimilarMatchups\?\.renderPlayer\(similarContext,x\)/);
});
