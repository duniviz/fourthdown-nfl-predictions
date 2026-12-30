"use strict";
const assert=require("node:assert/strict"),fs=require("fs");
const {chromium}=require("playwright");
const path=process.env.CHROME_PATH||["/usr/bin/google-chrome","/usr/local/bin/google-chrome","/usr/bin/chromium"].find(fs.existsSync);
const now=Date.now(),kick=new Date(now+86400000).toISOString();
const teams=(prefix,i)=>({away:{name:prefix+" Away "+i,abbr:prefix,score:"14"},home:{name:prefix+" Home "+i,abbr:prefix,score:"21"}});
function fixture(prefix){return Array.from({length:12},(_,i)=>({id:String(900000001+i),date:i===1?kick:new Date(now-(i===0?3600000:86400000)).toISOString(),state:i===0?"in":i===1?"pre":"post",status:i===0?"Q2 8:15":i===1?"Scheduled":"Final",...teams(prefix,i)}));}
function payload(prefix){return {events:fixture(prefix).map(g=>({id:g.id,date:g.date,competitions:[{status:{type:{state:g.state,completed:g.state==="post",shortDetail:g.status}},competitors:[{homeAway:"away",score:g.away.score,team:{shortDisplayName:g.away.name,abbreviation:g.away.abbr}},{homeAway:"home",score:g.home.score,team:{shortDisplayName:g.home.name,abbreviation:g.home.abbr}}]}]}))};}
(async()=>{const browser=await chromium.launch({headless:true,executablePath:path,args:["--no-sandbox","--disable-dev-shm-usage"]});
try{for(const width of [390,1440]){const page=await browser.newPage({viewport:{width,height:900}});const requests=[];
await page.route("https://site.api.espn.com/**",r=>{const url=r.request().url();requests.push(url);if(url.includes("/college-football/scoreboard"))return r.fulfill({json:payload("FBS")});if(url.includes("/mens-college-basketball/scoreboard"))return r.fulfill({json:payload("CBB")});return r.abort();});
await page.route("https://a.espncdn.com/**",r=>r.abort());
for(const [file,sport,prefix] of [["college-football.html","ncaaf","FBS"],["college-basketball.html","ncaam","CBB"],["index.html","nfl","NFL"]]){
 requests.length=0;await page.goto("http://127.0.0.1:8123/"+file,{waitUntil:"domcontentloaded"});
 const ticker=page.locator("[data-fd-score-ticker]"),rail=ticker.locator(".fd-ticker-rail");
 if(sport==="nfl"){await page.waitForFunction(()=>["failed","ok","stale"].includes(window.fdScoreboardFeed));await page.evaluate(games=>{window.fdTickerNflFeed={games,source:"ESPN"};window.fdScoreboardFeed="ok";window.dispatchEvent(new Event("fd-scoreboard-updated"));},fixture("NFL"));}
 await ticker.getByText(prefix+" Away 0",{exact:true}).waitFor();
 assert.equal(await ticker.getAttribute("data-fd-score-ticker"),sport);
 assert.equal(await ticker.locator(".fd-ticker-game").count(),12);
 assert.ok((await ticker.innerText()).includes("Live · Q2 8:15"));
 assert.ok((await ticker.innerText()).includes("Final"));
 const upcoming=ticker.locator(".fd-ticker-game").filter({has:page.getByText(prefix+" Away 1",{exact:true})});
 assert.deepEqual(await upcoming.locator(".fd-ticker-team b").allTextContents(),["—","—"]);
 const other=["FBS","CBB","NFL"].filter(x=>x!==prefix);
 for(const wrong of other)assert.equal(await ticker.getByText(wrong+" Away 0",{exact:true}).count(),0);
 if(sport!=="nfl"){
  const mainCard=page.locator('.college-matchups .college-matchup[data-game-id="900000001"]');
  await mainCard.waitFor();
  assert.ok((await mainCard.innerText()).includes("Live · Q2 8:15"));
  assert.ok((await mainCard.innerText()).includes(prefix+" Away 0 14"));
  assert.ok((await mainCard.innerText()).includes(prefix+" Home 0 21"));
  await page.evaluate(({games,sport})=>{window.fdCollegeLiveFeed={games,sport,stale:false};window.dispatchEvent(new Event("fd-college-live-updated"));},{games:fixture(prefix).map(g=>g.id==="900000001"?{...g,state:"post",status:"Final"}:g),sport});
  await mainCard.waitFor({state:"detached"});
  assert.ok(requests.filter(x=>x.includes("/scoreboard")).every(x=>x.includes(sport==="ncaaf"?"/college-football/":"/mens-college-basketball/")));
 }
 assert.ok(await rail.evaluate(e=>e.scrollWidth>e.clientWidth));
 if(width===1440){const pause=ticker.getByRole("button",{name:"Pause automatic scrolling"});await pause.click();assert.ok(await ticker.getByRole("button",{name:"Start automatic scrolling"}).isVisible());}
 else assert.equal(await ticker.getByRole("button",{name:"Pause automatic scrolling"}).count(),0);
 await ticker.getByRole("button",{name:"Scroll scores right"}).click();
 await page.waitForFunction(()=>document.querySelector(".fd-ticker-rail").scrollLeft>10);
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 }
 await page.close();}
const reduced=await browser.newPage({viewport:{width:1440,height:900},reducedMotion:"reduce"});
await reduced.route("https://site.api.espn.com/**",r=>r.fulfill({json:payload("FBS")}));
await reduced.goto("http://127.0.0.1:8123/college-football.html");
await reduced.locator("[data-fd-score-ticker]").getByText("FBS Away 0",{exact:true}).waitFor();
assert.equal(await reduced.getByRole("button",{name:"Pause automatic scrolling"}).count(),0);
assert.equal(await reduced.locator(".fd-ticker-rail").evaluate(e=>e.scrollLeft),0);
await reduced.close();
console.log("Sport-specific public ticker: desktop and mobile layout, live/final/upcoming, arrows, pause and reduced motion passed.");
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
