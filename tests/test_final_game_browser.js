const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('fs');

(async () => {
  const executablePath = ['/usr/bin/google-chrome','/usr/bin/chromium','/usr/bin/chromium-browser'].find(p=>fs.existsSync(p));
  const browser = await chromium.launch({headless:true,executablePath,args:['--no-sandbox','--disable-dev-shm-usage']});
  const page = await browser.newPage({viewport:{width:390,height:844}});
  const errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  const lock={game_id:'2026_11_ARI_KC',away:'ARI',home:'KC',kickoff_utc:'2026-11-22T18:00:00Z',
    forecast_at_utc:'2026-11-22T17:28:22Z',captured_at_utc:'2026-11-22T17:30:02Z',lock_status:'official',
    projected_away_score:16,projected_home_score:28.8,projected_margin_home:12.83,
    dk_home_spread:-15.5,dk_total:40.5,dk_at_utc:'2026-11-22T17:29:36Z',
    game_ml_shadow:{markets:{game_total:{candidate:43.91},game_margin_home:{candidate:10.23}}}};
  const atl = {...lock,game_id:'2026_14_ATL_CLE',away:'ATL',home:'CLE',
    kickoff_utc:'2026-12-13T18:00:00Z',forecast_at_utc:'2026-12-13T16:05:39Z',
    captured_at_utc:'2026-12-13T17:30:00Z',dk_at_utc:'2026-12-13T17:18:14Z',
    dk_home_spread:-3,dk_total:37.5,projected_margin_home:6.11,projected_total:40.01};
  atl.game_ml_card_evidence=Object.fromEntries(['game_margin_home','game_total'].map(k=>[k,{
    game_id:atl.game_id,player_id:'GAME',market:k,kickoff_utc:atl.kickoff_utc,
    source_forecast_at_utc:atl.forecast_at_utc,generated_at_utc:'2026-12-13T16:06:33Z',
    published_at_utc:'2026-12-13T16:07:02Z',selected:{model:'current'},
    predictions:{current:k==='game_total'?40.353:8.52}
  }]));
  await page.route('**/data/game-official-pregame-locks.json*',route=>route.fulfill({json:{records:[lock,atl]}}));
  await page.route('**/data/player-history.json*',route=>route.fulfill({json:{players:[]}}));
  const loaded=page.waitForResponse(response=>response.url().includes('/data/live-v2.json?ts='),{timeout:60000});
  await page.goto('http://127.0.0.1:8123/index.html',{waitUntil:'domcontentloaded'});
  await loaded;
  await page.evaluate(()=>window.dispatchEvent(new CustomEvent('fd-open-matchup',{detail:{
    id:'fixture',state:'post',date:'2026-11-22T18:00:00Z',away:{abbr:'ARI',score:7},home:{abbr:'KC',score:34}
  }})));
  await page.waitForSelector('#fd-modal.open .fd-final-result',{timeout:30000});
  const text=await page.locator('#fd-modal .fd-final-result').innerText();
  assert.match(text,/ARI 16 · KC 29/);
  assert.match(text,/ARI 17 · KC 27/);
  assert.match(text,/Saved DK spread: KC -15\.5/);
  assert.equal((text.match(/ATS: ARI \+15\.5 · MISS/g)||[]).length,2);
  assert.match(text,/Total: 40\.5/);
  assert.equal((text.match(/O\/U: OVER 40\.5 · HIT/g)||[]).length,2);
  assert.match(text,/Final score/i);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1),true);
  await page.evaluate(()=>window.dispatchEvent(new CustomEvent('fd-open-matchup',{detail:{
    id:'ml-fixture',state:'in',date:'2026-12-13T18:00:00Z',away:{abbr:'ATL',score:7},home:{abbr:'CLE',score:10}
  }})));
  await page.waitForFunction(()=>document.getElementById('fd-modal-body')?.textContent?.includes('ATL @ CLE'));
  const live=await page.locator('#fd-modal .fd-detail-primary').innerText();
  assert.match(live,/ML MODEL/i);
  assert.match(live,/OVER 37\.5/i);
  assert.doesNotMatch(live,/ML (margin|total) not published/);
  assert.deepEqual(errors,[]);
  await browser.close();
  console.log('Finished game comparison browser check passed');
})().catch(error=>{console.error(error);process.exit(1)});
