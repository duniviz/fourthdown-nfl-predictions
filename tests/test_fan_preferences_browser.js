'use strict';
const {chromium}=require('playwright');
const assert=require('node:assert/strict'),fs=require('fs');
const path=process.env.CHROME_PATH||['/usr/bin/google-chrome','/usr/local/bin/google-chrome','/usr/bin/chromium'].find(fs.existsSync);
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:path,args:['--no-sandbox','--disable-dev-shm-usage']});
 for(const width of [390,1440]){
  const page=await browser.newPage({viewport:{width,height:900}});const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  const time=Date.now()+86400000, kick=new Date(time).toISOString(),projection={away_points:23,home_points:27,home_margin:4,total:50};
  const base={kickoff:kick,regular:projection,ml:projection,picks:{regular:{winner:'home'},ml:{winner:'home'}},lines:{home_spread:-3.5}};
  const games=[{...base,id:'test-1',away:'Tennessee',home:'Iowa',away_conference:'SEC',home_conference:'Big Ten'},
    {...base,id:'test-2',away:'Duke',home:'Kansas',away_conference:'ACC',home_conference:'Big 12'}];
  await page.route('**/data/college-football.json*',r=>r.fulfill({json:{season:2099,generated_at:new Date().toISOString(),upcoming:games}}));
  await page.route('**/data/college-basketball.json*',r=>r.fulfill({json:{season:2099,generated_at:new Date().toISOString(),upcoming:games}}));
  for(const [sport,prefix] of [['football','cf'],['basketball','ncaam']]){
   const url='http://127.0.0.1:8123/college-'+sport+'.html';
   await page.goto(url,{waitUntil:'domcontentloaded'});
   await page.locator('.college-matchup').first().waitFor();
   const favorites=page.locator('.fd-favorites-panel');
   await favorites.locator('summary').click();
   await favorites.locator('select').selectOption('Iowa');
   await favorites.getByRole('button',{name:'Add favorite'}).click();
   await favorites.getByRole('button',{name:'Show favorites only'}).click();
   assert.equal(await page.locator('.college-matchup').count(),1);
   await page.locator('#'+prefix+'-conference').selectOption('Big Ten');
   await page.locator('#'+prefix+'-team-search').fill('Iowa');
   await page.reload({waitUntil:'domcontentloaded'});
   await page.locator('.college-matchup').first().waitFor();
   assert.equal(await page.locator('#'+prefix+'-conference').inputValue(),'Big Ten');
   assert.equal(await page.locator('#'+prefix+'-team-search').inputValue(),'Iowa');
   assert.equal(await page.locator('.college-matchup').count(),1);
   assert.match(await page.locator('.fd-favorites-panel summary').innerText(),/Favorite teams \(1\).*Filtered/);
   await page.locator('#'+prefix+'-filter-clear').click();
   assert.equal(await page.locator('.college-matchup').count(),2);
   await page.locator('.college-matchup > summary').first().click();
   assert.match(await page.locator('.college-matchup').first().innerText(),/What the models predict/);
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth+1),true,'no horizontal overflow');
  }
  await page.goto('http://127.0.0.1:8123/index.html',{waitUntil:'domcontentloaded'});
  await page.locator('#fd-nfl-favorites summary').waitFor();
  await page.evaluate(kick=>{
    window.fdScoreboardFeed='ok';
    const team=abbr=>({abbr,name:abbr,score:null});
    window.fdAllGames=[{id:'favorite-test1',date:kick,state:'pre',away:team('GB'),home:team('KC')},
      {id:'favorite-test2',date:kick,state:'pre',away:team('CHI'),home:team('DET')}];
    window.dispatchEvent(new Event('fd-scoreboard-updated'));
  },kick);
  const favorites=page.locator('#fd-nfl-favorites');
  await favorites.locator('summary').click();
  await favorites.locator('select').selectOption('GB');
  await favorites.getByRole('button',{name:'Add favorite'}).click();
  await favorites.getByRole('button',{name:'Show favorites only'}).click();
  assert.equal(await page.locator('#fd-live-board-cards .fd-live-board-card').count(),1);
  assert.match(await page.locator('#fd-live-board-cards').innerText(),/GB/);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth+1),true,'NFL no horizontal overflow');
  assert.deepEqual(errors,[]);
  await page.close();console.log('Fan preferences browsing '+width+'px passed');
 }
 await browser.close();
})().catch(e=>{console.error(e);process.exit(1);});
