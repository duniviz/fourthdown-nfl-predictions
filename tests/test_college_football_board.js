"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const node=()=>({children:[],append(...xs){this.children.push(...xs)},replaceChildren(...xs){this.children=xs;}});
const elements={};
const document={createElement:node,getElementById:id=>elements[id]??=node()};
const kickoff="2099-12-12T20:00:00Z";
const f={home_margin:3.5,total:45,home_points:24.25,away_points:20.75};
const game={id:"1",home:"Army",away:"Navy",kickoff,neutral:true,lines:{},
  regular:f,ml:f,picks:{regular:{winner:"home"},ml:{winner:"home"}}};
const final={...game,locked_at:"2099-12-12T19:30:00Z",final:{home:24,away:21},
  grades:{regular:{winner:"hit",spread:"unavailable",total:"unavailable"},
    ml:{winner:"hit",spread:"unavailable",total:"unavailable"}}};
const data={generated_at:kickoff,training_games:1000,upcoming:[game],results:[final]};
const requested=[];
vm.runInNewContext(fs.readFileSync("assets/college-football.js","utf8"),{
  document,location:{hostname:"duniviz.github.io"},Date,Intl,
  fetch:async url=>{requested.push(url);return requested.length===1?{ok:false,status:502}:{ok:true,json:async()=>data};}
});
setImmediate(()=>{
  assert.match(requested[0],/^https:\/\/raw\.githubusercontent\.com\//);
  assert.equal(requested[1],"data/college-football.json");
  const rendered=JSON.stringify(elements);
  for(const label of ["Navy at Army","Regular","ML","No verified DraftKings lines","1/1","No line"])
    assert.ok(rendered.includes(label),label);
  assert.ok(fs.readFileSync("index.html","utf8").includes('href="college-football.html">College Football</a>'));
  console.log("College board render, grade labels, missing odds and feed fallback passed");
});
