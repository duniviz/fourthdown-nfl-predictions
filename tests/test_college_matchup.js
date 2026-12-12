"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
function node(tag){return {tag,children:[],open:false,textContent:"",append(...xs){this.children.push(...xs)},
  replaceChildren(...xs){this.children=xs;}};}
const ctx={document:{createElement:node}};
vm.createContext(ctx);
for(const name of ["college-sim","college-matchup"])vm.runInContext(fs.readFileSync("assets/"+name+".js","utf8"),ctx);
for(const sport of ["football","basketball"]){
  const html=fs.readFileSync("college-"+sport+".html","utf8");
  assert.ok(html.indexOf("assets/college-matchup.js")>0&&html.indexOf("assets/college-matchup.js")<html.indexOf("assets/college-"+sport+".js"));
  assert.ok(html.includes("assets/college-matchup.css"));
}
const many={winner:{away:4700,home:5300},spread:{away:5580,home:4420},total:{over:4800,under:5200},total_range:[31,65]};
const g={away:"Navy",home:"Army",kickoff:"2099-12-12T20:00:00Z",neutral:true,
  regular:{away_points:24.7,home_points:28.3,home_margin:3.6,total:53},
  ml:{away_points:28.9,home_points:24.3,home_margin:-4.6,total:53.2},
  lines:{home_spread:-3.5,total:52.5},advanced:{},picks:{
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
const content=texts(card.children[1]);
assert.ok(content.includes("No matching whole-number score"),"rounding must not switch spread pick");
assert.ok(content.includes("Rounded model average"));
assert.ok(!content.includes("Team stats that shape the projection"));
assert.ok(content.includes("Army -3.5")&&content.includes("Navy +3.5")&&content.includes("Over 52.5"));
assert.equal(content.filter(x=>x==="10,000 simulations").length,1);
assert.equal(content.filter(x=>x==="55.8%").length,2);
assert.equal(content.filter(x=>x==="31–65").length,2);
assert.equal(trees(card).filter(x=>x.tag==="details").length,1,"no extra tap needed for simulation stats");
const panel=card.children[1];
card.open=true;
ctx.collegeMatchup.updateScores(card,g,null);
assert.equal(card.open,true);
assert.equal(card.children[1],panel);
assert.ok(texts(ctx.collegeMatchup.render({...g,simulation:null},null)).includes("Simulation stats aren’t available for this matchup."));
console.log("Uniform cards: collapsed summary, inline paired simulations, preserved picks and truthful scores.");
