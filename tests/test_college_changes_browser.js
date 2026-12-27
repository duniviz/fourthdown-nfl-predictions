"use strict";
const assert=require("node:assert/strict"),fs=require("fs"),{chromium}=require("playwright");
const path=process.env.CHROME_PATH||["/usr/bin/google-chrome","/usr/local/bin/google-chrome","/usr/bin/chromium"].find(fs.existsSync);
const now=Date.now(),stamp=t=>new Date(t).toISOString(),kickoff=stamp(now+86400000),generated=stamp(now-30*60000),prior=stamp(now-120*60000);
const g={id:"998765432",home:"Iowa",away:"Wisconsin",home_conference:"Big Ten",away_conference:"Big Ten",kickoff,regular:{home_margin:4,total:56,home_points:30,away_points:26},ml:{home_margin:2,total:54,home_points:28,away_points:26},picks:{regular:{winner:"home",spread:"home",total:"over"},ml:{winner:"home",spread:"away",total:"over"}},lines:{event_id:"dk-1",source:"DraftKings via ParlayAPI",observed_at:generated,home_spread_updated_at:generated,total_updated_at:generated,home_spread:-3.5,total:51}};
const q=(value)=>({event_id:"dk-1",observed:prior,quoted:prior,values:[value]});
const record={kickoff,early:{spread:q(-1.5),total:q(49)},markets:{spread:{captured:prior,quote:q(-3),models:{regular:[3,52],ml:[1,54]}}}};
(async()=>{const browser=await chromium.launch({headless:true,executablePath:path,args:["--no-sandbox","--disable-dev-shm-usage"]});
try{for(const width of [390,1440])for(const sport of ["football","basketball"]){
 const page=await browser.newPage({viewport:{width,height:900}});let loads=0;
 await page.route("https://site.api.espn.com/**",r=>r.abort());await page.route("https://a.espncdn.com/**",r=>r.abort());
 await page.route("**/data/college-"+sport+".json*",r=>r.fulfill({json:{season:2099,generated_at:generated,upcoming:[g]}}));
 await page.route("**/research/ncaa/live/college-"+sport+"/2099.json*",r=>{loads++;return r.fulfill({json:{season:2099,records:{[g.id]:record}}});});
 await page.goto("http://127.0.0.1:8123/college-"+sport+".html",{waitUntil:"domcontentloaded"});
 const card=page.locator(".college-matchup");await card.locator(":scope > summary").click();
 const fold=card.locator(".fd-college-changes");await fold.locator("summary").waitFor();
 assert.equal(loads,0,"history fetch is lazy");
 await fold.locator("summary").click();
 await fold.getByText("Observed DraftKings line movement",{exact:true}).waitFor();
 assert.equal(loads,1);
 const content=await fold.innerText();
 for(const expected of ["Wisconsin 24.5 · Iowa 27.5 → Wisconsin 26 · Iowa 30","Iowa by 3 → Iowa by 4","52 → 56","-3 → -3.5","49 → 51","without one causing the other"])
  assert.ok(content.includes(expected),expected);
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));await page.close();
 console.log(sport+" "+width+"px pregame changes passed");
}}finally{await browser.close();}})().catch(e=>{console.error(e);process.exitCode=1});
