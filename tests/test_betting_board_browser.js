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
    const nav = page.locator('.fd2-links');
    assert.doesNotMatch(await nav.innerText(), /Edges|More/);
    assert.match(await nav.innerText(), /Games/);
    assert.match(await nav.innerText(), /Props/);
    assert.doesNotMatch(await nav.innerText(), /Results|Model Lab|Pipeline Health/);
    const toolsNav = page.locator('.fd2-tools');
    assert.doesNotMatch(await toolsNav.innerText(), /Model Lab|Pipeline Health/);
    assert.match(await toolsNav.innerText(), /How to read/);
    if (width === 400) {
      assert.equal(await nav.evaluate(node => getComputedStyle(node).display), 'flex', 'mobile navigation should be in the header');
      assert.equal(await page.locator('.fd2-bottom').evaluate(node => getComputedStyle(node).display), 'none', 'fixed bottom navigation should be hidden');
    }
    if (width === 1440) assert.equal(await page.locator('.fd2-bottom').evaluate(node => getComputedStyle(node).display), 'none');
    await page.locator('#fd-desk-games').evaluate(node => { node.open = false; });
    const gamesLink = nav.locator('a[href="index.html#fd-slate-pulse"]');
    await gamesLink.click();
    await page.waitForFunction(() => location.hash === '#fd-slate-pulse' && document.getElementById('fd-desk-games')?.open === true);
    assert.equal(await page.locator('#fd-slate-pulse').isVisible(), true, 'Games link should reveal the Game Day Scoreboard');
    assert.equal(await page.locator('#scoreboard').isHidden(), true, 'The full game list stays collapsed until requested');
    await page.goto('http://127.0.0.1:8123/bets.html', {waitUntil: 'domcontentloaded'});
    await page.waitForSelector('#bet-cards');
    if (await page.locator('#bet-cards .fd-bet-ml-projection').count()) {
      assert.match(await page.locator('#bet-cards .fd-bet-ml-projection').first().innerText(), /ML projection, research/);
    }
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), true, 'overflow ' + width);
    assert.deepEqual(errors, []);
    await page.close();
    console.log('Betting board browser', width, 'passed');
  }
  await browser.close();
})().catch(error => { console.error(error); process.exit(1); });
