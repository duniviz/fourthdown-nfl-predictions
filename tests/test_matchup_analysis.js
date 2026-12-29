"use strict";
const assert=require("node:assert/strict");
const a=require("../assets/fd-matchup-analysis.js");
const fixture={home:"DAL",away:"JAX",kickoff_utc:"2026-12-28T01:20:00Z",analysis:{
 home:{team:"DAL",offense_rank:4,defense_rank:32,recent_form:{games:5,wins:1,avg_points_for:32.4,avg_points_against:36.2}},
 away:{team:"JAX",offense_rank:18,defense_rank:1,recent_form:{games:5,wins:3,avg_points_for:21.4,avg_points_against:17.8}},
 matchup_metrics:[{label:"EPA / rush",away_offense:{rank:12,value:.02},home_defense:{rank:32,value:.06},home_offense:{rank:4,value:.07},away_defense:{rank:1,value:-.11}}, {label:"EPA / pass",away_offense:{rank:10,value:.1},home_defense:{rank:31,value:.18},home_offense:{rank:4,value:.15},away_defense:{rank:1,value:-.12}}, {label:"Points / game",away_offense:{value:26.86},home_defense:{value:29.79},home_offense:{value:29.14},away_defense:{value:16.64}},
 {label:"Red-zone TD rate",home_offense:{rank:2,value:74.5},away_defense:{rank:4,value:46.9}}]}};
const facts=a.nflFacts(fixture),html=a.analysisHtml(facts);
for(const phrase of ["Matchup Analysis","Jaguars won 3 of the last 5","Cowboys won 1 of the last 5","21.4 points a game","36.2 points per game","Jaguars&#39; running game opportunity","Jaguars&#39; passing game opportunity","scoring value per play","74.5%"]){assert.ok(html.includes(phrase),phrase);}
assert.ok(html.includes("not a promise or an explanation of every model weight"));
const sim={draws:10000,models:{regular:{winner:{away:5111,home:4593,push:296}},ml:{winner:{away:5905,home:3817,push:278}}}};
const band=a.scoreBand(fixture,{regular:{away:24,home:23},ml:{away:24,home:20}},sim,{totals:{regular:46.29,ml:45.579}});
for(const x of ["Score Prediction","Our Model","ML","51.1% win","45.9% win","38.2% win",">24<",">23<",">20<","46.3 points"]){assert.ok(band.includes(x),x);}
assert.equal(a.winnerChance({...sim,draws:9999},"regular"),null);
assert.equal(a.winnerChance({...sim,models:{regular:{winner:{away:5111,home:4593,push:200}}}},"regular"),null);
assert.doesNotMatch(a.scoreBand({...fixture,home:"<bad>"},{},null),/<bad>/);
assert.deepEqual(a.nflFacts({...fixture,analysis:{home:{team:"KC"},away:fixture.analysis.away}}),[]);
assert.match(a.analysisHtml(a.collegeFacts({home:"Iowa",away:"Army",advanced:{home:{available:true,off_success:.42,def_success:.38,off_epa:.02,def_epa:-.01},away:{available:true,off_success:.47,def_success:.46,off_epa:.13,def_epa:.11}}},"ncaaf")),/Army&#39;s offense makes useful gains on 47%.*Iowa&#39;s defense allows useful gains on 38%/);
assert.match(a.analysisHtml(a.collegeFacts({home:"Iowa",away:"Wisconsin",advanced:{home:{games:10,off_efficiency:110.9,def_efficiency:105.9,pace:64.9,efg_pct:53},away:{games:10,off_efficiency:112.5,def_efficiency:107,pace:70.9,efg_pct:52.3}}},"ncaam")),/Wisconsin scores 113 points and gives up 107/);
assert.deepEqual(a.collegeFacts({advanced:{away:{games:0,pace:70}}},"ncaam"),[]);
const now=Date.parse("2026-12-27T19:00:00Z"),quoted="2026-12-27T17:18:11Z",observed="2026-12-27T17:18:26Z";
const quote={home:"DAL",away:"JAX",commence_time:fixture.kickoff_utc,bookmaker:"draftkings",home_spread:3,total:55.5,home_spread_price:-108,observed_at_utc:observed,updated_at_utc:quoted};
const line=a.selectLine(fixture,{bookmaker:"draftkings",games:[quote]},null,now);assert.equal(line.home_spread,3);assert.equal(line.total,55.5);assert.equal(line.home_spread_price,-108);
assert.equal(a.selectLine(fixture,{bookmaker:"draftkings",games:[{...quote,commence_time:"2026-12-28T01:21:00Z"}]},null,now),null);
assert.equal(a.selectLine(fixture,{bookmaker:"draftkings",games:[{...quote,observed_at_utc:"2026-12-28T02:00:00Z"}]},null,now),null);
console.log("Matchup preview real evidence tests passed.");

const live={...fixture,game_id:"abc",projected_total:46.3};
const opts={now,line:{total:55.5},ml:{game_total:{candidate:45.6}},injuries:{generated_at_utc:"2026-12-27T16:06:00Z",teams:{DAL:{status:"retrieved",players:[{player:"DaRon Bland",position:"CB",status:"Injured Reserve"}]}}},starters:{starters:[{game_id:"abc",team:"DAL",player:"Dak Prescott",position:"QB",status:"projected",depth_rank:1,observed_at_utc:"2026-12-27T16:06:00Z"},{game_id:"abc",team:"JAX",player:"Future QB",position:"QB",status:"confirmed",confirmed_at_utc:"2026-12-28T02:00:00Z"}]}};
let story=a.analysisHtml(a.nflFacts(live,opts));
assert.match(story,/Both project less scoring than the line/);
assert.match(story,/Dak Prescott \(projected QB/);
assert.match(story,/DaRon Bland \(CB, Injured Reserve\)/);
assert.doesNotMatch(story,/Future QB/);
assert.equal(a.availability(live,{...opts,now:Date.parse("2026-12-28T02:00:00Z")}),null);
assert.equal(a.availability(live,{...opts,injuries:{...opts.injuries,generated_at_utc:"2026-12-28T02:00:00Z"},starters:{starters:[]}}),null);

const army={away:"Army",home:"Virginia Tech",advanced:{away:{available:true,off_success:.48,def_success:.464,off_epa:.23,def_epa:.19,rush_epa:.27,pass_epa:.05},home:{available:true,off_success:.421,def_success:.397,off_epa:.04,def_epa:.03,rush_epa:.03,pass_epa:.04}}};
const armyFacts=a.collegeFacts(army,"ncaaf");
assert.equal(armyFacts.length,2,"Do not repeat the same offense/defense insight using EPA");
assert.equal(armyFacts[0].label,"Army moves the ball more consistently; Virginia Tech stops opponents more often");
assert.match(armyFacts[0].text,/48%.*42%.*40%.*46%/);
assert.match(armyFacts[1].text,/Army's strongest offensive approach has been running/);
assert.match(armyFacts[1].text,/Virginia Tech defense allowed useful gains on 40%/);
assert.match(armyFacts[1].source,/Overall defense only/);
assert.doesNotMatch(a.analysisHtml(armyFacts),/EPA|expected points added/);
const invalid=structuredClone(army);invalid.advanced.home.def_success=1.1;invalid.advanced.home.def_epa=null;invalid.advanced.away.rush_epa=null;
assert.equal(a.collegeFacts(invalid,"ncaaf").length,0);

const actual={...army,id:"401874423",kickoff:"2026-12-28T19:00:00Z",regular:{total:53.13},ml:{total:51.74},lines:{total:44.5,source:"DraftKings via ParlayAPI"}};
const five=(t,scores)=>({team:t,season_games:11,last_games:scores.map((x,i)=>({id:t+i,kickoff:new Date(Date.UTC(2026,10,1+i*7)).toISOString(),opponent:"Opponent",scored:x[0],allowed:x[1]}))});
actual.matchup_context={game_id:actual.id,kickoff:actual.kickoff,as_of:"2026-12-27T21:50:59Z",source:"Completed FBS vs FBS schedule games",season:2026,
away:five("Army",[[22,49],[21,24],[6,10],[35,17],[27,24]]),home:five("Virginia Tech",[[20,16],[28,51],[22,40],[20,28],[13,37]])};
let actualFacts=a.collegeFacts(actual,"ncaaf");
assert.equal(actualFacts[0].label,"Virginia Tech's recent defensive struggles");
assert.match(actualFacts[0].text,/1–4.*34.4 points.*22.2 points/);
assert.match(actualFacts[1].text,/4 of Army's last 5 games and 4 of Virginia Tech's last 5.*44.5-point line.*53.1 combined points; ML projects 51.7/);
assert.equal(actualFacts.filter(f=>f.label==="Scoring outlook").length,1);
const bad=structuredClone(actual);bad.matchup_context.home.last_games[0].kickoff=actual.kickoff;
assert.ok(!a.collegeFacts(bad,"ncaaf").some(f=>f.label==="Virginia Tech's recent defensive struggles"));
const bad2=structuredClone(actual);bad2.matchup_context.as_of=actual.kickoff;
assert.ok(!a.collegeFacts(bad2,"ncaaf").some(f=>f.label==="Scoring outlook"));

const det={home:"DET",away:"NYG",week:16,kickoff_utc:"2026-12-29T01:15:00Z",projected_total:52.9,analysis:{
 home:{team:"DET",recent_form:{games:5,wins:4,avg_points_for:28.8,avg_points_against:24.0,results:[[31,21],[35,39],[20,12],[31,24],[27,24]].map((r,i)=>({week:11+i,points_for:r[0],points_against:r[1]}))}},
 away:{team:"NYG",recent_form:{games:5,wins:3,avg_points_for:22.2,avg_points_against:26.4,results:[[23,18],[34,30],[23,33],[10,38],[21,13]].map((r,i)=>({week:11+i,points_for:r[0],points_against:r[1]}))}},
 matchup_metrics:[{label:"Sacks / game",away_offense:{rank:26,value:2.93},home_defense:{rank:1,value:3.71},home_offense:{rank:9,value:1.93},away_defense:{rank:28,value:1.93}},{label:"EPA / pass",away_offense:{rank:17,value:.04},home_defense:{rank:22,value:.05},home_offense:{rank:2,value:.19},away_defense:{rank:18,value:.04}},{label:"Red-zone TD rate",away_offense:{rank:9,value:61.4},home_defense:{rank:27,value:66},home_offense:{rank:5,value:64.8},away_defense:{rank:24,value:63.6}}]}};
const detOpts={line:{total:50.5},ml:{game_total:{candidate:50.432}},compact:true};
const detFacts=a.nflFacts(det,detOpts);
assert.equal(detFacts.length,3);
assert.match(detFacts[0].text,/28.8 points a game.*26.4 points per game/);
assert.match(detFacts[1].text,/3.7 sacks a game.*2.9.*#26/);
assert.match(detFacts[2].text,/2 of the Giants' last 5.*4 of the Lions' last 5.*50.5-point line.*52.9.*50.4.*essentially at the line/);
const detFull=a.nflFacts(det,{...detOpts,compact:false});
assert.ok(detFull.some(f=>f.label==="Lions' passing game opportunity"));
const badDet=structuredClone(det);badDet.analysis.home.recent_form.results[0].week=16;
assert.ok(!a.nflFacts(badDet,detOpts).some(f=>f.label==="Scoring outlook"),"Do not summarize target week");
assert.ok(!a.nflFacts(det,{...detOpts,line:null}).some(f=>f.label==="Scoring outlook"));
const playFixture=structuredClone(det);
playFixture.analysis.matchup_metrics.push({label:"Yards / play",home_offense:{rank:2,value:6.2},away_defense:{rank:18,value:5.49},away_offense:{rank:21,value:5.23},home_defense:{rank:7,value:5.09}});
assert.match(a.analysisHtml(a.nflFacts(playFixture,detOpts)),/Lions average 6\.2 yards per offensive play, while Giants allow 5\.5/);
const malformed=structuredClone(playFixture);malformed.analysis.matchup_metrics.at(-1).home_offense.value=999;
assert.ok(!a.nflFacts(malformed,detOpts).some(f=>f.label==="Moving the chains"));
