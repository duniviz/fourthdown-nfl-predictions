"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const js=name=>fs.readFileSync("assets/"+name+".js","utf8");
function node(tag=""){return {tag,children:[],handlers:{},value:"",textContent:"",
  append(...xs){this.children.push(...xs)},replaceChildren(...xs){this.children=xs;},
  get options(){return this.children;},addEventListener(name,fn){this.handlers[name]=fn;}};}
const kickoff="2099-12-12T21:00:00Z",checked="2099-12-12T20:30:00Z";
const line={source:"DraftKings via ParlayAPI",event_id:"draftkings-game",observed_at:checked,
  home_spread:-3.5,total:45.5,home_spread_updated_at:checked,total_updated_at:checked};
const sample={id:"1",home:"Home One",away:"Away One",home_conference:"SEC",away_conference:"Big Ten",
  kickoff,neutral:false,lines:line,regular:{home_margin:4.25,total:44.25,home_points:24.25,away_points:20},
  ml:{home_margin:-4.25,total:44.25,home_points:20,away_points:24.25},
  picks:{regular:{winner:"home",spread:"home",total:"under"},ml:{winner:"away",spread:"away",total:"under"}}};
const withFixture=(over)=>({...sample,...over});
const close={points:{17:3,20:20,24:20,25:1},pairs:[[17,24,1],[20,24,20],[20,25,1]]};
const family=fs.readFileSync("college-football.html","utf8");
assert.ok(family.indexOf('fd-historical-scoreline.js')<family.indexOf('college-football.js'),"helper is loaded before the board");
const historical=JSON.parse(fs.readFileSync("assets/fd-fbs-scoreline-counts.json","utf8"));
assert.equal(historical.firstSeason,2016);
assert.equal(historical.lastSeason,2025);
assert.equal(historical.pairs.reduce((sum,[,,n])=>sum+n,0),historical.games);
assert.equal(Object.values(historical.points).reduce((a,b)=>a+b),2*historical.games);
assert.ok(Object.values(historical.supplementGamesBySeason).slice(0,7).every(n=>n>=20));
async function render(games,counts=close){
  const store={},requested=[];
  const document={createElement:node,getElementById:key=>store[key]??=node()};
  const d={season:2099,generated_at:checked,training_games:400,upcoming:games};
  vm.runInNewContext(js("fd-historical-scoreline")+"\n"+js("college-record")+"\n"+js("college-matchup")+"\n"+js("college-football"),{
    document,Date,Intl,location:{hostname:"localhost"},
    fetch:async url=>{requested.push(url);return url.includes("scoreline")?
      {ok:counts!==null,json:async()=>counts}:{ok:true,json:async()=>d};}
  });
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(requested[1],"assets/fd-fbs-scoreline-counts.json");
  const cards=store["cf-up"].children.filter(e=>e.className==="college-matchup");
  assert.equal(cards.length,games.length);
  return cards;
}
const textOf=el=>[el.textContent,...el.children.flatMap(textOf)].filter(Boolean);
const kinds=el=>[el.title,...el.children.flatMap(kinds)].filter(Boolean);
(async()=>{
  const mismatch=withFixture({id:"2",picks:{regular:{...sample.picks.regular,spread:"away"},ml:sample.picks.ml}});
  const espn=withFixture({id:"3",display_lines:{...line,display_only:true,home_spread:12}});
  const stale=withFixture({id:"4",lines:{...line,total_updated_at:"2099-12-12T16:00:00Z"}});
  const unverified=withFixture({id:"5",lines:{...line,source:"Unverified"}});
  const push=withFixture({id:"6",lines:{...line,home_spread:-4.25},
    picks:{regular:{...sample.picks.regular,spread:null},ml:sample.picks.ml}});
  const [good,bad,display,staleCard,unverifiedCard,pushCard]=await render([sample,mismatch,espn,stale,unverified,push]);
  const tiles=card=>card.children[1].children.find(e=>e.className==="college-score-grid").children;
  const [regular,ml]=tiles(good);
  assert.deepEqual(textOf(regular),["Our projection","Projected Score","Away One","20","Home One","24"]);
  assert.deepEqual(textOf(ml),["ML projection","Projected Score","Away One","24","Home One","20"]);
  assert.ok(textOf(tiles(bad)[0]).includes("No whole-number score fits the forecast"),"inconsistent published pick does not get a plausible score");
  for(const card of [display,staleCard,unverifiedCard]){
    assert.equal(kinds(card).filter(x=>x==="Plausible historical score pattern").length,0);
  }
  assert.ok(textOf(tiles(pushCard)[0]).includes("No whole-number score fits the forecast"),"no integer exact-push candidate does not round silently");
  const [down]=await render([sample],null);
  assert.equal(kinds(down).filter(x=>x==="Rounded model average").length,2,"history being down does not stop the model card");
  console.log("FBS examples honor winner/verified sides, and fall back without fabricating a score.");
})().catch(e=>{console.error(e);process.exitCode=1;});
