"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
function node(tag){return {tag,children:[],handlers:{},open:false,textContent:"",
  append(...xs){for(const x of xs){x.parent=this;this.children.push(x);}},
  replaceChildren(...xs){this.children=[];this.append(...xs);},
  setAttribute(key,value){this[key]=value;},
  addEventListener(name,fn){this.handlers[name]=fn;},
  remove(){this.parent.children=this.parent.children.filter(x=>x!==this);}};}
const ctx={document:{createElement:node}};
vm.createContext(ctx);
for(const name of ["college-sim","fd-college-logo-index","college-matchup"])vm.runInContext(fs.readFileSync("assets/"+name+".js","utf8"),ctx);
for(const sport of ["football","basketball"]){
  const html=fs.readFileSync("college-"+sport+".html","utf8");
  assert.ok(html.indexOf("assets/college-matchup.js")>0&&html.indexOf("assets/college-matchup.js")<html.indexOf("assets/college-"+sport+".js"));
  assert.ok(html.includes("assets/college-matchup.css"));
  assert.ok(html.indexOf("assets/fd-college-logo-index.js")>0&&html.indexOf("assets/fd-college-logo-index.js")<html.indexOf("assets/college-matchup.js"));
}
const many={winner:{away:4700,home:5300},spread:{away:5580,home:4420},total:{over:4800,under:5200},total_range:[31,65]};
const g={away:"Navy",home:"Army",kickoff:"2099-12-12T20:00:00Z",neutral:true,
  regular:{away_points:24.7,home_points:28.3,home_margin:3.6,total:53},
  ml:{away_points:28.9,home_points:24.3,home_margin:-4.6,total:53.2},
  lines:{home_spread:-3.5,total:52.5,home_moneyline:-150,away_moneyline:130,home_spread_price:-106,
    over_price:-105,under_price:-115,home_spread_updated_at:"2026-10-03T18:00:00Z",observed_at:"2026-10-03T19:00:00Z"},
  advanced:{},picks:{
    regular:{winner:"home",spread:"home",total:"over"},
    ml:{winner:"away",spread:"away",total:"over"}},
  simulation:{draws:10000,line:{home_spread:-3.5,total:52.5},models:{regular:many,ml:many}}};
const card=ctx.collegeMatchup.render(g,null);
const trees=n=>[n,...n.children.flatMap(trees)];
const texts=n=>trees(n).map(x=>x.textContent).filter(Boolean);
assert.equal(card.tag,"details");
assert.equal(card.open,false);
assert.equal(card.children[0].tag,"summary");
assert.ok(texts(card.children[0]).includes("Navy at Army"));
const images=trees(card.children[0]).filter(x=>x.tag==="img");
assert.equal(images.length,2);
assert.match(images[0].src,/500-dark\/2426\.png&/);
assert.match(images[1].src,/500-dark\/349\.png&/);
assert.equal(images[0].alt,"");
assert.equal(images[0].parent["aria-hidden"],"true");
images[0].handlers.error();
images[1].handlers.error();
assert.equal(trees(card.children[0]).some(x=>x.className==="college-matchup-logos"),false);
assert.ok(texts(card.children[0]).includes("Navy at Army"));
const unknown=ctx.collegeMatchup.render({...g,away:"TBD",home:"constructor"},null);
assert.equal(trees(unknown.children[0]).filter(x=>x.tag==="img").length,0);
assert.notEqual(ctx.FDCollegeLogoIds.Miami,ctx.FDCollegeLogoIds["Miami (OH)"]);
const content=texts(card.children[1]);
assert.ok(content.includes("No whole-number score fits the forecast"),"rounding must not switch spread pick");
assert.ok(content.includes("Projected Score"));
assert.ok(!content.includes("Team stats that shape the projection"));
assert.ok(content.includes("Army -3.5")&&content.includes("Navy +3.5")&&content.includes("Over 52.5"));
assert.ok(content.includes("Army -3.5 (-106)")&&content.includes("Over 52.5 (-105)")&&content.includes("Under 52.5 (-115)"));
assert.ok(content.includes("Navy +130")&&content.includes("Army -150"));
assert.ok(content.some(x=>x.startsWith("DK quote Sat, Oct 3, 1:00 PM CDT")));
assert.ok(content.some(x=>x.startsWith("DK checked Sat, Oct 3, 2:00 PM CDT")));
assert.ok(content.includes("44.2% simulated chance")&&content.includes("Simulation leans Navy +3.5 55.8%"));
const changed=ctx.collegeMatchup.render({...g,lines:{...g.lines,home_spread:-4.5}},null);
assert.ok(!texts(changed).some(x=>/simulated chance/.test(x)&&x.startsWith("44.2%")),"do not attach sim to a different DK line");
assert.equal(content.filter(x=>x==="See all 10,000 simulation results").length,1);
assert.equal(content.filter(x=>x==="55.8%").length,2);
assert.equal(content.filter(x=>x==="31–65").length,0,"wide range remains stored but is not shown");
assert.equal(trees(card).filter(x=>x.tag==="details").length,2,"full simulation stats are optional");
assert.ok(texts(card.children[0]).includes("ML 29–24"));
const missingMarket=ctx.collegeMatchup.render({...g,lines:{total:52.5,observed_at:g.lines.observed_at},
  regular:{...g.regular,home_margin:.4}, picks:{...g.picks,regular:{winner:"home",total:"over"}}},null);
const missingText=texts(missingMarket);
assert.ok(missingText.includes("Too close to call")&&missingText.includes("Forecast: Army"));
assert.ok(missingText.includes("No moneyline posted")&&missingText.includes("No line posted"));
assert.ok(missingText.includes("Navy by 4.6"),"market absence does not hide the model margin");
const sameTime=ctx.collegeMatchup.render({...g,lines:{...g.lines,home_spread_updated_at:undefined}},null);
assert.equal(trees(sameTime).filter(n=>n.className?.split(" ").includes("college-quote-time")).length,1);
const panel=card.children[1];
card.open=true;
ctx.collegeMatchup.updateScores(card,g,null);
assert.equal(card.open,true);
assert.equal(card.children[1],panel);
assert.ok(texts(ctx.collegeMatchup.render({...g,simulation:null},null)).includes("Simulation results aren’t available for this matchup."));
console.log("Uniform cards: collapsed summary, compact simulations, preserved picks and truthful scores.");

const displaysOnly={
  ...g,home:"Tennessee",away:"Iowa",kickoff:"2026-12-19T17:00:00Z",lines:{},simulation:null,
  display_lines:{source:"DraftKings via ESPN",display_only:true,home_spread:-4,total:36.5,observed_at:"2026-12-14T14:11:55Z"},
  regular:{home_margin:2.4,total:44,home_points:23.2,away_points:20.8},
  ml:{home_margin:3.94,total:37.85,home_points:20.895,away_points:16.955},
  picks:{regular:{winner:"home",spread:"away",total:"over"},ml:{winner:"home",spread:"away",total:"over"}}
};
const hist=require("../assets/fd-historical-scoreline.js").makeSelector(
  require("../assets/fd-fbs-scoreline-counts.json"),{maxTotalGap:5,maxMarginGap:5,totalScale:3.5,marginScale:2.6});
const mlTile=card=>trees(card).find(x=>x.className==="college-score college-score-ml");
const example=ctx.collegeMatchup.render(displaysOnly,hist);
const items=texts(mlTile(example));
assert.ok(items.includes("Projected Score"),"ESPN rounding conflict should allow a labeled example");
const awayPoints=Number(items[items.indexOf("Iowa")+1]),homePoints=Number(items[items.indexOf("Tennessee")+1]);
assert.ok(homePoints>awayPoints&&homePoints-awayPoints<4&&homePoints+awayPoints>36.5);
assert.ok(texts(example).includes("DraftKings via ESPN, not used for grading."));
assert.ok(texts(example).includes("Projected Score"),"preserve compatible original display");
for(const variant of [
  {...displaysOnly,display_lines:{...displaysOnly.display_lines,observed_at:displaysOnly.kickoff}},
  {...displaysOnly,display_lines:{...displaysOnly.display_lines,source:"unknown"}}
])assert.ok(texts(mlTile(ctx.collegeMatchup.render(variant,hist))).includes("No whole-number score fits the forecast"));
assert.ok(texts(mlTile(ctx.collegeMatchup.render(displaysOnly,{choose:()=>({home:21,away:17})}))).includes("No whole-number score fits the forecast"));
console.log("Iowa–Tennessee ESPN example preserves all picks: Tennessee "+homePoints+"–"+awayPoints);

const closeMarket={...g,simulation:{...g.simulation,models:{
 regular:{...g.simulation.models.regular,spread:{home:4970,away:5030,push:0},total:{over:4500,under:4600,push:900}},
 ml:{...g.simulation.models.ml,spread:{home:4700,away:4800,push:500},total:{over:2500,under:6500,push:1000}}
}}};
const closeCard=ctx.collegeMatchup.render(closeMarket,null), closeTexts=texts(closeCard);
assert.ok(closeTexts.filter(t=>t==="Too close to call").length>=3);
assert.ok(closeTexts.includes("49.7% simulated chance")&&closeTexts.includes("Model leans Army -3.5"));
assert.ok(closeTexts.includes("Simulation leans Navy +3.5 50.3%"));
const absentWinner=ctx.collegeMatchup.render({...g,lines:{total:52.5},picks:{regular:{total:"over"},ml:{total:"over"}}},null);
assert.ok(texts(absentWinner).includes("Forecast: Army")&&texts(absentWinner).includes("Forecast: Navy"));

const closeWinner=ctx.collegeMatchup.render({...g,simulation:{...g.simulation,models:{
 ...g.simulation.models,ml:{...g.simulation.models.ml,winner:{home:5030,away:4970,push:0}}
}}},null);
assert.ok(texts(closeWinner.children[0]).some(x=>x==="ML 29–24 · Too close to call"));

// At kickoff the board uses the same ESPN game ID and kickoff, never a new odds quote.
{
const now=Date.parse("2026-12-30T19:18:00Z"),kickoff="2026-12-30T16:30Z";
const saved={...g,id:"401874427",home:"Auburn",away:"Louisville",kickoff,lines:{home_spread:-7.5}};
const inProgress={id:saved.id,date:kickoff,state:"in",status:"14:49 - 4th",away:{name:"Louisville",score:"17"},home:{name:"Auburn",score:"51"}};
const only={...inProgress,id:"401999999",away:{name:"Other Away",score:"9"},home:{name:"Other Home",score:"12"}};
const board=ctx.collegeMatchup.selectBoardGames([saved],"2026-12-29T16:00Z",{games:[inProgress,only]},now);
assert.equal(board.length,2);
const liveCard=ctx.collegeMatchup.render(board[0],null);
assert.ok(texts(liveCard).includes("Live · 14:49 - 4th"));
assert.ok(texts(liveCard).includes("Louisville 17")&&texts(liveCard).includes("Auburn 51"));
assert.ok(texts(liveCard).includes("Pregame Score Prediction"));
assert.ok(texts(liveCard).includes("Saved pregame projections"));
assert.ok(texts(ctx.collegeMatchup.render(board[1],null)).some(t=>t.includes("No saved pregame projection")));
assert.equal(ctx.collegeMatchup.selectBoardGames([saved],"2026-12-30T17:00Z",{games:[inProgress]},now)[0].score_only,true,"never show postkickoff forecast as pregame");
assert.equal(ctx.collegeMatchup.selectBoardGames([saved],"2026-12-29T16:00Z",{games:[{...inProgress,state:"post"}]},now).length,0);
assert.ok(texts(ctx.collegeMatchup.render(ctx.collegeMatchup.selectBoardGames([saved],"2026-12-29T16:00Z",{games:[inProgress],stale:true},now)[0],null)).includes("Last known · 14:49 - 4th"));
assert.ok(texts(ctx.collegeMatchup.render(ctx.collegeMatchup.selectBoardGames([saved],"2026-12-29T16:00Z",null,now)[0],null)).includes("Awaiting score"));
}
console.log("Live college cards preserve pregame forecasts and separate actual scores; no DK line is invented.");

// Learned ML decisions for NCAAM must not replace the underlying score, spread,
// or 10k draw data. A mismatched quote or another sport uses the original UI.
{
  const learnedGame={
    ...g,home:"Army",away:"Navy",
    lines:{...g.lines,source:"DraftKings via ParlayAPI",event_id:"valid-event",
      moneyline_updated_at:"2026-10-03T18:30:00Z",total_updated_at:"2026-10-03T18:45:00Z"},
    ml_learned:{
      winner:{market:"winner",pick:"home",probability:.637,week:"2026-10-03",
        quote:{event_id:"valid-event",values:[-150,130],observed:"2026-10-03T19:00:00Z",quoted:"2026-10-03T18:30:00Z"}},
      total:{market:"total",pick:"under",probability:.581,week:"2026-10-03",
        quote:{event_id:"valid-event",values:[52.5],observed:"2026-10-03T19:00:00Z",quoted:"2026-10-03T18:45:00Z"}}
    }
  };
  const render=(game,sport="NCAAM")=>ctx.collegeMatchup.render(game,null,null,sport);
  const cell=(card,row,model=3)=>trees(card).find(n=>n.className==="college-matchup-picks").children[1].children[row].children[model];
  const live=render(learnedGame),baseline=render({...learnedGame,ml_learned:undefined});
  assert.deepEqual(texts(cell(live,0)),["Army","Learned ML chance 63.7%","Score simulation: Navy 47.0%","Simulation leans Army 53.0%"]);
  assert.deepEqual(texts(cell(live,2)),["Under 52.5","Learned ML chance 58.1%","Score simulation: Over 52.5 48.0%","Simulation leans Under 52.5 52.0%"]);
  assert.deepEqual(texts(cell(live,1)),texts(cell(baseline,1)));
  assert.deepEqual(texts(cell(live,0,2)),texts(cell(baseline,0,2)));
  assert.deepEqual(texts(mlTile(live)),texts(mlTile(baseline)));
  assert.ok(texts(live).includes("Learned ML chances come from a separate model trained on previous games. Score simulations are separate and may favor a different side."));
  assert.ok(!texts(render(learnedGame,"NCAAF")).some(t=>t.startsWith("Learned ML chance")));
  for(const lines of [
    {...learnedGame.lines,event_id:"other-event"},
    {...learnedGame.lines,source:"DraftKings via ESPN"},
    {...learnedGame.lines,display_only:true},
    {...learnedGame.lines,observed_at:learnedGame.kickoff},
    {...learnedGame.lines,moneyline_updated_at:"2026-10-02T12:00:00Z",total_updated_at:"2026-10-02T12:00:00Z"},
  ])assert.ok(!texts(render({...learnedGame,lines})).some(t=>t.startsWith("Learned ML chance")));
  assert.ok(!texts(render({...learnedGame,display_lines:{...learnedGame.lines,display_only:true}})).some(t=>t.startsWith("Learned ML chance")));
  for(const changes of [{values:[-145,130]},{values:[-150]},{quoted:"2026-10-03T18:25:00Z"}]){
    const x=render({...learnedGame,ml_learned:{...learnedGame.ml_learned,
      winner:{...learnedGame.ml_learned.winner,quote:{...learnedGame.ml_learned.winner.quote,...changes}}}});
    assert.deepEqual(texts(cell(x,0)),texts(cell(baseline,0)));
    assert.ok(texts(cell(x,2)).includes("Learned ML chance 58.1%"));
  }
  for(const changes of [{probability:NaN},{probability:1.01},{probability:"0.8"},{pick:"home"},{market:"spread"},{quote:{event_id:"valid-event",values:[54.5]}}]){
    const x=render({...learnedGame,ml_learned:{...learnedGame.ml_learned,total:{...learnedGame.ml_learned.total,...changes}}});
    assert.deepEqual(texts(cell(x,2)),texts(cell(baseline,2)));
  }
  const noSim=render({...learnedGame,simulation:null});
  assert.ok(texts(cell(noSim,0)).includes("Score model leans Navy"));
  assert.ok(texts(cell(noSim,0)).includes("Learned ML chance 63.7%"));
}
console.log("Learned basketball winner/total picks require exact verified pregame lines; scores, spreads, and football remain separate.");
