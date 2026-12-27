"use strict";
const assert=require("node:assert/strict"),vm=require("node:vm"),fs=require("node:fs");
const preferences=fs.readFileSync("assets/fd-fan-preferences.js","utf8");
const cards=fs.readFileSync("assets/college-matchup.js","utf8");
let data={}; const localStorage={getItem:k=>data[k]??null,setItem:(k,v)=>data[k]=v};
function createContext(storage=localStorage){
 const elements={};
 function node(tag){return {tag,children:[],handlers:{},value:"",textContent:"",
  append(...items){this.children.push(...items);},replaceChildren(...items){this.children=items;},
  setAttribute(k,v){this[k]=v;},addEventListener(k,f){this.handlers[k]=f;}};}
 const document={createElement:node,getElementById:id=>elements[id]??=node()};
 const ctx=vm.createContext({localStorage:storage,document,Date,Intl});
 vm.runInContext(preferences+"\n"+cards,ctx);
 return {ctx,elements,document};
}
let {ctx,document}=createContext();
let nfl=ctx.fdFanPreferences.mount(document.createElement("div"),"nfl",()=>{});
nfl.setTeams(["GB","KC","KC"]);
let host=document.createElement("div"),college=ctx.fdFanPreferences.mount(host,"cf",()=>{});
college.setTeams(["Iowa","Iowa State","Tennessee"]);
let [label,add,filter]=host.children[0].children[1].children;
let select=label.children[0];select.value="Iowa";select.handlers.change();add.handlers.click();
filter.handlers.click();
assert.equal(college.matches("Iowa","Tennessee"),true);
assert.equal(college.matches("Iowa State","Tennessee"),false,"exact team identity");
assert.equal(nfl.matches("GB","KC"),true,"independent sport");
({ctx,document}=createContext());
host=document.createElement("div");college=ctx.fdFanPreferences.mount(host,"cf",()=>{});
assert.equal(college.isFiltered(),true);
assert.equal(college.matches("Tennessee","Iowa State"),false);
college.setTeams(["Iowa State","Tennessee"]); // saved team not currently playing
[label,add,filter]=host.children[0].children[1].children;
select=label.children[0];assert.ok(select.children.some(x=>x.value==="Iowa"));
select.value="Iowa";select.handlers.change();add.handlers.click();
assert.equal(college.isFiltered(),false,"removing last favorite resets filter");
const now=Date.parse("2099-12-11T18:00:00Z");
const g={id:"1",home:"Iowa",away:"Tennessee",home_conference:"Big Ten",away_conference:"SEC",kickoff:"2099-12-12T01:00:00Z",lines:{home_spread:-3}};
const other={...g,id:"2",home:"Duke",away:"Kansas",home_conference:"ACC",away_conference:"Big 12",kickoff:"2099-12-13T01:00:00Z"};
function open(){
 const v=createContext();let {ctx,document}=v;
 ctx.collegeMatchup.setupFilters([g,other],{prefix:"cf",target:"cards",now});
 return {v,get:n=>document.getElementById("cf-"+n),cards:document.getElementById("cards")};
}
let page=open();
page.get("conference").value="Big Ten";page.get("conference").handlers.change();
page.get("team-search").value="Iowa";page.get("team-search").handlers.input();
page.get("range-today").handlers.click();
page=open();
assert.equal(page.get("conference").value,"Big Ten");
assert.equal(page.get("team-search").value,"Iowa");
assert.equal(page.get("range-today").ariaPressed,"true");
assert.equal(page.cards.children.filter(e=>e.className?.split(" ").includes("college-matchup")).length,1);
assert.match(JSON.stringify(page.cards),/Tennessee at Iowa/);
page.get("filter-clear").handlers.click();
page=open();assert.equal(page.get("team-search").value,"");assert.equal(page.get("range-all").ariaPressed,"true");
assert.equal(page.cards.children.filter(e=>e.className?.split(" ").includes("college-matchup")).length,2);
// Old or malformed dates should never hide all current matchups after a return.
localStorage.setItem("fd-fan-v1:cf:filters",JSON.stringify({range:"custom",through:"2099-12-01",from:"2099-11-01"}));
page=open();assert.equal(page.get("range-all").ariaPressed,"true");
assert.equal(page.cards.children.filter(e=>e.className?.split(" ").includes("college-matchup")).length,2);
const usual=ctx.collegeMatchup.render(g,null), locked=ctx.collegeMatchup.render({...g,locked_at:"2099-12-11T23:00:00Z"},null);
assert.match(JSON.stringify(usual),/"textContent":"Upcoming"/);
assert.match(JSON.stringify(locked),/"textContent":"Locked"/);
assert.match(JSON.stringify(ctx.collegeMatchup.render({...g,locked_at:"2099-12-11T23:00:00Z",display_lines:{display_only:true}},null)),/"textContent":"Upcoming"/);
// Storage blocked or malformed cannot break a live board.
const broken=createContext({getItem(){throw Error("blocked")},setItem(){throw Error("blocked")}});
assert.deepEqual(Array.from(broken.ctx.fdFanPreferences.favorites("nfl")),[]);
assert.equal(broken.ctx.fdFanPreferences.write("nfl:only",true),false);
console.log("Fan preferences: favorites persist by sport, exact team names, reset and date recovery, locked-status safeguards, storage fallback.");
