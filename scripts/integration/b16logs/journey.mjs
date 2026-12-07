import assert from 'node:assert/strict';
import { createHash, X509Certificate } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const input = JSON.parse(await readFile(process.argv[2], 'utf8'));
const { chromium } = await import(pathToFileURL(resolve(input.root, '.local/browser-check/node_modules/playwright/index.mjs')).href);
const cert = new X509Certificate(await readFile(input.web_cert));
const hash = body => createHash('sha256').update(body).digest('hex');
const spki = createHash('sha256').update(cert.publicKey.export({ type: 'spki', format: 'der' })).digest('base64');
const browser = await chromium.launch({
    executablePath: resolve(input.root, '.local/browser-check/browsers/chromium_headless_shell-1194/chrome-linux/headless_shell'),
    args: [`--ignore-certificate-errors-spki-list=${spki}`, '--no-sandbox'],
});
const save = (name, data) => writeFile(resolve(input.output, name), JSON.stringify(data), { mode: 0o600 });
const fields = ['code', 'error', 'stage', 'task', 'node', 'request'];
try {
    const page = await browser.newPage({ locale: 'en-US' });
    page.setDefaultTimeout(10000);
    const reads = [], errors = [], assets = [];
    page.on('pageerror', error => errors.push(error.name));
    page.on('request', request => {
        if (new URL(request.url()).pathname.endsWith('/logs/tail')) reads.push(request);
    });
    page.on('response', response => {
        const url = new URL(response.url());
        if (url.pathname.startsWith('/assets/')) {
            const observed = response.body().then(body => ({ status: response.status(), sha: hash(body) }));
            // Keep a rejected body read until it can be checked with the other loaded assets.
            observed.catch(() => {});
            assets.push({ name: url.pathname.slice(1), observed });
        }
    });
    const index = await page.goto(input.origin);
    assert.equal(index.status(), 200);
    assert.equal(hash(await index.body()), input.assets['index.html']);
    await page.locator('#live-account').fill('admin');
    await page.locator('#live-password').fill(input.password);
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await page.getByRole('heading', { name: 'Overview', exact: true }).waitFor();
    await page.getByRole('link', { name: 'Activity', exact: true }).first().click();
    await page.getByRole('link', { name: 'Node Logs', exact: true }).click();
    const panel = page.getByRole('region', { name: 'Node Logs', exact: true });
    await panel.getByRole('combobox').selectOption(input.node_id);
    const load = panel.getByRole('button', { name: 'Load Agent logs' });
    const lines = panel.getByRole('spinbutton').first();
    await lines.fill('201');
    assert.ok(await load.isDisabled());
    await lines.fill('50');
    await page.waitForTimeout(3500);
    assert.equal(reads.length, 0, 'read triggered by navigation, selection or limit change');
    const url = input.origin + '/api/v1/nodes/' + input.node_id + '/logs/tail';
    const [reply] = await Promise.all([page.waitForResponse(response => response.url() === url), load.click()]);
    assert.equal(reply.status(), 200);
    assert.equal(reads.length, 1);
    assert.equal(reads[0].method(), 'POST');
    assert.ok(reads[0].headers()['x-csrf-token']);
    assert.deepEqual(reads[0].postDataJSON(), { max_lines: 50, max_bytes: 4096 });
    const dto = await reply.json();
    assert.equal(dto.node_id, input.node_id);
    assert.equal(dto.contract, 'meshstrata.node.logs.v1');
    assert.ok(dto.records.length > 0 && dto.records.length <= 50);
    let size = 0;
    for (const row of dto.records) {
        assert.ok(Object.keys(row).every(key => ['time', 'level', 'msg', ...fields].includes(key)));
        assert.ok(Number.isFinite(Date.parse(row.time)) && ['INFO','DEBUG','WARN','ERROR'].includes(row.level));
        size += Buffer.byteLength(JSON.stringify(row)) + 1;
    }
    assert.ok(size <= 4096);
    const expected = dto.records.map(row => [row.time, row.level, row.msg,
        ...fields.filter(key => row[key]).map(key => key + '=' + row[key])].join(' '));
    await panel.locator('pre').nth(expected.length - 1).waitFor();
    const displayed = (await panel.locator('pre').allTextContents()).map(value => value.trim().replace(/\s+/g, ' '));
    assert.deepEqual(displayed, expected);
    await page.waitForTimeout(3500);
    assert.equal(reads.length, 1, 'unexpected idle refresh');
    assert.equal(errors.length, 0);
    assert.ok(assets.length > 0);
    for (const asset of assets) {
        const value = await asset.observed;
        assert.equal(value.status, 200);
        assert.equal(value.sha, input.assets[asset.name]);
    }
    await save('response.json', dto);
    await save('browser-result.json', { posts: reads.length, idle_before_ms: 3500, idle_after_ms: 3500,
        agent_records_displayed: expected.length, matched_assets: assets.length, invalid_limit_disabled: true });
} finally {
    await browser.close();
}
