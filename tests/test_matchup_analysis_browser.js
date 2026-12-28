"use strict";
const assert=require("node:assert/strict"),fs=require("fs"),{chromium}=require("playwright");
const path=process.env.CHROME_PATH||["/usr/bin/google-chrome","/usr/local/bin/google-chrome","/usr/bin/chromium"].find(fs.existsSync);
const now=Date.now(),kickoff=new Date(now+86400000).toISOString(),at=new Date(now-3600000).toISOString(),simAt=new Date(now-30*60000).toISOString();
const game={game_id:"2026_16_JAX_DAL",home:"DAL",away:"JAX",kickoff_utc:kickoff,projected_home_score:22.6,projected_away_score:23.7,projected_margin_home:-1.15,projected_total:46.29,game_ml_shadow:{markets:{game_margin_home:{candidate:-3.6085},game_total:{candidate:45.579}}},analysis:{home:{team:"DAL",offense_rank:4,defense_rank:32,recent_form:{games:5,wins:1,avg_points_for:32.4,avg_points_against:36.2}},away:{team:"JAX",offense_rank:18,defense_rank:1,recent_form:{games:5,wins:3,avg_points_for:21.4,avg_points_against:17.8}},matchup_metrics:[{label:"EPA / rush",away_offense:{rank:12,value:.02},home_defense:{rank:32,value:.06},home_offense:{rank:4,value:.07},away_defense:{rank:1,value:-.11}},{label:"EPA / pass",away_offense:{rank:10,value:.1},home_defense:{rank:31,value:.18},home_offense:{rank:4,value:.15},away_defense:{rank:1,value:-.12}},{label:"Points / game",away_offense:{value:26.86},home_defense:{value:29.79},home_offense:{value:29.14},away_defense:{value:16.64}}]}};
const row={game_id:"2026_16_JAX_DAL",home:"DAL",away:"JAX",kickoff_utc:kickoff,forecast_points:[22.6,23.7],simulations:10000,raw_counts:{winner:{home:4593,away:5111,push:296}},dk_home_spread:3.5,dk_total:55.5,home_cover_pct:57.5,away_cover_pct:42.5,spread_push_pct:0,over_cover_pct:27.6,under_cover_pct:72.4,total_push_pct:0};
const quote={bookmaker:"draftkings",home:"DAL",away:"JAX",commence_time:kickoff,home_spread:3,total:55.5,observed_at_utc:at,updated_at_utc:at};
const college=(s)=>({id:"999",home:"Iowa",away:"Wisconsin",kickoff,home_conference:"Big Ten",away_conference:"Big Ten",regular:{home_margin:4,total:54,home_points:29,away_points:25},ml:{home_margin:2,total:60,home_points:31,away_points:29},picks:{regular:{winner:"home",spread:"home",total:"over"},ml:{winner:"home",spread:"away",total:"over"}},lines:{home_spread:-3.5,total:50},advanced:s==="football"?{home:{available:true,off_success:.42,def_success:.38,off_epa:.03,def_epa:-.01},away:{available:true,off_success:.47,def_success:.46,off_epa:.13,def_epa:.11}}:{home:{games:10,off_efficiency:110.9,def_efficiency:105.9,pace:64.9,efg_pct:53},away:{games:10,off_efficiency:112.5,def_efficiency:107,pace:70.9,efg_pct:52.3}},simulation:{draws:10000,line:{home_spread:-3.5,total:50},models:{regular:{winner:{away:4000,home:6000,push:0},score_draw_summary:{median:{total:54,home:29,away:25},mode:{total:54}}},ml:{winner:{away:4500,home:5500,push:0},score_draw_summary:{median:{total:60,home:31,away:29},mode:{total:60}}}}}});
(async()=>{const browser=await chromium.launch({headless:true,executablePath:path,args:["--no-sandbox","--disable-dev-shm-usage"]});
try{for(const width of [320,360,390,430,1440]){
 const page=await browser.newPage({viewport:{width,height:900}});
 await page.route("https://a.espncdn.com/**",r=>r.abort());await page.route("https://site.api.espn.com/**",r=>r.abort());
 await page.route("**/data/*.json*",r=>{const u=r.request().url();let d={};
  if(u.includes("live-v2.json"))d={season:2026,week:16,generated_at_utc:at,games:[game]};
  if(u.includes("dk-game-odds.json"))d={bookmaker:"draftkings",games:[quote]};
  if(u.includes("injuries.json"))d={generated_at_utc:at,teams:{DAL:{status:"retrieved",players:[{player:"DaRon Bland",position:"CB",status:"Injured Reserve"}]}}};
  if(u.includes("verified-starters.json"))d={starters:[{game_id:"2026_16_JAX_DAL",team:"DAL",player:"Dak Prescott",position:"QB",status:"projected",depth_rank:1,observed_at_utc:at}]};
  if(u.includes("simulations.json"))d={generated_at_utc:simAt,games:[row]};
  if(u.includes("college-football.json"))d={season:2026,generated_at:at,upcoming:[college("football")]};
  if(u.includes("college-basketball.json"))d={season:2027,generated_at:at,upcoming:[college("basketball")]};
  return r.fulfill({json:d});
 });
 await page.goto("http://127.0.0.1:8123/game-preview.html?game=2026_16_JAX_DAL");
 const grid=page.locator(".fd-prediction-grid");await grid.waitFor();
 const text=await grid.innerText();for(const x of ["Our Model","ML","Jaguars","Cowboys","52.5% win est.","47.1% win est.","Final tie est.: 0.4%","24","23","20"])assert.ok(text.includes(x),x);
 assert.ok(!(await page.locator('[data-market="spread"]').innerText()).includes("Simulated chance"),"spread percentages withheld when the DK line differs");
 const story=await page.locator(".fd-preview-analysis").innerText();
 assert.match(story,/Jaguars won 3 of the last 5/);
 assert.match(story,/Jaguars\x27 running game opportunity/);
 assert.match(story,/Dak Prescott \(projected QB/);
 assert.match(story,/DaRon Bland \(CB, Injured Reserve\)/);
 assert.match(story,/Both project less scoring than the line/);
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 if(width===390||width===1440){
  assert.ok(await page.getByText("Detailed team statistics",{exact:true}).count()===1);
  await page.goto("http://127.0.0.1:8123/index.html");
  const fixture={id:"test-nfl-matchup",date:kickoff,state:"pre",status:"Scheduled",away:{abbr:"JAX",name:"Jacksonville Jaguars",score:null},home:{abbr:"DAL",name:"Dallas Cowboys",score:null}};
  await page.waitForFunction(g=>!!window.fdScoreboardProjection?.(g)?.projection,fixture,{timeout:20000});
  await page.evaluate(g=>window.dispatchEvent(new CustomEvent("fd-open-matchup",{detail:g})),fixture);
  const modal=page.locator("#fd-modal.open");await modal.waitFor();
  const section=modal.locator(".fd-preview-analysis");await section.locator("summary").click();
  const short=await section.innerText();
  assert.match(short,/Cowboys won 1 of the last 5/);
  assert.match(short,/Jaguars' passing game opportunity/);
  assert.ok(await section.locator(".fd-preview-analysis-item").count()<=3);
  assert.ok(await section.evaluate(e=>e.scrollWidth<=e.clientWidth+2));
 }
 for(const sport of ["football","basketball"]){await page.goto("http://127.0.0.1:8123/college-"+sport+".html");const card=page.locator(".college-matchup");await card.locator(":scope > summary").click();
  await card.getByRole("heading",{name:"Score Prediction",exact:true}).waitFor();
  assert.ok((await card.locator(".college-score-grid").innerText()).includes("60.0% win"));
  assert.ok((await card.locator(".college-score-grid").innerText()).includes("55.0% win"));
  if(width<=480){
   const comparison=card.locator('.college-matchup-picks tbody tr').first();
   assert.ok(await comparison.evaluate(e=>e.querySelector('th').getBoundingClientRect().width>=e.getBoundingClientRect().width-2),'College market heading spans both model columns');
   assert.ok(await comparison.evaluate(e=>e.querySelector('.college-quote').getBoundingClientRect().width>=e.getBoundingClientRect().width-2),'DK quote has a readable full-width row');
   const sim=card.locator('.college-sim');await sim.locator(':scope > summary').click();
   const rows=await sim.locator('.college-sim-grid dl').evaluateAll(dls=>dls.map(dl=>{const w=dl.getBoundingClientRect().width;return {w,label:dl.querySelector('dt').getBoundingClientRect().width,wide:dl.querySelector('.college-sim-wide-value').getBoundingClientRect().width,over:dl.scrollWidth>dl.clientWidth+2}}));
   assert.equal(rows.length,2);
   for(const r of rows)assert.ok(r.label>=r.w*.48&&r.wide>=r.w-2&&!r.over,'College simulation stays readable: '+JSON.stringify(r));
   await sim.locator(':scope > summary').click();
  }
  await card.getByText("Matchup Analysis",{exact:true}).click();
  assert.match(await card.locator(".fd-preview-analysis").innerText(),sport==="football"?/Wisconsin.s offense makes useful gains on 47%/:/Wisconsin scores 113 points and gives up 107/);
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 }
 await page.close();
 console.log("Original NFL and college preview designs "+width+"px passed.");
}}finally{await browser.close();}})().catch(e=>{console.error(e);process.exitCode=1});
