import assert from 'node:assert/strict';
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { createHash, X509Certificate } from 'node:crypto';

const input = JSON.parse(await readFile(process.argv[2], 'utf8'));
const { chromium } = await import(pathToFileURL(resolve(input.root, '.local/browser-check/node_modules/playwright/index.mjs')).href);
const locale = await readFile(resolve(input.root, 'controller/web/src/features/subscriptions/locales/en.ts'), 'utf8');
const labels = (await import('data:text/javascript,' + encodeURIComponent(locale))).default.usageLive;
const cert = new X509Certificate(await readFile(input.web_cert));
const spki = createHash('sha256').update(cert.publicKey.export({ type: 'spki', format: 'der' })).digest('base64');
const usagePath = '/api/v1/subscriptions/' + input.expected.subscription_id + '/usage/query';
const requests = [], assets = [], jobs = [], errors = [], external = [], secrets = [input.password];
const bounds = {};
let browser, context, page, failure, phase = 'login', dto;
const save = (name, value) => writeFile(resolve(input.output, name), JSON.stringify(value, null, 2), { mode: 0o600 });
const track = promise => { promise.catch(() => {}); jobs.push(promise); };
const count = value => BigInt(value).toLocaleString('en-US');
const bytes = value => count(value) + ' B';

try {
    await mkdir(input.output, { recursive: true, mode: 0o700 });
    browser = await chromium.launch({
        headless: true,
        executablePath: resolve(input.root, '.local/browser-check/browsers/chromium_headless_shell-1194/chrome-linux/headless_shell'),
        args: ['--no-sandbox', `--ignore-certificate-errors-spki-list=${spki}`],
    });
    context = await browser.newContext({ locale: 'en-US', viewport: { width: 1280, height: 1000 } });
    await context.route('**/*', async route => {
        const url = new URL(route.request().url());
        if (url.protocol.startsWith('http') && url.origin !== input.origin) {
            external.push(url.hostname);
            await route.abort();
        } else await route.continue();
    });
    page = await context.newPage();
    page.setDefaultTimeout(20000);
    page.on('pageerror', error => errors.push(error.name));
    page.on('request', request => {
        const url = new URL(request.url());
        if (!url.pathname.includes('/usage')) return;
        assert.equal(url.pathname, usagePath);
        requests.push(request);
    });
    page.on('response', response => {
        const url = new URL(response.url());
        if (url.pathname.startsWith('/assets/')) track((async () => {
            const digest = createHash('sha256').update(await response.body()).digest('hex');
            assert.equal(response.status(), 200);
            assert.equal(digest, input.assets[url.pathname.slice(1)]);
            assets.push({ path: url.pathname, sha256: digest, status: response.status() });
        })());
    });
    const index = await page.goto(input.origin + '/');
    assert.equal(createHash('sha256').update(await index.body()).digest('hex'), input.assets['index.html']);
    await page.locator('#live-account').fill('admin');
    await page.locator('#live-password').fill(input.password);
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await page.getByRole('heading', { name: 'Overview', exact: true }).waitFor();
    phase = 'normal_subscriptions_sidebar';
    await page.getByRole('link', { name: 'Subscriptions', exact: true }).first().click();
    await page.getByRole('link', { name: input.subscription_name, exact: true }).click();
    const panel = page.getByRole('region', { name: labels.title, exact: true });
    const query = panel.getByRole('button', { name: labels.query, exact: true });
    await query.waitFor();
    await panel.getByText(labels.notQueried, { exact: true }).waitFor();
    phase = 'idle_before_explicit_click';
    bounds.idle_before_start = Date.now() / 1000;
    await page.waitForTimeout(3500);
    bounds.idle_before_end = Date.now() / 1000;
    assert.equal(requests.length, 0, 'navigation/idle unexpectedly queried usage');
    phase = 'one_explicit_Query_Usage';
    const reply = page.waitForResponse(response => new URL(response.url()).pathname === usagePath);
    bounds.click_at = Date.now() / 1000;
    await query.click();
    const response = await reply;
    assert.equal(response.status(), 200);
    assert.match(response.headers()['cache-control'] || '', /no-store/);
    dto = await response.json();
    bounds.response_at = Date.now() / 1000;
    assert.equal(requests.length, 1);
    const request = requests[0], body = request.postDataJSON();
    assert.equal(request.method(), 'POST');
    assert.deepEqual(Object.keys(body), ['request_id']);
    assert.match(body.request_id, /^usageq_[a-f0-9]{32}$/);
    assert.ok(request.headers()['x-csrf-token']);
    assert.equal(dto.request_id, body.request_id);
    assert.equal(dto.subscription_id, input.expected.subscription_id);
    assert.equal(dto.subscription_revision, input.expected.subscription_revision);
    assert.equal(dto.desired_revision, input.expected.desired_revision);
    assert.equal(dto.state, input.expected.state);
    assert.equal(dto.coverage, input.expected.coverage);
    await panel.locator('.usage-snapshot').waitFor();
    await panel.getByText(dto.started_at, { exact: false }).waitFor();
    for (const wanted of input.expected.entries) {
        const actual = dto.entries.find(row => row.entry_id === wanted.entry_id);
        assert.ok(actual);
        const row = panel.locator('tbody tr').filter({ hasText: wanted.entry_id });
        assert.equal(await row.count(), 1);
        const text = await row.innerText();
        for (const id of [wanted.node_id, wanted.identity_id, wanted.route.id]) assert.ok(text.includes(id));
        const cells = row.locator('td');
        await cells.nth(0).getByText(labels.availability[actual.state], { exact: false }).waitFor();
        const expectedCells = actual.state === 'available'
            ? [count(actual.active_connections), bytes(actual.active_uploaded_bytes), bytes(actual.active_downloaded_bytes)]
            : [labels.unavailable, labels.unavailable, labels.unavailable];
        for (let i = 0; i < expectedCells.length; i++) assert.equal((await cells.nth(i + 1).innerText()).trim(), expectedCells[i]);
        if (wanted.offline) assert.ok(text.includes('offline'));
    }
    const totals = panel.getByRole('region', { name: labels.totals, exact: true });
    const expectedTotals = dto.totals ? [count(dto.totals.active_connections), bytes(dto.totals.active_uploaded_bytes),
        bytes(dto.totals.active_downloaded_bytes), bytes(dto.totals.active_total_bytes)] : Array(4).fill(labels.unavailable);
    assert.deepEqual((await totals.locator('dd').allTextContents()).map(s => s.trim()), expectedTotals);
    const history = panel.getByRole('region', { name: labels.historyTitle, exact: true });
    assert.deepEqual((await history.locator('dd').allTextContents()).map(s => s.trim()), Array(3).fill(labels.unavailable));
    assert.deepEqual(dto.history, { uploaded_bytes: null, downloaded_bytes: null, connections_established: null });
    phase = 'idle_after_snapshot';
    bounds.idle_after_start = Date.now() / 1000;
    await page.waitForTimeout(3500);
    bounds.idle_after_end = Date.now() / 1000;
    assert.equal(requests.length, 1, 'usage automatically sampled after completion');
    await Promise.all(jobs);
    assert.deepEqual(errors, []);
    assert.deepEqual(external, []);
    await page.screenshot({ path: resolve(input.output, 'usage.png'), fullPage: true });
} catch (error) {
    process.exitCode = 1;
    failure = { first_step: phase, type: error.name };
    await writeFile(resolve(input.output, 'private-error.txt'), String(error.stack), { mode: 0o600 });
} finally {
    if (context) for (const cookie of await context.cookies()) secrets.push(cookie.value);
    await Promise.allSettled(jobs);
    if (dto) await save('response.json', dto);
    await save('private-secrets.json', secrets);
    await save('browser-result.json', { result: failure ? 'fail' : 'pass', failure, bounds,
        usage_requests: requests.length, served_assets: assets, errors, external_requests: external });
    await browser?.close();
    console.log(JSON.stringify({ result: failure ? 'fail' : 'pass', phase }));
}
