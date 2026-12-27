const {chromium} = require('playwright');
const assert = require('node:assert/strict');
(async () => {
  const browser = await chromium.launch({headless: true, executablePath: process.env.CHROME_PATH || '/usr/bin/google-chrome', args: ['--no-sandbox']});
  for (const width of [400, 1440]) {
    const page = await browser.newPage({viewport: {width, height: 1000}});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.route('https://site.api.espn.com/**', route => route.fulfill({json: {events: []}}));
    await page.goto('http://127.0.0.1:8123/index.html', {waitUntil: 'domcontentloaded'});
    await page.waitForSelector('#fd-desk-edges');
    assert.equal(await page.locator('#fd-desk-games').evaluate(el=>el.open),true, 'Games should lead the page expanded');
    assert.equal(await page.locator('#fd-desk-edges').evaluate(el=>el.open),false, 'Best edges should start collapsed');
    await page.locator('#fd-desk-edges').evaluate(el=>{el.open=true;});
    await page.waitForFunction(() => {
      const text = document.querySelector('#fd-bb-table')?.innerText || '';
      return !/Loading/.test(text);
    });
    const table = await page.locator('#fd-bb-table').innerText();
    const hasCurrentPicks = /Under|Over|to win/.test(table);
    if (hasCurrentPicks) {
      assert.match(table, /Official pick · current model/);
      assert.match(table, /ML projection, research/);
    }
    assert.equal(await page.locator('#fd-bb-results').count(),0);
    assert.equal(await page.locator('#tracking').isVisible(),false);
    assert.equal(await page.locator('#model-v2').isVisible(),false);
    assert.equal(await page.locator('a[href*="model-lab.html"],a[href*="pipeline-health.html"],a[href*="history.html"],a[href*="results.html"]').count(),0);

    assert.equal(await page.locator('[data-fd-bb-tab="all"]').getAttribute('aria-selected'),'true');
    assert.equal(await page.locator('#fd-desk-more').count(),0);
    assert.equal(await page.locator('#fd-desk-research').evaluate(el=>el.open),false);
    if (hasCurrentPicks) {
      const add=page.locator('#fd-bb-table [data-fd-add-slip]').first();
      await add.waitFor({state:'visible'});
      await add.click();
      assert.match(await page.locator('#fd-desk-slip-count').innerText(),/1 saved/);
      await page.locator('.fd-desk-slip-link').click();
      await page.waitForURL(/bets.html#bet-slip/);
      await page.waitForFunction(()=>document.querySelectorAll('#bet-slip .bet-slip-item').length===1);
      assert.match(await page.locator('#bet-slip').innerText(),/odds not saved/);
    }
    await page.goto('http://127.0.0.1:8123/index.html',{waitUntil:'domcontentloaded'});
    await page.waitForSelector('#fd-desk-edges');
    assert.equal(await page.locator('#fd-desk-games').evaluate(node => node.open), true, 'Games should be expanded on first load');
    assert.equal(await page.locator('#fd-desk-edges').evaluate(node => node.open), false, 'Best edges should be collapsed on first load');
    await page.locator('#fd-desk-edges').evaluate(node=>{node.open=true;});
    await page.waitForFunction(()=>!/Loading/.test(document.querySelector('#fd-bb-table')?.innerText||''));
    await page.locator('[data-fd-bb-tab="props"]').click();
    await page.waitForFunction(() => {
      const text = document.querySelector('#fd-bb-table')?.innerText || '';
      return !/Loading/.test(text);
    });
    await page.waitForFunction(() => document.querySelector('#fd-desk-games') && document.querySelector('#fd-desk-edges'));
    const nav = page.locator('header .fd-public-sports');
    assert.deepEqual(await nav.locator('a').allTextContents(),['NFL','NCAAF','NCAAM','NFL Props']);
    assert.equal(await nav.isVisible(),true);
    assert.equal(await page.locator('header #fd-view-choice,header #fd-freshness-badge,.fd2-bottom').count(),0);
    assert.equal(await page.locator('main #fd-view-choice').isVisible(),true);
    assert.equal(await page.locator('main #fd-freshness-badge').isVisible(),true);
    const quick = page.locator('main .fd-public-nfl-local nav');
    assert.doesNotMatch(await quick.innerText(), /Player Props|How to read/);
    assert.equal(new Set(await nav.locator('a').evaluateAll(links=>links.map(a=>a.offsetTop))).size,1,'sports and Props stay on the same row');
    await page.locator('#fd-desk-games').evaluate(node => { node.open = false; });
    const gamesLink = quick.locator('a[href="index.html#fd-slate-pulse"]');
    await gamesLink.click();
    await page.waitForFunction(() => location.hash === '#fd-slate-pulse' && document.getElementById('fd-desk-games')?.open === true);
    assert.equal(await page.locator('#fd-slate-pulse').isVisible(), true, 'Games link should reveal the Game Day Scoreboard');
    assert.equal(await page.locator('#scoreboard').isHidden(), true, 'The full game list stays collapsed until requested');
    await page.goto('http://127.0.0.1:8123/bets.html', {waitUntil: 'domcontentloaded'});
    await page.waitForSelector('#bet-cards');
    assert.deepEqual(await page.locator('header .fd-public-sports a').allTextContents(),['NFL','NCAAF','NCAAM','NFL Props']);
    await page.waitForFunction(()=>!document.querySelector('#bet-cards')?.innerText.includes('Loading player projections'));
    const cards=page.locator('#bet-cards .fd-compact-prop .fd-compact-ml');
    if (await page.locator('#bet-cards .bet-card').count()) {
      assert.ok(await cards.count()>0, 'yard cards keep a distinct ML projection');
      assert.match(await cards.first().innerText(), /ML model/);
      assert.equal(await cards.first().locator('strong').evaluate(el=>el.scrollWidth<=el.clientWidth&&getComputedStyle(el).whiteSpace==='nowrap'),true);
    }
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), true, 'overflow ' + width);
    assert.deepEqual(errors, []);
    await page.close();
    console.log('Betting board browser', width, 'passed');
  }
  await browser.close();
})().catch(error => { console.error(error); process.exit(1); });
