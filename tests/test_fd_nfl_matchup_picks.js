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
