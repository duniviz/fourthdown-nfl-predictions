"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
function node(){return {children:[],value:"",textContent:"",append(...xs){this.children.push(...xs)},add(x){this.append(x)},replaceChildren(...xs){this.children=xs},addEventListener(){}};}
const elements={};
const date="2099-03-20T01:00:00Z", observed="2099-03-18T15:00:00Z";
const g={id:"1",home:"Iowa",away:"Duke",home_conference:"Big Ten",away_conference:"ACC",kickoff:date,neutral:true,lines:{},postseason_label:"NCAA Men’s Basketball Championship",display_lines:{home_spread:4.5,total:140,display_only:true,observed_at:observed},
  regular:{home_margin:-1,total:138,home_points:68.5,away_points:69.5},ml:{home_margin:2,total:142,home_points:72,away_points:70},picks:{regular:{spread:"home"},ml:{spread:"home"}}};
const d={generated_at:observed,training_games:700,training:{first_season:1985,latest_season:2099},upcoming:[g,{...g,id:"2",home:"No odds",display_lines:null}],odds_coverage:{espn_display_only:1,postseason_projections:2}};
vm.runInNewContext(["assets/college-record.js","assets/college-matchup.js","assets/college-basketball.js"].map(p=>fs.readFileSync(p,"utf8")).join("\n"),{
  document:{createElement:node,getElementById:id=>elements[id]??=node()},location:{hostname:"localhost"},Date,Intl,
  Option:function Option(text,value){return {...node(),textContent:text,value}},
  fetch:async()=>({ok:true,json:()=>d})
});
setImmediate(()=>{
  const out=JSON.stringify(elements["ncaam-games"]);
  assert.ok(out.includes("Duke at Iowa"));
  assert.ok(out.includes("NCAA Men’s Basketball Championship"));
  assert.ok(out.includes("DraftKings via ESPN, not used for grading"));
  assert.ok(!out.includes("No odds"));
  assert.match(elements["ncaam-coverage"].textContent,/1 upcoming.*2 postseason/);
});
