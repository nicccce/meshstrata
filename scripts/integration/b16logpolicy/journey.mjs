import assert from 'node:assert/strict';
import { createHash, X509Certificate } from 'node:crypto';
import { readFile, writeFile, access } from 'node:fs/promises';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const input = JSON.parse(await readFile(process.argv[2], 'utf8'));
const { chromium } = await import(pathToFileURL(resolve(input.root, '.local/browser-check/node_modules/playwright/index.mjs')).href);
const locale = await readFile(resolve(input.root, 'controller/web/src/features/settings/locales/en.ts'), 'utf8');
const labels = (await import('data:text/javascript,' + encodeURIComponent(locale))).default.logPolicy;
const hash = value => createHash('sha256').update(value).digest('hex');
const cert = new X509Certificate(await readFile(input.web_cert));
const spki = hash(cert.publicKey.export({ type: 'spki', format: 'der' }));
const spkiBase64 = Buffer.from(spki, 'hex').toString('base64');
const save = (name, data) => writeFile(resolve(input.output, name), JSON.stringify(data, null, 2), { mode: 0o600 });
const settings = '/api/v1/settings/logs';
const requests = [], jobs = [], assets = [], errors = [], external = [], receipts = [];
let browser, context, page, phase = 'HTTPS_login', dto, failure, authenticated = false, reusedSession = false;

try {
    browser = await chromium.launch({
        executablePath: resolve(input.root, '.local/browser-check/browsers/chromium_headless_shell-1194/chrome-linux/headless_shell'),
        headless: true, args: ['--no-sandbox', `--ignore-certificate-errors-spki-list=${spkiBase64}`],
    });
    try { await access(input.session_file); reusedSession = true; } catch {}
    context = await browser.newContext({ locale: 'en-US', viewport: { width: 1400, height: 1100 },
        ...(reusedSession ? { storageState: input.session_file } : {}) });
    await context.route('**/*', async route => {
        const url = new URL(route.request().url());
        if (url.protocol.startsWith('http') && url.origin !== input.origin) {
            external.push(url.hostname); await route.abort();
        } else await route.continue();
    });
    page = await context.newPage();
    page.setDefaultTimeout(15000);
    page.on('pageerror', error => errors.push(error.name));
    page.on('request', request => {
        const path = new URL(request.url()).pathname;
        if (path === settings || path.startsWith(settings + '/') || path.endsWith('/logs/policy') || path.endsWith('/logs/policy/refresh')) {
            requests.push({ path, method: request.method(), body: request.postDataJSON(), at: Date.now() / 1000 });
        }
    });
    page.on('response', response => {
        const path = new URL(response.url()).pathname;
        if (path === settings || path.endsWith('/logs/policy') || path.endsWith('/logs/policy/refresh')) {
            const receipt = response.json().then(body => receipts.push({ path, status: response.status(), body }));
            receipt.catch(() => {}); jobs.push(receipt);
        }
        if (!path.startsWith('/assets/')) return;
        const job = (async () => {
            const digest = hash(await response.body());
            assert.equal(response.status(), 200); assert.equal(digest, input.assets[path.slice(1)]);
            assets.push({ path, sha256: digest });
        })();
        job.catch(() => {}); jobs.push(job);
    });
    const initial = await page.goto(input.origin + '/');
    assert.equal(hash(await initial.body()), input.assets['index.html']);
    if (!reusedSession) {
        await page.locator('#live-account').fill('admin');
        await page.locator('#live-password').fill(input.password);
        await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    }
    await page.getByRole('heading', { name: 'Overview', exact: true }).waitFor();
    authenticated = true;
    phase = 'Settings_Logs_sidebar';
    await page.getByRole('link', { name: 'Settings', exact: true }).first().click();
    await page.getByRole('link', { name: 'Logs', exact: true }).click();
    await page.getByRole('heading', { name: labels.title, exact: true }).waitFor();
    // Nested native selects include their option text in the accessible label.
    // Anchor the human label prefix while retaining Playwright's label binding.
    const field = key => page.getByLabel(new RegExp('^' + labels[key].replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));
    await field('baseLevel').waitFor();
    await field('selectNode').selectOption(input.node_id);
    const nodeRegion = page.getByRole('region', { name: input.node_id, exact: true });
    await nodeRegion.waitFor();
    const before = requests.length;
    await page.waitForTimeout(2000);
    assert.equal(requests.length, before, 'idle automatically queried log policy');
    phase = input.action;
    if (input.action === 'save' || input.action === 'conflict') {
        const policy = input.policy;
        await field('baseLevel').selectOption(policy.level);
        for (const [label, key] of [['fileBytes', 'file_bytes'], ['files', 'files'],
            ['retention', 'retention_seconds'], ['totalBytes', 'total_bytes']]) {
            await field(label).fill(String(policy[key]));
        }
        if (input.action === 'conflict') {
            await save('loaded.json', { at: Date.now() / 1000 });
            const deadline = Date.now() + 20000;
            while (true) {
                try { await access(resolve(input.output, 'continue.json')); break; }
                catch { assert.ok(Date.now() < deadline, 'fixture handoff timeout'); await page.waitForTimeout(100); }
            }
        }
        const reply = page.waitForResponse(r => new URL(r.url()).pathname === settings && r.request().method() === 'PUT');
        await page.getByRole('button', { name: labels.save, exact: true }).click();
        const response = await reply;
        assert.equal(response.status(), input.action === 'conflict' ? 409 : 200);
        dto = await response.json();
        const writes = requests.filter(r => r.method === 'PUT');
        assert.equal(writes.length, 1); assert.deepEqual(writes[0].body.policy, policy);
        if (input.action === 'conflict') {
            assert.equal(dto.error.code, 'REVISION_CONFLICT');
            await page.getByText(labels.conflict, { exact: false }).waitFor();
            assert.equal(await field('fileBytes').inputValue(), String(policy.file_bytes));
        } else assert.deepEqual(dto.policy, policy);
    } else if (input.action === 'debug') {
        await field('debugSeconds').fill(String(input.duration_seconds));
        await page.getByRole('region', { name: labels.debug, exact: true }).getByRole('checkbox').check();
        const reply = page.waitForResponse(r => new URL(r.url()).pathname === settings + '/debug' && r.request().method() === 'POST');
        await page.getByRole('button', { name: labels.startDebug, exact: true }).click();
        const response = await reply;
        assert.equal(response.status(), 200); dto = await response.json();
        assert.equal(dto.debug_state, 'active'); assert.ok(dto.debug_until);
        const writes = requests.filter(r => r.method === 'POST' && r.path === settings + '/debug');
        assert.equal(writes.length, 1); assert.equal(writes[0].body.duration_seconds, input.duration_seconds);
    } else if (input.action === 'invalid') {
        await field('fileBytes').fill('0');
        assert.ok(await page.getByRole('button', { name: labels.save, exact: true }).isDisabled());
        assert.equal(requests.filter(r => r.method !== 'GET').length, 0);
    } else assert.equal(input.action, 'read');
    const completed = requests.length;
    await page.waitForTimeout(2000);
    assert.equal(requests.length, completed, 'idle automatically refreshed policy after operation');
    assert.deepEqual(errors, []); assert.deepEqual(external, []);
    await Promise.all(jobs);
    const nodeReceipt = receipts.filter(row => row.path.endsWith('/logs/policy')).at(-1)?.body;
    assert.ok(nodeReceipt, 'real Agent acknowledgement was not read');
    assert.equal(nodeReceipt.node_id, input.node_id);
    const rendered = await nodeRegion.innerText();
    assert.ok(rendered.includes(nodeReceipt.state), 'page mislabels actual Agent state');
    if (input.expected_node_state) assert.equal(nodeReceipt.state, input.expected_node_state);
    if (nodeReceipt.actual) {
        const report = nodeReceipt.actual;
        const displayed = (await nodeRegion.locator('dd').allTextContents()).map(value => value.trim());
        const number = value => BigInt(value).toLocaleString('en-US');
        assert.deepEqual(displayed.slice(0, 6), [report.policy.level, report.effective_level,
            number(report.policy.file_bytes) + ' B', number(report.policy.files),
            number(report.policy.retention_seconds) + ' s', number(report.policy.total_bytes) + ' B']);
        assert.ok(rendered.includes(report.observed_at));
        if (input.expected_effective) assert.equal(report.effective_level, input.expected_effective);
    }
    await page.screenshot({ path: resolve(input.output, 'page.png'), fullPage: true });
} catch (error) {
    failure = { first_step: phase, type: error.name }; process.exitCode = 1;
    await writeFile(resolve(input.output, 'private-error.txt'), String(error.stack), { mode: 0o600 });
} finally {
    await Promise.allSettled(jobs);
    if (authenticated) await context.storageState({ path: input.session_file });
    if (dto) await save('response.json', dto);
    await save('policy-receipts.json', receipts);
    await save('browser-result.json', { result: failure ? 'fail' : 'pass', failure, phase, requests, assets, errors, external,
        reused_normal_browser_session: reusedSession });
    await browser?.close();
    console.log(JSON.stringify({ result: failure ? 'fail' : 'pass', phase }));
}
