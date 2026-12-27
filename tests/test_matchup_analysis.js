"use strict";
const assert=require("node:assert/strict");
const a=require("../assets/fd-matchup-analysis.js");
const fixture={home:"DAL",away:"JAX",kickoff_utc:"2026-12-28T01:20:00Z",analysis:{
 home:{team:"DAL",offense_rank:4,defense_rank:32,recent_form:{games:5,wins:1,avg_points_for:32.4,avg_points_against:36.2}},
 away:{team:"JAX",offense_rank:18,defense_rank:1,recent_form:{games:5,wins:3,avg_points_for:21.4,avg_points_against:17.8}},
 matchup_metrics:[{label:"EPA / rush",away_offense:{rank:12,value:.02},home_defense:{rank:32,value:.06},home_offense:{rank:4,value:.07},away_defense:{rank:1,value:-.11}}, {label:"EPA / pass",away_offense:{rank:10,value:.1},home_defense:{rank:31,value:.18},home_offense:{rank:4,value:.15},away_defense:{rank:1,value:-.12}}, {label:"Points / game",away_offense:{value:26.86},home_defense:{value:29.79},home_offense:{value:29.14},away_defense:{value:16.64}},
 {label:"Red-zone TD rate",home_offense:{rank:2,value:74.5},away_defense:{rank:4,value:46.9}}]}};
const facts=a.nflFacts(fixture),html=a.analysisHtml(facts);
for(const phrase of ["Matchup Analysis","Jaguars won 3 of the last 5","Cowboys won 1 of the last 5","Jaguars average 26.9","Cowboys allow 29.8","Jaguars&#39; running game opportunity","Jaguars&#39; passing game opportunity","Jaguars allow -0.11 (#1)","top-eight offense against a top-eight defense","74.5%"]){assert.ok(html.includes(phrase),phrase);}
assert.ok(html.includes("do not independently explain"));
const sim={draws:10000,models:{regular:{winner:{away:5111,home:4593,push:296}},ml:{winner:{away:5905,home:3817,push:278}}}};
const band=a.scoreBand(fixture,{regular:{away:24,home:23},ml:{away:24,home:20}},sim,{totals:{regular:46.29,ml:45.579}});
for(const x of ["Score Prediction","Our Model","ML","51.1% win","45.9% win","38.2% win",">24<",">23<",">20<","46.3 points"]){assert.ok(band.includes(x),x);}
assert.equal(a.winnerChance({...sim,draws:9999},"regular"),null);
assert.equal(a.winnerChance({...sim,models:{regular:{winner:{away:5111,home:4593,push:200}}}},"regular"),null);
assert.doesNotMatch(a.scoreBand({...fixture,home:"<bad>"},{},null),/<bad>/);
assert.deepEqual(a.nflFacts({...fixture,analysis:{home:{team:"KC"},away:fixture.analysis.away}}),[]);
assert.match(a.analysisHtml(a.collegeFacts({home:"Iowa",away:"Army",advanced:{home:{available:true,off_success:.42,def_success:.38,off_epa:.02,def_epa:-.01},away:{available:true,off_success:.47,def_success:.46,off_epa:.13,def_epa:.11}}},"ncaaf")),/Army succeeds on 47.0%.*Iowa allows successful plays on 38.0%/);
assert.match(a.analysisHtml(a.collegeFacts({home:"Iowa",away:"Wisconsin",advanced:{home:{games:10,off_efficiency:110.9,def_efficiency:105.9,pace:64.9,efg_pct:53},away:{games:10,off_efficiency:112.5,def_efficiency:107,pace:70.9,efg_pct:52.3}}},"ncaam")),/Wisconsin scores 112.5 points per 100 possessions; Iowa allows 105.9/);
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
