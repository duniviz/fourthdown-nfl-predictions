"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
function node(){return {children:[], handlers:{}, value:"", textContent:"",
  append(...xs){this.children.push(...xs)},add(x){this.append(x);},
  replaceChildren(...xs){this.children=xs;},get options(){return this.children;},
  addEventListener(name,fn){this.handlers[name]=fn;}};}
function Option(text,value){return {...node(),textContent:text,value};}
const kickoff="2099-12-12T02:00:00Z"; // Dec 11 in Central Time.
const f={home_margin:3.5,total:45,home_points:24.25,away_points:20.75};
const game={id:"1",home:"Army",away:"Navy",home_conference:"American",away_conference:"American",kickoff,neutral:true,lines:{home_spread:0},
  regular:f,ml:f,picks:{regular:{winner:"home"},ml:{winner:"home"}}};
const other={...game,id:"2",home:"Duke",away:"Kansas",home_conference:"ACC",away_conference:"Big 12",kickoff:"2099-12-12T21:00:00Z"};
const final={...game,locked_at:"2099-12-12T01:30:00Z",final:{home:24,away:21},
  grades:{regular:{winner:"hit",spread:"unavailable",total:"unavailable"},ml:{winner:"hit",spread:"unavailable",total:"unavailable"}}};
const noLine={...other,id:"3",home:"Unlined University",lines:{observed_at:"metadata only"}};
const data={generated_at:kickoff,training_games:1000,training:{first_season:2001,latest_season:2099,latest_completed_kickoff:kickoff},upcoming:[game,other,noLine,{...game,id:"4",home:"Completed",kickoff:"2020-12-03T02:00:00Z",locked_at:"2020-12-03T01:30:00Z"}],results:[{...final,lines:{...final.lines,home_moneyline:-105,away_moneyline:-105}}]};
async function test(sport, id, target){
  const elements={}; const document={createElement:node,getElementById:key=>elements[key]??=node()};
  const requested=[];
  const seasonal=sport==="football" ? {...data, odds_coverage:{status:"missing_key",postseason_projections:1,espn_display_only:1},upcoming:[
    ...data.upcoming, {...game,id:"5",home:"Tennessee",away:"Iowa",home_conference:"SEC",away_conference:"Big Ten",
                      kickoff:"2099-12-19T21:00:00Z",lines:{},display_lines:{home_spread:-4,display_only:true,observed_at:"2099-12-06T20:00:00Z"},
                      postseason_label:"College Football Playoff First Round Game"}]} : data;
  vm.runInNewContext(fs.readFileSync("assets/college-matchup.js","utf8")+"\n"+fs.readFileSync("assets/college-"+sport+".js","utf8"),{
    document,location:{hostname:"duniviz.github.io"},Date:class extends Date{static now(){return Date.parse("2099-12-11T18:00:00Z");}},Intl,Option,
    fetch:async url=>{requested.push(url);return requested.length===1?{ok:false,status:502}:{ok:true,json:async()=>seasonal};}
  });
  await new Promise(resolve=>setImmediate(resolve));
  const rendered=()=>JSON.stringify(elements[target]);
  const conference=elements[id+"-conference"], start=elements[id+"-date-from"],end=elements[id+"-date-through"];
  assert.match(requested[0],/^https:\/\/raw\.githubusercontent\.com\//);
  assert.equal(requested[1],"data/college-"+sport+".json");
  const preset = mode=>elements[id+"-range-"+mode];
  assert.equal(preset("all").ariaPressed,"true");
  assert.ok(rendered().includes("Navy at Army"));
  if(sport==="football"){
    assert.ok(rendered().includes("Iowa at Tennessee"),"postseason slate still shows all dates by default");
    preset("next").handlers.click();
    assert.ok(!rendered().includes("Kansas at Duke"),"Next up is optional");
  }
  preset("all").handlers.click();
  assert.ok(rendered().includes("Kansas at Duke"));
  preset("today").handlers.click();
  assert.ok(rendered().includes("Navy at Army")&&!rendered().includes("Kansas at Duke"));
  preset("week").handlers.click();
  assert.ok(rendered().includes("Navy at Army")&&rendered().includes("Kansas at Duke"));
  assert.ok(!rendered().includes("Iowa at Tennessee"),"after seven Central dates");
  const search=elements[id+"-team-search"]; search.value="duke"; search.handlers.input();
  assert.ok(rendered().includes("Kansas at Duke")&&!rendered().includes("Navy at Army"));
  search.value=""; search.handlers.input();
  preset("all").handlers.click();
  assert.ok(!rendered().includes("Unlined University"),"games without actual DK lines are hidden");
  assert.ok(!rendered().includes("Completed"),"already started locks must not reappear");
  for(const name of ["coverage","trial","training-context","record","backtest","test"])
    assert.equal(elements[id+"-"+name],undefined,"public board never renders "+name);
  assert.ok(elements[id+"-status"].textContent.startsWith("Projections updated"));
  const html=fs.readFileSync("college-"+sport+".html","utf8");
  assert.doesNotMatch(html,/results\.html|college-record\.js|Feed details|Pregame DraftKings comparison|Historical test/);
  assert.ok(conference.options.some(o=>o.value==="American"));
  conference.value="Big 12";conference.handlers.change();
  assert.ok(rendered().includes("Kansas at Duke"),"away conference should match");
  assert.ok(!rendered().includes("Navy at Army"));
  conference.value=""; start.value=end.value="2099-12-11";start.handlers.change();
  assert.ok(rendered().includes("Navy at Army"),"UTC Dec 12 is Central Dec 11");
  assert.ok(!rendered().includes("Kansas at Duke"));
  conference.value="ACC";conference.handlers.change();
  assert.ok(rendered().includes("No games match those filters"));
  elements[id+"-filter-clear"].handlers.click();
  assert.ok(rendered().includes("Navy at Army")&&rendered().includes("Kansas at Duke"));
  if(sport==="football"){
    assert.ok(rendered().includes("Iowa at Tennessee"));
    assert.ok(rendered().includes("College Football Playoff First Round Game"));
    assert.ok(rendered().includes("DraftKings via ESPN, not used for grading"));
    assert.ok(!elements["cf-status"].textContent.includes("No verified DraftKings lines"));
    assert.equal(elements["cf-finals"],undefined,"past cards are not rendered");
  }
}
async function testBasketballOldFeed(){
  const elements={};const document={createElement:node,getElementById:key=>elements[key]??=node()};
  const old={...data,season:2099,upcoming:[{...game,home_conference:undefined,away_conference:undefined},
       {...other,home_conference:undefined,away_conference:undefined}]};
  const requests=[];
  const asset={season:2099,games:{
    "1":[game.kickoff,"Army","Navy","American","American"],
    "2":[other.kickoff,"Not Duke","Kansas","Invalid","Invalid"]
  }};
  vm.runInNewContext(fs.readFileSync("assets/college-matchup.js","utf8")+"\n"+fs.readFileSync("assets/college-basketball.js","utf8"),{
    document,location:{hostname:"localhost"},Date,Intl,Option,
    fetch:async url=>{requests.push(url);return {ok:true,json:async()=>url.endsWith("conferences.json")?asset:old};}
  });
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(requests[1],"data/college-basketball-conferences.json");
  assert.equal(elements["ncaam-conference"].disabled,false);
  assert.equal(elements["ncaam-conference"].options.some(o=>o.value==="Invalid"),false);
  elements["ncaam-conference"].value="American";
  elements["ncaam-conference"].handlers.change();
  assert.ok(JSON.stringify(elements["ncaam-games"]).includes("Navy at Army"));
  assert.ok(!JSON.stringify(elements["ncaam-games"]).includes("Kansas at Duke"));
}
async function testFootballFreshness(){
  const elements={};const document={createElement:node,getElementById:key=>elements[key]??=node()};
  const old={...data,generated_at:"2099-12-11T12:00:00Z"};
  const cfp={...game,id:"77",home:"Tennessee",away:"Iowa",kickoff:"2099-12-19T21:00:00Z",
    lines:{},display_lines:{source:"DraftKings via ESPN",display_only:true,home_spread:-4,observed_at:"2099-12-11T16:00:00Z"},
    postseason_label:"College Football Playoff First Round Game"};
  const fresh={...old,upcoming:[...old.upcoming,cfp]};
  for(const siteIsFresh of [true,false]){
    vm.runInNewContext(fs.readFileSync("assets/college-matchup.js","utf8")+"\n"+fs.readFileSync("assets/college-football.js","utf8"),{
      document,location:{hostname:"duniviz.github.io"},Date:class extends Date{static now(){return Date.parse("2099-12-11T18:00:00Z");}},Intl,Option,
      fetch:async url=>({ok:true,json:async()=>url.startsWith("https:")!==siteIsFresh?fresh:old})
    });
    await new Promise(resolve=>setImmediate(resolve));
    assert.ok(JSON.stringify(elements["cf-up"]).includes("Iowa at Tennessee"),"render the newer feed even if its projection timestamp is unchanged");
  }
}
(async()=>{await testFootballFreshness();await test("football","cf","cf-up");await test("basketball","ncaam","ncaam-games");await testBasketballOldFeed();
assert.ok(fs.readFileSync("index.html","utf8").includes('href="college-football.html">College Football</a>'));
console.log("Both NCAA boards pass conference, Central date, intersecting filters, clear and feed fallback checks");})()
.catch(err=>{console.error(err);process.exitCode=1;});
