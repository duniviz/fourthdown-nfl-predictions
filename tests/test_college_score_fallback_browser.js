"use strict";
const assert=require("node:assert/strict"),fs=require("fs"),{chromium}=require("playwright");
const executablePath=process.env.CHROME_PATH||["/usr/bin/google-chrome","/usr/bin/chromium"].find(fs.existsSync);
const kickoff=new Date(Date.now()+86400000).toISOString();
const observed_at=new Date(Date.now()-600000).toISOString();
// Miami–Utah reported on mobile: rounding the regular score to 29–30
// would turn the actual projected Over 59.5 into Under 59.5.
const g={id:"401874299",home:"Utah",away:"Miami",kickoff,
  home_conference:"Big 12",away_conference:"ACC",
  regular:{home_margin:1.01,total:59.77,home_points:30.4,away_points:29.4},
  ml:{home_margin:1.04,total:63.94,home_points:32.5,away_points:31.4},
  lines:{},display_lines:{display_only:true,source:"DraftKings last saved quote",observed_at,home_spread:1.5,total:59.5},
  picks:{regular:{winner:"home",spread:"home",total:"over"},ml:{winner:"home",spread:"home",total:"over"}}};
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath,args:["--no-sandbox","--disable-dev-shm-usage"]});
 try{
  for(const sport of ["football","basketball"])for(const width of [320,360,390,412,768,1440]){
   const page=await browser.newPage({viewport:{width,height:900}});
   await page.route("https://site.api.espn.com/**",r=>r.abort());
   await page.route("https://a.espncdn.com/**",r=>r.abort());
   await page.route("**/data/college-"+sport+".json*",r=>r.fulfill({json:{season:2099,generated_at:observed_at,upcoming:[g]}}));
   await page.goto("http://127.0.0.1:8123/college-"+sport+".html",{waitUntil:"domcontentloaded"});
   const card=page.locator(".college-matchup").first();
   await card.locator(":scope > summary").click();
   const regular=card.locator(".college-score-regular");
   await regular.getByText("No whole-number score fits the forecast",{exact:true}).waitFor();
   assert.equal(await regular.locator(".college-score-estimate b").allTextContents().then(x=>x.join("|")),"Utah by 1.01|59.77");
   const boxes=await regular.locator(".college-score-estimate").evaluateAll(rows=>rows.map(r=>{
    const label=r.querySelector("span"),value=r.querySelector("b"),a=label.getBoundingClientRect(),b=value.getBoundingClientRect();
    return {labelH:a.height,labelLine:parseFloat(getComputedStyle(label).lineHeight),valueBelow:b.top>=a.bottom-1,labelWidth:a.width,valueFits:value.scrollWidth<=value.clientWidth+1};
   }));
   assert.ok(boxes.every(b=>b.labelH<=b.labelLine*2+1&&b.labelWidth>=75&&b.valueBelow&&b.valueFits),sport+" "+width+" fallback must be readable: "+JSON.stringify(boxes));
   assert.equal(await card.locator(".college-score-ml .college-score-team b").allTextContents().then(x=>x.join("|")),"31|33");
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),"no horizontal page overflow");
   if(sport==="football"&&width===390&&process.env.SCREENSHOT)await regular.screenshot({path:process.env.SCREENSHOT});
   await page.close();
   console.log(sport+" "+width+"px score fallback passed");
  }
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
