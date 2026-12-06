// Run after assembling with GA4_MEASUREMENT_ID=G-TEST123.
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { readFile, stat } from 'node:fs/promises';
import { resolve, sep, extname } from 'node:path';
import { chromium } from 'playwright';

const root = resolve(import.meta.dirname, '../../.site-build');
const server = createServer(async (req, res) => {
  try {
    const url = new URL(req.url, 'http://localhost');
    let path = resolve(root, '.' + url.pathname.replace(/^\/declarack/, ''));
    if (path !== root && !path.startsWith(root + sep)) throw new Error('Outside fixture');
    if ((await stat(path)).isDirectory()) path += '/index.html';
    const types = { '.html': 'text/html', '.js': 'application/javascript', '.css': 'text/css', '.svg': 'image/svg+xml' };
    res.setHeader('Content-Type', types[extname(path)] || 'application/octet-stream');
    res.end(await readFile(path));
  } catch { res.writeHead(404).end(); }
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const base = `http://127.0.0.1:${server.address().port}/declarack/`;
const browser = await chromium.launch({ headless: true });
try {
  const context = await browser.newContext();
  let googleLoads = 0;
  await context.route(/https:\/\/(www\.googletagmanager\.com|[^/]*google-analytics\.com)\//, async route => {
    googleLoads++;
    await route.fulfill({ contentType: 'application/javascript', body: '' });
  });
  const page = await context.newPage();
  await page.goto(base + '?utm_source=launch&secret=private-query');
  await page.waitForFunction(() => Array.from(window.dataLayer || []).some(x => x[1] === 'page_view'));
  await page.waitForFunction(() => !!document.querySelector('script[src^="https://www.googletagmanager.com/"]'));
  const initialCommands = await page.evaluate(() => Array.from(window.dataLayer, x => Array.from(x)));
  assert.equal(initialCommands[0][0], 'consent');
  assert.equal(initialCommands[0][1], 'default');
  assert.deepEqual(initialCommands[0][2], {
    analytics_storage: 'denied', ad_storage: 'denied',
    ad_user_data: 'denied', ad_personalization: 'denied',
  });
  assert.ok(initialCommands.findIndex(x => x[0] === 'config') > 0);
  await page.getByRole('button', { name: 'Reject analytics cookies', exact: true }).click();
  assert.equal(await page.evaluate(() => window['ga-disable-G-TEST123']), false);
  assert.ok(!(await context.cookies()).some(x => x.name.startsWith('_ga')));
  await page.reload();
  await page.waitForFunction(() => Array.from(window.dataLayer || []).some(x => x[1] === 'page_view'));
  assert.equal(await page.getByRole('button', { name: 'Allow analytics cookies', exact: true }).isVisible(), false);
  assert.equal(await page.evaluate(() => Array.from(window.dataLayer)[0][2].analytics_storage), 'denied');
  await page.getByRole('button', { name: 'Analytics preferences', exact: true }).click();
  await page.getByRole('button', { name: 'Allow analytics cookies', exact: true }).click();
  assert.ok(await page.evaluate(() => Array.from(window.dataLayer).some(x => x[0] === 'consent' && x[1] === 'update' && x[2].analytics_storage === 'granted')));
  const firstView = await page.evaluate(() => Array.from(window.dataLayer).find(x => x[1] === 'page_view')[2]);
  assert.match(firstView.page_location, /utm_source=launch/);
  assert.doesNotMatch(firstView.page_location, /private-query|secret/);
  await page.locator('a[href="docs/"]').first().evaluate(anchor => { anchor.addEventListener('click', event => event.preventDefault(), { once: true }); anchor.click(); });
  await page.waitForFunction(() => Array.from(window.dataLayer).some(x => x[1] === 'documentation_clicked'));
  await page.goto(base + 'docs/');
  await page.waitForFunction(() => Array.from(window.dataLayer || []).some(x => x[1] === 'page_view'));
  await page.locator('a[href="start/quickstart/"]').first().evaluate(anchor => { anchor.addEventListener('click', event => event.preventDefault(), { once: true }); anchor.click(); });
  await page.waitForFunction(() => Array.from(window.dataLayer).some(x => x[1] === 'installation_clicked'));
  await page.goto(base);

  await page.locator('a[href="demo/"]').first().click();
  await page.getByRole('button', { name: 'Reset demo', exact: true }).waitFor();
  await page.waitForFunction(() => Array.from(window.dataLayer || []).some(x => x[1] === 'demo_opened'));
  await page.evaluate(() => { location.hash = '#/private-target/services/private-resource?password=private-value'; });
  await page.waitForFunction(() => Array.from(window.dataLayer).some(x => x[1] === 'demo_navigation' && x[2]?.demo_section === 'services'));
  const payload = await page.evaluate(() => JSON.stringify(window.dataLayer, (_key, value) => Object.prototype.toString.call(value) === '[object Arguments]' ? Array.from(value) : value));
  assert.doesNotMatch(payload, /private-target|private-resource|private-value/);
  const before = await page.evaluate(() => window.dataLayer.length);
  await page.evaluate(() => { location.hash = '#/another-target/services/another-resource'; });
  await page.waitForTimeout(100);
  assert.equal(await page.evaluate(() => window.dataLayer.length), before, 'Resource navigation does not duplicate section page views');
  await page.evaluate(() => { document.cookie = '_ga=fixture;path=/declarack/'; });
  await page.getByRole('button', { name: 'Analytics preferences', exact: true }).click();
  await page.getByRole('button', { name: 'Reject analytics cookies', exact: true }).click();
  assert.equal(await page.evaluate(() => window['ga-disable-G-TEST123']), false);
  assert.equal(await page.evaluate(() => Array.from(window.dataLayer).filter(x => x[0] === 'consent').at(-1)[2].analytics_storage), 'denied');
  await page.getByRole('button', { name: 'Analytics preferences', exact: true }).click();
  await page.getByRole('button', { name: 'Turn off all analytics', exact: true }).click();
  assert.ok(!(await context.cookies()).some(x => x.name === '_ga'));
  assert.equal(await page.evaluate(() => window['ga-disable-G-TEST123']), true);
  const stoppedLength = await page.evaluate(() => window.dataLayer.length);
  await page.evaluate(() => { location.hash = '#/private-target/volumes/secret'; });
  await page.waitForTimeout(100);
  assert.equal(await page.evaluate(() => window.dataLayer.length), stoppedLength);
  const loadsBeforeOptOutNavigation = googleLoads;
  await page.goto(base + 'docs/start/quickstart/');
  assert.equal(await page.evaluate(() => window.dataLayer.length), 0);
  assert.equal(googleLoads, loadsBeforeOptOutNavigation);
  // Preserve legacy full rejection, even though the new model has cookie-only rejection.
  await page.evaluate(() => localStorage.setItem('declarack-public-analytics', 'denied'));
  await page.reload();
  assert.equal(await page.evaluate(() => window.dataLayer.length), 0);
  assert.equal(googleLoads, loadsBeforeOptOutNavigation);
  // A returning cookie opt-in still sets denied defaults before granting storage.
  await page.evaluate(() => localStorage.setItem('declarack-public-analytics', 'granted'));
  await page.reload();
  await page.waitForFunction(() => Array.from(window.dataLayer || []).some(x => x[1] === 'page_view'));
  const returning = await page.evaluate(() => Array.from(window.dataLayer, x => Array.from(x)));
  assert.equal(returning[0][2].analytics_storage, 'denied');
  assert.equal(returning[1][1], 'update');
  assert.equal(returning[1][2].analytics_storage, 'granted');
  console.log('Passed: denied defaults before config, pre-choice/cookie-rejected events, grant updates, public landing/demo/docs, sanitized events, deduplication, cookie cleanup, full opt-out and legacy rejection persistence.');
} finally {
  await browser.close();
  await new Promise(resolve => server.close(resolve));
}
