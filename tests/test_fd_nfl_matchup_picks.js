'use strict';
const assert=require('node:assert/strict');
const card=require('../assets/fd-nfl-matchup-picks');
const forecast={home:'CIN',away:'KC',projected_home_score:22.9,projected_away_score:24.9,projected_margin_home:-1.98,projected_total:47.77,kickoff_utc:'2026-12-13T18:00:00Z'};
const lines={home_spread:.5,total:47.5,captured_at_utc:'2026-12-13T17:30:00Z'};
const ml={game_margin_home:{candidate:-.1},game_total:{candidate:47.3}};
const snapshot=JSON.stringify({forecast,lines,ml});
const base=card.build(forecast,lines,ml);
assert.deepEqual(base.regular.map(x=>x.text),['KC','KC -0.5','Over 47.5']);
assert.deepEqual(base.ml.map(x=>x.text),['KC','CIN +0.5','Under 47.5']);
assert.equal(base.regularScore,'KC 26 · CIN 23');
assert.equal(JSON.stringify({forecast,lines,ml}),snapshot);
const unavailable=card.build(forecast,null,{game_total:{candidate:47.3}});
assert.deepEqual(unavailable.regular.map(x=>x.text),['KC','Unavailable','Unavailable']);
assert.deepEqual(unavailable.ml.map(x=>x.text),['Unavailable','Unavailable','Unavailable']);
const partial=card.build(forecast,lines,{game_total:{candidate:47.3}});
assert.equal(partial.mlScore,null);
assert.equal(partial.ml[2].text,'Under 47.5');
assert.equal(partial.ml[1].text,'Unavailable');
const noEdge=card.build({...forecast,projected_margin_home:-.5,projected_total:47.5},lines,{game_margin_home:{candidate:0},game_total:{candidate:47.5}});
assert.equal(noEdge.regular[1].text,'No lean');
assert.equal(noEdge.regular[2].text,'No lean');
assert.equal(noEdge.ml[0].text,'No lean');
const rendered=card.render(forecast,lines,ml);
assert.match(rendered,/<th scope="col" class="fd-matchup-picks-regular">Our model/);
assert.match(rendered,/data-market="winner"/);
assert.match(rendered,/Under 47\.5/);
assert.doesNotMatch(card.render({...forecast,away:'<bad>'},lines,ml),/<bad>/);
const sim={draws:10000,line:{home_spread:.5,total:47.5},models:{regular:{
  spread:{home:5250,away:4750},total:{over:6000,under:4000}},ml:{spread:{home:5620,away:4380}}}};
const odds={...lines,home_spread_verified_at:'2026-12-13T17:35:00Z',home_spread_price:-105,away_spread_price:-115};
const compared=card.render(forecast,odds,ml,sim,Date.parse('2026-12-13T17:45:00Z'));
assert.match(compared,/DK checked.*10m old/);
assert.match(compared,/KC -0\.5<\/strong>.*\(-115\)/);
assert.match(compared,/CIN \+0\.5<\/strong>.*\(-105\)/);
assert.match(compared,/Simulated chance: 47\.5%.*Simulation favors the other side/);
assert.equal((compared.match(/Simulation favors the other side/g)||[]).length,1);
assert.doesNotMatch(card.render(forecast,odds,ml,{...sim,line:{...sim.line,home_spread:-2.5}}),/Simulated chance: 47\.5%/);
const picks=require('../assets/fd-game-top-picks');
const standouts=picks.render({projection:forecast,gameLine:lines,
 gameSimulation:{home_win_pct:47,away_win_pct:52,dk_home_spread:.5,home_cover_pct:40,away_cover_pct:60,dk_total:47.5,over_cover_pct:51,under_cover_pct:49}});
assert.doesNotMatch(standouts,/to win|Over 47\.5/);
assert.match(standouts,/KC -0\.5/);
const examples=require('../assets/fd-nfl-plausible-score');
const history=require('../assets/fd-nfl-scoreline-counts');
assert.equal(history.games,2639);
const actualCincyLines={home_spread:2.5,total:48.5};
assert.equal(card.build(forecast,actualCincyLines,ml).regularScore,'KC 24 · CIN 23');
assert.deepEqual(card.build(forecast,actualCincyLines,ml).regular.map(x=>x.text),['KC','CIN +2.5','Under 48.5']);
assert.equal(examples.choose({margin:0,total:40.5,line:40.5}),null);
assert.equal(examples.choose({margin:null,total:40}),null);
const observed=new Set(history.pairs.map(([a,b])=>a+'-'+b));
let exercised=0;
for(let margin=-21; margin<=21; margin+=1.75) {
  for(let total=34; total<=59; total+=2.75) {
    for(const spread of [null,-3.5,2.5,7]) {
      const line=total+.37;
      const ex=examples.choose({margin,total,spread,line});
      if(!ex)continue;
      exercised++;
      assert.ok(observed.has(Math.min(ex.home,ex.away)+'-'+Math.max(ex.home,ex.away)));
      assert.equal(Math.sign(ex.home-ex.away),Math.sign(margin));
      assert.equal(Math.sign(ex.home+ex.away-line),Math.sign(total-line));
      if(spread!==null)assert.equal(Math.sign(ex.home-ex.away+spread),Math.sign(margin+spread));
      assert.ok(Math.abs(ex.home+ex.away-total)<=3.5);
    }
  }
}
assert.ok(exercised>750);
console.log('NFL matchup picks: all three markets, partial ML, missing quotes, precision, whole scores, and escape checks passed');

const winEstimated={...sim,models:{...sim.models,regular:{...sim.models.regular,winner:{home:5400,away:4300,push:300},winner_estimate:{method:"nfl-ot-winner-v1",home:.55,away:.446,tie:.004}}}};
assert.match(card.render(forecast,odds,ml,winEstimated),/Win estimate \(OT adjusted\):/);
assert.match(card.render(forecast,odds,ml,winEstimated),/Simulated chance: 47\.5%/);
