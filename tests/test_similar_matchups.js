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

test('optional context is fetched after the matchup opens, never in the critical path',()=>{
 const h=fs.readFileSync('index.html','utf8'),open=h.slice(h.indexOf('async function fdOpenMatchup(g)'),h.indexOf('async function fdHydrateSimilarMatchups'));
 assert.doesNotMatch(open,/nfl-similar-matchups\.json/);
 assert(open.indexOf("classList.add('open')")<open.indexOf('void fdHydrateSimilarMatchups'));
 assert.doesNotMatch(open,/await fdHydrateSimilarMatchups/);
});
test('delayed optional context hydrates only the original open card and tolerates failure',async()=>{
 const vm=require('node:vm');
 const h=fs.readFileSync('index.html','utf8'),source=h.slice(h.indexOf('async function fdHydrateSimilarMatchups'),h.indexOf('function fdCloseMatchup()'));
 const [pid,player]=Object.entries(r.players)[0],market=Object.keys(player.markets)[0];
 const row={player_id:pid,team:player.team,stat_key:market,projection:20};
 let resolve,warning=0;
 const sandbox={window:{FDSimilarMatchups:{...api,match:(report,p,g)=>api.match(report,p,g,now)}},fetch:()=>new Promise(r=>resolve=r),console:{warn:()=>warning++}};
 const hydrate=vm.runInNewContext(source+'\nfdHydrateSimilarMatchups',sandbox);
 const modal={classList:{contains:()=>true}};
 const html=()=>({isConnected:true,innerHTML:''});
 const slot=html(),prop={...html(),dataset:{fdSimilarPlayerIndex:'0'}};
 const args={modal,slot,propSlots:[prop],similarPlayerRows:[row],props:[row],p,g};
 const pending=hydrate(args);
 assert.equal(slot.innerHTML,'');assert.equal(prop.innerHTML,'');
 resolve({ok:true,json:async()=>report});await pending;
 assert.match(slot.innerHTML,/Similar matchups/);assert.match(prop.innerHTML,/Similar matchups/);
 // A different matchup replaces the original slot while the optional request is pending.
 const stale=html(),staleProp={...html(),dataset:{fdSimilarPlayerIndex:'0'}};
 const later=hydrate({...args,slot:stale,propSlots:[staleProp]});stale.isConnected=false;
 resolve({ok:true,json:async()=>report});await later;
 assert.equal(stale.innerHTML,'');assert.equal(staleProp.innerHTML,'');
 const closed=html(),closedModal={classList:{contains:()=>false}};
 const closedRequest=hydrate({...args,modal:closedModal,slot:closed});resolve({ok:true,json:async()=>report});await closedRequest;
 assert.equal(closed.innerHTML,'');
 sandbox.fetch=async()=>{throw Error('network unavailable')};
 const failed=html();await hydrate({...args,slot:failed});
 assert.equal(failed.innerHTML,'');assert.equal(warning,1);
});

test('compare prior actual scores to today’s total without grading past bets',()=>{
 const example=Object.values(r.teams)[0],total=45.5,over=example.examples.filter(e=>e.pf+e.pa>total).length;
 assert.ok(api.render(r,[],{total}).includes(over+'/'+example.games+'</b> above today’s 45.5 total'));
 assert.doesNotMatch(api.render(r,[],{total:null}),/above today’s/);
 assert.match(api.render(r,[],{total}),/not a historical bet record/);
});
test('game-day context is shown only if relevant and timestamped',()=>{
 const sample={...p,qb_starter_adjustments:{[p.home]:{status:'incoming_starter_insufficient_prior_games'}}};
 const wet={indoor:false,wind:18,temp:29,precip:70,rain:true};
 const feed={starters:[{game_id:p.game_id,team:p.home,position:'QB',status:'projected',depth_rank:1,player:'New QB',observed_at_utc:report.generated_at_utc}]};
 const h=api.keyContext(sample,g,wet,report.generated_at_utc,feed,now);
 assert.match(h,/18 mph wind/);assert.match(h,/70% chance of rain/);assert.match(h,/New QB \(projected\)/);
 assert.equal(api.keyContext(p,g,{indoor:true},report.generated_at_utc,{},now),'');
 assert.equal(api.keyContext(p,g,wet,g.date,{},now),'');
 assert.equal(api.keyContext(sample,{...g,state:'in'},wet,report.generated_at_utc,feed,now),'');
});
