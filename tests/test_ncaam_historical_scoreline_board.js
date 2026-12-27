"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
function node(){return {children:[],value:"",textContent:"",append(...xs){this.children.push(...xs)},add(x){this.append(x)},replaceChildren(...xs){this.children=xs},addEventListener(){}};}
const names=["Iowa","Duke"];
const date="2099-03-20T01:00:00Z",observed="2099-03-18T15:00:00Z";
const dk={source:"DraftKings via ParlayAPI",event_id:"event-1",observed_at:observed,home_spread_updated_at:observed,total_updated_at:observed,home_spread:-7.5,total:145.5};
const base={id:"1",home:names[0],away:names[1],home_conference:"Big Ten",away_conference:"ACC",kickoff:date,neutral:true,
 regular:{home_margin:6.4,total:144.3,home_points:75.35,away_points:68.95},
 ml:{home_margin:-1.4,total:147.1,home_points:72.85,away_points:74.25},
 picks:{regular:{winner:"home",spread:"away",total:"under"},ml:{winner:"away",spread:"away",total:"over"}}};
const verified={...base,lines:dk};
const espn={...base,id:"2",home:"ESPN home",lines:{},display_lines:{...dk,display_only:true,observed_at:observed}};
const far={...base,id:"3",home:"No nearby score",lines:dk,
 regular:{home_margin:110,total:380,home_points:245,away_points:135},ml:{home_margin:-110,total:380,home_points:135,away_points:245}};
const stale={...verified,id:"4",home:"Stale quote",lines:{...dk,total_updated_at:"2099-03-18T10:00:00Z"}};
const feed={generated_at:observed,training_games:700,training:{first_season:1985,latest_season:2099},upcoming:[verified,espn,far,stale],odds_coverage:{espn_display_only:1}};
const counts=JSON.parse(fs.readFileSync("data/college-basketball-scoreline-counts.json","utf8"));
const html=fs.readFileSync("college-basketball.html","utf8");
assert.ok(html.indexOf("assets/fd-historical-scoreline.js")>=0&&html.indexOf("assets/fd-historical-scoreline.js")<html.indexOf("assets/college-basketball.js"));
function run(countsOK){
 const elements={};
 vm.runInNewContext(["assets/college-record.js","assets/fd-historical-scoreline.js","assets/college-matchup.js","assets/college-basketball.js"].map(p=>fs.readFileSync(p,"utf8")).join("\n"),{
  document:{createElement:node,getElementById:id=>elements[id]??=node()},location:{hostname:"localhost"},Date,Intl,
  Option:function Option(text,value){return {...node(),textContent:text,value}},
  fetch:async url=>url.includes("scoreline-counts")
   ?{ok:countsOK,status:404,json:()=>counts}
   :{ok:true,json:()=>feed}
 });
 return elements;
}
function examples(n){return [n,...n.children.flatMap(examples)].filter(v=>v.title==="Plausible historical score pattern");}
const proper=run(true), missing=run(false);
setImmediate(()=>{
 const [yes,notEspn,noMatch,staleQuote]=proper["ncaam-games"].children.filter(e=>e.className==="college-matchup");
 const out=examples(yes);
 assert.equal(out.length,2);
 const findAll=(n,fn)=>[...(fn(n)?[n]:[]),...(n.children||[]).flatMap(x=>findAll(x,fn))];
 const tiles=findAll(yes,n=>n.className?.startsWith("college-score "));
 for(const [i,e] of out.entries()){
  assert.equal(e.textContent,"Projected Score");
  const scores=findAll(tiles[i],n=>n.className==="college-score-team").map(n=>Number(n.children[1].textContent));
  assert.equal(scores.length,2);
  const [away,home]=scores,p=i?verified.ml:verified.regular;
  assert.equal(Math.sign(home-away),Math.sign(p.home_margin));
  assert.equal(Math.sign(home-away+dk.home_spread),Math.sign(p.home_margin+dk.home_spread));
  assert.equal(Math.sign(home+away-dk.total),Math.sign(p.total-dk.total));
  assert.ok(Math.abs(home+away-p.total)<=4);
  assert.ok(Math.abs(home-away-p.home_margin)<=4);
 }
 assert.equal(examples(notEspn).length,0);
 assert.equal(examples(noMatch).length,0);
 assert.equal(examples(staleQuote).length,0);
 assert.equal(examples(missing["ncaam-games"]).length,0);
 assert.equal(missing["ncaam-games"].children.filter(e=>e.className==="college-matchup").length,4);
 const displayed=JSON.stringify(yes);
 assert.ok(!displayed.includes("68.95")&&!displayed.includes("75.35"));
 assert.ok(displayed.includes("145.5"));
});
