// SPDX-FileCopyrightText: 2026 OnToGraPh contributors
// SPDX-License-Identifier: MIT
// Exercise the published pages against a loopback checkout with synthetic article data.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright-core');

const origin = new URL(process.argv[2]);
assert.equal(origin.hostname, '127.0.0.1');
const scripts = fs.readFileSync(path.join(__dirname, '../../site/research-room/index.php'), 'utf8')
  .match(/<script src="\.\/[^"]+" defer><\/script>/g);
assert.equal(scripts.length, 2);

async function checkFinance(page, locale) {
  await page.goto(new URL(locale === 'en' ? '/weights/' : '/weights/zh/', origin).href);
  for (const scenario of ['initial', 'corroborated', 'missing', 'disputed', 'complete']) {
    await page.selectOption('#scenario', scenario);
    await page.locator('#result').waitFor({ state: 'visible' });
    for (const kind of ['model', 'report']) {
      const expected = new URL('/weights/' + scenario + '-' + kind + '.json', origin);
      const actual = await page.locator('#' + kind).evaluate(link => link.href);
      assert.equal(actual, expected.href);
      const response = await page.request.get(actual);
      assert.equal(response.status(), 200);
      assert.ok(Object.keys(await response.json()).length);
    }
  }
}

async function checkFinanceNavigation(page, locale) {
  const entry = new URL(locale === 'en' ? '/weights/' : '/weights/zh/', origin).href;
  const sharedMenu = '<nav class="site-locales"><a href="/weights/" hreflang="en">EN</a>' +
    '<a href="/weights/zh/" hreflang="zh-Hans">简体中文</a></nav>';
  await page.route(entry, async route => {
    const response = await route.fetch();
    const html = await response.text();
    const body = html.replace(/<a id="language"[^>]*>[^<]*<\/a>/, sharedMenu);
    assert.ok(body.includes('class="site-locales"'));
    await route.fulfill({ response, body });
  });
  await page.goto(entry);
  await page.selectOption('#scenario', 'complete');
  await page.locator('#result').waitFor({ state: 'visible' });
  assert.match(await page.locator('#report').getAttribute('href'), /complete-report\.json$/);
  for (const link of await page.locator('.site-locales a[hreflang]').all()) {
    assert.equal(new URL(await link.evaluate(a => a.href)).searchParams.get('scenario'), 'complete');
  }
  await page.unroute(entry);
}

async function checkReader(page, locale) {
  const title = locale === 'en' ? 'Library' : '图书馆';
  const heading = locale === 'en' ? 'Catalogue' : '目录';
  const markup = '<h2 id="entry">' + heading + '</h2><table><tr><td>12</td></tr></table>' +
    '<p><a href="#entry">Section</a> <a href="https://example.org/">Reference</a></p>';
  const article = { title, zhTitle: title, html: markup, zhHtml: markup };
  const entry = new URL('/research-room/fixture-' + locale, origin).href;
  await page.route(entry, route => route.fulfill({
    contentType: 'text/html; charset=utf-8',
    body: '<html lang="' + locale + '"><main id="research-room"></main>' +
      '<script id="room-data" type="application/json">' + JSON.stringify([article]) + '</script>' +
      scripts.join('\n') + '</html>'
  }));
  await page.goto(entry);
  await page.locator('.rr-prose td').waitFor();
  assert.equal(await page.locator('.rr-prose').getAttribute('lang'), locale);
  assert.equal(await page.locator('.rr-title').textContent(), title);
  assert.equal(await page.locator('.rr-prose h2').textContent(), heading);
  assert.equal(await page.locator('.rr-prose td').textContent(), '12');
  assert.equal(await page.getByText('Section', { exact: true }).getAttribute('href'), '#rr-section-0');
  await page.getByRole('button', { name: /^(Sources|来源) \(1\)$/ }).click();
  assert.equal(await page.locator('.rr-sources a:visible').getAttribute('href'), 'https://example.org/');
}

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN });
  try {
    const page = await browser.newPage();
    for (const locale of ['en', 'zh-Hans']) {
      const zh = locale === 'zh-Hans';
      await page.goto(new URL(zh ? '/demo/zh/' : '/demo/', origin).href);
      assert.equal(await page.locator('html').getAttribute('lang'), locale);
      await page.locator(zh ? 'a[href="/pilot/zh/"]' : 'a[href="/pilot/"]').first().click();
      await page.locator('h1').first().waitFor();
      await page.goto(new URL((zh ? '/zh' : '') + '/journey/personal-library/', origin).href);
      const modelUrl = await page.locator('a[download][href="/guide/personal-library.json"]').evaluate(a => a.href);
      const starter = await page.request.get(modelUrl);
      assert.equal(starter.status(), 200);
      assert.ok((await starter.json()).nodes.length);
      await checkFinance(page, locale);
      await checkFinanceNavigation(page, locale);
      await checkReader(page, locale);
      console.log(locale + ': five Finance scenarios and the synthetic research article passed');
    }
    if (process.argv[3]) {
      const studio = new URL(process.argv[3]);
      assert.equal(studio.hostname, '127.0.0.1');
      await page.goto(studio.href);
      await page.locator('#open-modeler').waitFor({state: 'attached'});
      await page.goto(new URL('/governance', studio).href);
      await page.getByRole('heading', {name: 'Aurora 21', exact: true}).first().waitFor();
      await page.locator('#sql-tab').click();
      await page.locator('#panel-sql').waitFor();
      console.log('Both Studio views and SQL navigation passed.');
    }
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
