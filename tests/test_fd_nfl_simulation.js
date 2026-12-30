const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm"),path=require("node:path");
const root=path.join(__dirname,".."),asset=x=>fs.readFileSync(path.join(root,x),"utf8");
function el(tag){return {tag,children:[],className:"",textContent:"",append(...xs){this.children.push(...xs)}};}
const ctx={document:{createElement:el}};
vm.createContext(ctx);
vm.runInContext(asset("assets/college-sim.js")+"\n"+asset("assets/fd-nfl-simulation.js"),ctx);
const fixture=JSON.parse(asset("tests/fixtures/nfl_simulation_matchup.json"));
const p=fixture.projection,row=fixture.row;
const f={season:fixture.rotation.season,week:fixture.rotation.week,generated_at_utc:fixture.forecastAt};
const sims={generated_at_utc:fixture.simulationAt};
const g={date:p.kickoff_utc,state:"pre",home:{abbr:p.home,name:p.home},away:{abbr:p.away,name:p.away}};
const race=Date.parse(p.kickoff_utc)-60000;
const clock=Math.min(race,Math.max(Date.parse(sims.generated_at_utc),Date.parse(f.generated_at_utc))+1);
const line={home_spread:row.dk_home_spread,total:row.dk_total};
const api=ctx.FDNFLGameSimulation;
const rotation=require("../assets/fd-ml-rotation.js").create(fixture.rotation,f,null,null,clock);
const c=api.selected(p,rotation);
const input={projection:p,game:g,row,candidates:c,line,simulationAt:sims.generated_at_utc,
             forecastAt:f.generated_at_utc,now:clock};
if(Object.values(c).filter(x=>typeof x?.candidate==="number").length<2){
 input.candidates={game_margin_home:{candidate:1.5},game_total:{candidate:45}};
}
const built=api.build(input);
assert.ok(built,"saved NFL simulation is eligible");
assert.equal(built.simulation.models.regular.winner.home,Math.round(row.home_win_pct*100));
assert.equal(built.simulation.models.regular.winner.push,Math.round(row.tie_pct*100));
assert.equal(JSON.stringify(api.build(input)),JSON.stringify(built));
const ml=built.simulation.models.ml;
assert.equal(Object.values(ml.winner).reduce((a,b)=>a+b),10000);
if(row.dk_home_spread!==undefined)assert.equal(Object.values(ml.spread).reduce((a,b)=>a+b),10000);
if(row.dk_total!==undefined)assert.equal(Object.values(ml.total).reduce((a,b)=>a+b),10000);
const out=api.render(input);
assert.equal(out.tag,"details");assert.equal(out.children[0].textContent,"10,000 simulations");
const shown=JSON.stringify(out);
assert.ok(shown.includes("Our projection")&&shown.includes("ML projection"));
if(row.tie_pct>0)assert.ok(shown.includes("Equal score draws"));
if(row.dk_total!==undefined)assert.ok(shown.includes("Over "+row.dk_total)&&shown.includes("Under "+row.dk_total));
const different=api.build({...input,line:{home_spread:99.5,total:99.5}});
assert.ok(!different.simulation.models.regular.spread&&!different.simulation.models.ml.spread);
assert.ok(!different.simulation.models.regular.total&&!different.simulation.models.ml.total);
assert.equal(api.build({...input,row:{...row,game_id:"an older game"}}),null);
assert.equal(api.build({...input,simulationAt:p.kickoff_utc,now:Date.parse(p.kickoff_utc)+2}),null);
assert.equal(api.build({...input,forecastAt:new Date(Date.parse(sims.generated_at_utc)+1).toISOString()}),null);
assert.equal(api.build({...input,game:{...g,date:new Date(Date.parse(p.kickoff_utc)+60000).toISOString()}}),null);
const partial=api.build({...input,candidates:{game_total:{candidate:44}}});
assert.equal(partial.hasMl,false);assert.equal(partial.simulation.models.ml,undefined);
const after=api.build({...input,game:{...g,state:"in"},now:Date.parse(p.kickoff_utc)+1});
assert.equal(after,null,'Started games require immutable pregame simulation evidence');
const exact={...row,raw_counts:{winner:{home:5401,away:4327,push:272}}};
assert.equal(api.build({...input,row:exact}).simulation.models.regular.winner.home,5401);
const stamp=(delta)=>new Date(Date.parse(p.kickoff_utc)+delta*60000).toISOString();
const lockedGameId=p.game_id, fAt=stamp(-90), cAt=stamp(-30), qAt=stamp(-40), sAt=stamp(-29);
const ev=(key,candidate)=>({game_id:lockedGameId,player_id:'GAME',market:key,kickoff_utc:p.kickoff_utc,source_forecast_at_utc:fAt,generated_at_utc:stamp(-89),published_at_utc:stamp(-88),source_commit:'commit',selected:{model:'fixture'},predictions:{fixture:candidate}});
const lock={game_id:lockedGameId,home:p.home,away:p.away,kickoff_utc:p.kickoff_utc,lock_status:'official',forecast_at_utc:fAt,captured_at_utc:cAt,dk_at_utc:qAt,dk_total:40.5,dk_total_updated_at_utc:qAt,dk_total_observed_at_utc:qAt,game_ml_card_evidence:{game_margin_home:ev('game_margin_home',1),game_total:ev('game_total',45)},pregame_simulation:{draws:10000,method:'nfl-matchup-panel-v1',forecast_at:fAt,regular_simulated_at:stamp(-85),saved_at:sAt,quotes:{total:{value:40.5,quoted:qAt,observed:qAt}},models:{regular:{winner:{home:4427,away:5259,push:314},total:{over:5363,under:4637,push:0}},ml:{winner:{home:5261,away:4451,push:288},total:{over:6233,under:3767,push:0}}},ml_inputs:{game_margin_home:{model:'fixture',candidate:1,source_commit:'commit'},game_total:{model:'fixture',candidate:45,source_commit:'commit'}}}};
const lockedInput={game:{...g,state:'in'},lock,now:Date.parse(p.kickoff_utc)+1};
const locked=api.build(lockedInput);
assert.equal(locked.simulation.models.regular.winner.home,4427);assert.equal(locked.simulation.models.ml.total.over,6233);
assert.equal(locked.simulation.line.total,40.5);assert.equal(locked.simulation.models.ml.spread,undefined);
assert.match(JSON.stringify(api.render(lockedInput)),/Saved before kickoff/);
assert.match(JSON.stringify(api.render(lockedInput)),/Spread simulation was not saved before kickoff/);
assert.match(JSON.stringify(api.render({...input,line:{home_spread:99.5,total:99.5}})),/No spread simulation currently matches/);
const spreadCounts={home:5284,away:4430,push:286};
const mlSpreadCounts={home:5840,away:3900,push:260};
const spreadLock={...lock,dk_home_spread:3,dk_home_spread_updated_at_utc:qAt,dk_home_spread_observed_at_utc:qAt,
 pregame_simulation:{...lock.pregame_simulation,spread_simulated_at:sAt,
 quotes:{...lock.pregame_simulation.quotes,spread:{value:3,quoted:qAt,observed:qAt}},models:{
 regular:{...lock.pregame_simulation.models.regular,spread:spreadCounts},
 ml:{...lock.pregame_simulation.models.ml,spread:mlSpreadCounts}}}};
const withSpread=api.build({...lockedInput,lock:spreadLock});
assert.equal(withSpread.simulation.models.regular.spread.home,5284);
assert.equal(withSpread.simulation.models.regular.spread.push,286);
assert.equal(withSpread.simulation.models.ml.spread.away,3900);
const spreadShown=JSON.stringify(api.render({...lockedInput,lock:spreadLock}));
assert.match(spreadShown,/covers/);assert.match(spreadShown,/Spread push/);
assert.doesNotMatch(spreadShown,/Spread simulation was not saved/);
assert.equal(api.build({...lockedInput,lock:{...spreadLock,dk_home_spread_observed_at_utc:stamp(-39)}}).simulation.models.regular.spread,undefined);
assert.equal(api.build({...lockedInput,lock:{...lock,kickoff_utc:stamp(-1)}}),null);
assert.equal(api.build({...lockedInput,lock:{...lock,pregame_simulation:{...lock.pregame_simulation,saved_at:stamp(1)}}}),null);
assert.equal(api.build({...lockedInput,lock:{...lock,dk_total:41.5}}).simulation.models.regular.total,undefined);
assert.equal(api.build({...lockedInput,lock:{...lock,game_ml_card_evidence:{}}}).simulation.models.ml,undefined);

// Only exact pregame summaries from the same lock/model are shown after kickoff.
assert.equal(locked.simulation.models.regular.score_draw_summary,undefined);
assert.equal(withSpread.simulation.models.ml.score_draw_summary,undefined);
const exactRegularSummary={median:{home:20,away:22.5,margin:-2,total:42.5},
 mode:{home:20,away:21,margin:null,total:41},score_pair_mode:[20,21]};
const exactMlSummary={median:{home:23,away:22,margin:1,total:45},
 mode:{home:23,away:22,margin:1,total:null},score_pair_mode:null};
const summaryLock={...spreadLock,pregame_simulation:{...spreadLock.pregame_simulation,
 score_draw_summaries:{regular:exactRegularSummary,ml:exactMlSummary}}};
const summaryInput={...lockedInput,lock:summaryLock};
const summaryResult=api.build(summaryInput);
assert.equal(JSON.stringify(summaryResult.simulation.models.regular.score_draw_summary),JSON.stringify(exactRegularSummary));
assert.equal(JSON.stringify(summaryResult.simulation.models.ml.score_draw_summary),JSON.stringify(exactMlSummary));
assert.equal(summaryResult.simulation.models.regular.spread.push,286);
assert.equal(summaryResult.simulation.models.ml.spread.home,5840);
const summaryShown=JSON.stringify(api.render(summaryInput));
assert.match(summaryShown,/Typical simulated total/);assert.match(summaryShown,/Typical points by team/);
assert.match(summaryShown,/42\.5/);assert.match(summaryShown,/Most common simulated total/);
for(const invalid of [
 null,{...exactRegularSummary,median:{...exactRegularSummary.median,total:'42.5'}},
 {...exactRegularSummary,median:{...exactRegularSummary.median,home:-1}},
 {...exactRegularSummary,median:{...exactRegularSummary.median,away:21.3}},
 {...exactRegularSummary,mode:{...exactRegularSummary.mode,total:41.5}},
 {...exactRegularSummary,score_pair_mode:[20,-1]},
 {...exactRegularSummary,score_pair_mode:[20]},
 {...exactRegularSummary,mode:{home:20}}
]){
 const corrupt={...summaryLock,pregame_simulation:{...summaryLock.pregame_simulation,
  score_draw_summaries:{regular:invalid,ml:exactMlSummary}}};
 const rendered=api.build({...summaryInput,lock:corrupt});
 assert.equal(rendered.simulation.models.regular.score_draw_summary,undefined);
 assert.equal(rendered.simulation.models.regular.spread.push,286);
 assert.equal(JSON.stringify(rendered.simulation.models.ml.score_draw_summary),JSON.stringify(exactMlSummary));
}
const noMlEvidence=api.build({...summaryInput,lock:{...summaryLock,game_ml_card_evidence:{}}});
assert.equal(noMlEvidence.simulation.models.ml,undefined);
assert.equal(JSON.stringify(noMlEvidence.simulation.models.regular.score_draw_summary),JSON.stringify(exactRegularSummary));
const oldMedianRow={...row,score_draw_summary:null,home_score_median:20,away_score_median:22,total_median:42};
assert.equal(api.build({...input,row:oldMedianRow}).simulation.models.regular.score_draw_summary,undefined);
const front=asset("index.html");
assert.match(front,/fd-detail-simulation[^\n]*simPanel/);
assert.ok(front.indexOf("assets/college-sim.js")<front.indexOf("assets/fd-nfl-simulation.js"));
const excerpt=front.slice(front.indexOf("function fdSimulationInput(p,g,line){"),front.indexOf("function fdAdvantagesPanel"));
assert.doesNotThrow(()=>new vm.Script(excerpt));
console.log("NFL matchup panel verified: published regular results, complete ML, unchanged picks, ties, missing/stale lines, kickoff checks");
// A higher mean can have a lower median (Herbert, 225.5 line).
const helper=front.slice(front.indexOf('function fdSimulationStatKey('),front.indexOf('function fdSimulationInput('));
vm.runInContext(helper,ctx);
const pick=ctx.fdPropSimulationPick;
assert.equal(pick({over:46.7,under:53.3},{over:48.5,under:51.5},true,false,true).label,'PASS');
assert.match(pick({over:46.7,under:53.3},{over:48.5,under:51.5},true,false,true).detail,/under/);
assert.equal(pick({over:61,under:39},{over:60,under:40},true,false,true).label,'OVER');
assert.equal(pick({over:38,under:62},{over:40,under:60},true,false,true).label,'UNDER');
assert.equal(pick({over:61,under:39},{over:39,under:61},true,false,true).label,'PASS');
assert.equal(pick({over:61,under:39},null,true,false,true).label,'PASS');
assert.equal(pick({over:61,under:39},{over:61,under:39},true,true,true).label,'PASS');
assert.equal(pick({over:61,under:39},{over:61,under:39},true,false,false).label,'PASS');
assert.equal(pick(null,null,false,false,true).label,'NO LINE');
assert.equal(ctx.fdSimulationStatKey('player_pass_completions'),'completions');
assert.equal(ctx.fdSimulationStatKey('player_rush_attempts'),'carries');
assert.equal(ctx.fdSimulationStatKey('player_receptions'),'receptions');
const rates=ctx.fdPlayerSideRates({sorted_draws:[1,2,2,3,4]},2);
assert.equal(rates.approximate,true);assert.equal(rates.push,40);assert.ok(Math.abs(rates.over-200/3)<0.00001);
assert.equal(ctx.fdPlayerSideRates({dk_line:null,over_pct:null,under_pct:null},0),null);
console.log('Player card simulated consensus checks passed');
const tile=ctx.fdCompactPropModelTile;
const tileHtml=tile('Our Model',225.9,220.7,{over:46.7,under:53.3});
assert.match(tileHtml,/Projection<\/small><b>225\.9/);
assert.match(tileHtml,/10K median<\/small><b>220\.7/);
assert.match(tileHtml,/UNDER 53\.3%/);
const missing=tile('ML Model',230.2,null,null);
assert.match(missing,/Projection<\/small><b>230\.2/);
assert.match(missing,/10K median<\/small><b>—/);
assert.doesNotMatch(missing,/OVER|UNDER/);
assert.match(tile('Our Model',2,2,rates),/OVER ≈67%[\s\S]*40% push; chance excludes pushes/);
assert.match(tile('ML Model',230.2,223.3,{over:48.5,under:51.5}),/UNDER 51\.5%/);
const tracker=asset('live-player-tracker.js');
assert.match(tracker,/if\(card\.classList\.contains\('fd-compact-player-card'\)\)\{list\.appendChild\(card\);continue;\}/);
assert.match(tracker,/const raw=compact\?visibleLine:/);
console.log('Compact player model tiles: projection, median, lean and missing-data checks passed');

const photoHelper=front.slice(front.indexOf('function fdResolvePlayerPhotoId('),front.indexOf(' const hybridAvatar='));
vm.runInContext(photoHelper,ctx);
const photo=ctx.fdResolvePlayerPhotoId;
const roster=[{player_id:'00-1',player:'Geno Smith',team:'NYJ',game_id:'g',espn_athlete_id:'15864'},{player_id:'00-1',player:'Geno Smith',team:'NYJ',game_id:'g',espn_athlete_id:'15864'}];
assert.equal(photo({player_id:'00-1',player:'Geno Smith',team:'NYJ'},roster),'15864');
assert.equal(photo({player_id:'00-2',player:'Geno Smith',team:'NYJ',game_id:'g'},roster),'');
assert.equal(photo({player:'Geno Smith',team:'NYJ',game_id:'g'},roster),'15864');
assert.equal(photo({player:'Geno Smith',team:'NYJ',game_id:'other'},roster),'');
assert.equal(photo({player_id:'00-1',espn_athlete_id:'999'},roster),'');
assert.equal(photo({espn_athlete_id:'bad'},roster),'');
assert.match(tileHtml,/fd-model-our/);
assert.match(tile('ML Model',230.2,223.3,{over:48.5,under:51.5}),/fd-model-ml/);
console.log('Player photo identity checks and model color classes passed');

require('./test_fd_player_projection_why.js');

// Valid exact draw source: winner-only adjustment is a separate probability
// calculated from raw counts; all old counts and spread/total odds stay intact.
const rawWinner={home:4593,away:5111,push:296};
const eligibleRow={...row,kickoff_utc:p.kickoff_utc,forecast_points:[p.projected_home_score,p.projected_away_score],raw_counts:{...(row.raw_counts||{}),winner:rawWinner}};
const upcomingInput={...input,row:eligibleRow};
const adjusted=api.build(upcomingInput);
const estimate=adjusted.simulation.models.regular.winner_estimate;
assert.ok(estimate);assert.equal(estimate.method,"nfl-ot-winner-v1");
assert.ok(Math.abs(estimate.tie-.004144)<1e-12);
assert.ok(Math.abs(estimate.home+estimate.away+estimate.tie-1)<1e-12);
assert.ok(estimate.away>estimate.home);
assert.equal(JSON.stringify(adjusted.simulation.models.regular.winner),JSON.stringify(rawWinner));
for(const market of ["spread","total"])assert.equal(JSON.stringify(adjusted.simulation.models.regular[market]),JSON.stringify(built.simulation.models.regular[market]));
assert.ok(adjusted.simulation.models.ml.winner_estimate);
assert.match(JSON.stringify(api.render(upcomingInput)),/Final tie \(est.\)/);
assert.match(JSON.stringify(api.render(upcomingInput)),/0\.4%/);
assert.equal(api.regularWinnerEstimate({...upcomingInput,row:{...eligibleRow,kickoff_utc:"2020-01-01"}}),null);
assert.equal(api.winnerEstimate(rawWinner,"2026_19_JAX_DAL"),null);
assert.equal(api.winnerEstimate({home:3,away:4,push:5},p.game_id),null);
assert.equal(api.winnerEstimate({home:0,away:0,push:10000},p.game_id),null);
assert.equal(locked.simulation.models.regular.winner_estimate,undefined);
const newReceipt={...spreadLock,pregame_simulation:{...spreadLock.pregame_simulation,winner_estimate_method:"nfl-ot-winner-v1"}};
const newResult=api.build({...lockedInput,lock:newReceipt});
assert.ok(newResult.simulation.models.regular.winner_estimate);
assert.ok(newResult.simulation.models.ml.winner_estimate);
assert.equal(JSON.stringify(newResult.simulation.models.regular.spread),JSON.stringify(withSpread.simulation.models.regular.spread));
assert.match(JSON.stringify(api.render({...lockedInput,lock:newReceipt})),/Final tie \(est.\)/);

const baseTotal=input.candidates.game_total.candidate;
const combinedAdjusted=api.build({...input,candidates:{...input.candidates,game_total:{candidate:baseTotal+3,base_total:baseTotal}}});
assert.deepEqual(combinedAdjusted.simulation.models.ml.winner,built.simulation.models.ml.winner);
assert.deepEqual(combinedAdjusted.simulation.models.ml.spread,built.simulation.models.ml.spread);
if(ml.total)assert.ok(combinedAdjusted.simulation.models.ml.total.over>ml.total.over);
assert.ok(combinedAdjusted.simulation.models.ml.score_draw_summary.median.total>=ml.score_draw_summary.median.total+2);
console.log("Combined ML total shifts scores while preserving exact spread and winner draws");
