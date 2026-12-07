import assert from 'node:assert/strict';
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { createHash, X509Certificate } from 'node:crypto';

const input = JSON.parse(await readFile(process.argv[2], 'utf8'));
const { root, output, origin } = input;
const { chromium } = await import(pathToFileURL(resolve(root, '.local/browser-check/node_modules/playwright/index.mjs')).href);
const localeSource = await readFile(resolve(root, 'controller/web/src/features/nodes/locales/en.ts'), 'utf8');
const labels = (await import('data:text/javascript,' + encodeURIComponent(localeSource))).default.resources;
const requests = [], replies = [], assets = [], jobs = [], errors = [], secrets = [input.password];
let browser, context, page, phase = 'launch', failure, queryID, completed;
const resourcePath = '/api/v1/nodes/' + input.node_id + '/resources';
const bounds = {};
const save = async (name, data) => writeFile(resolve(output, name), JSON.stringify(data, null, 2), { mode: 0o600 });
const track = job => { job.catch(() => {}); jobs.push(job); };
const count = () => requests.filter(r => r.method === 'POST').length;
const bytes = value => new Intl.NumberFormat('en-US').format(BigInt(value)) + ' B';
const number = (value, suffix) => new Intl.NumberFormat('en-US', { maximumSignificantDigits: 6 }).format(value) + suffix;

try {
    await mkdir(output, { recursive: true, mode: 0o700 });
    const cert = new X509Certificate(await readFile(input.web_cert));
    const spki = createHash('sha256').update(cert.publicKey.export({ type: 'spki', format: 'der' })).digest('base64');
    browser = await chromium.launch({
        headless: true,
        executablePath: resolve(root, '.local/browser-check/browsers/chromium_headless_shell-1194/chrome-linux/headless_shell'),
        args: ['--no-sandbox', `--ignore-certificate-errors-spki-list=${spki}`],
    });
    context = await browser.newContext({ locale: 'en-US', viewport: { width: 1280, height: 1000 } });
    page = await context.newPage();
    page.setDefaultTimeout(20000);
    page.on('pageerror', () => errors.push('pageerror'));
    page.on('request', request => {
        const url = new URL(request.url());
        if (!url.pathname.startsWith(resourcePath)) return;
        const body = request.method() === 'POST' ? request.postDataJSON() : undefined;
        if (body) queryID = body.request_id;
        requests.push({
            method: request.method(), exactNode: url.pathname.startsWith(resourcePath),
            request_id: body?.request_id || url.searchParams.get('request_id'),
            window_ms: body?.window_ms,
            csrfPresent: !!request.headers()['x-csrf-token'],
        });
    });
    page.on('response', response => {
        const url = new URL(response.url());
        if (url.pathname.startsWith('/assets/')) {
            track((async () => {
                const sha256 = createHash('sha256').update(await response.body()).digest('hex');
                assert.equal(response.status(), 200);
                assert.equal(sha256, input.assets[url.pathname.slice(1)]);
                assets.push({ path: url.pathname, sha256, status: response.status() });
            })());
        }
        if (url.pathname === resourcePath || url.pathname === resourcePath + '/query') {
            track((async () => {
                assert.ok([200, 202].includes(response.status()));
                assert.match(response.headers()['cache-control'] || '', /no-store/);
                const dto = await response.json();
                assert.equal(dto.node_id, input.node_id);
                replies.push(dto);
                if (dto.query?.state === 'completed') completed = dto;
            })());
        }
    });

    phase = 'real_HTTPS_login_and_normal_Nodes_sidebar';
    const index = await page.goto(origin + '/');
    assert.equal(index.status(), 200);
    assert.equal(createHash('sha256').update(await index.body()).digest('hex'), input.assets['index.html']);
    await page.locator('#live-account').fill('admin');
    await page.locator('#live-password').fill(input.password);
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await page.getByRole('heading', { name: 'Overview', exact: true }).waitFor();
    await page.getByRole('link', { name: 'Nodes', exact: true }).first().click();
    await page.getByRole('link', { name: input.node_name, exact: true }).click();
    const region = page.getByRole('region', { name: labels.title, exact: true });
    const query = region.getByRole('button', { name: labels.query, exact: true });
    await region.getByText(labels.empty, { exact: true }).waitFor();
    await query.waitFor();
    await page.waitForFunction(label => [...document.querySelectorAll('button')].some(
        button => button.textContent === label && !button.disabled
    ), labels.query);
    await Promise.all(jobs);
    assert.equal(count(), 0);
    assert.equal(replies.at(-1).query, null);
    assert.equal(replies.at(-1).snapshot, null);
    assert.equal(replies.at(-1).connection, 'online');
    assert.equal(replies.at(-1).capability, 'supported');

    phase = 'idle_before_single_Query_Status';
    bounds.idle_before_start = Date.now() / 1000;
    const beforeReads = requests.length;
    await page.waitForTimeout(3500);
    bounds.idle_before_end = Date.now() / 1000;
    assert.equal(count(), 0);
    assert.equal(requests.length, beforeReads);

    phase = 'one_real_Query_Status_click';
    bounds.click_at = Date.now() / 1000;
    await query.click();
    const deadline = Date.now() + 18000;
    while (!completed && Date.now() < deadline) {
        await Promise.all(jobs);
        await page.waitForTimeout(50);
    }
    assert.ok(completed, 'real Agent query did not complete');
    await region.getByText(new RegExp(labels.lastSuccess)).waitFor();
    const dto = completed, snapshot = dto.snapshot;
    assert.equal(dto.contract, 'meshstrata.node.resources.v1');
    assert.equal(dto.query.id, queryID);
    assert.equal(dto.query.window_ms, 1000);
    assert.equal(snapshot.contract, 'meshstrata.resources.v1');
    assert.equal(snapshot.state, 'available');
    assert.ok(snapshot.interval.elapsed_ms >= 900 && snapshot.interval.elapsed_ms < 10000);
    assert.equal(snapshot.cpu.logical_cpus, input.reference.logical_cpus);
    assert.ok(Number.isFinite(snapshot.cpu.usage_percent));
    assert.ok(snapshot.cpu.usage_percent >= 0 && snapshot.cpu.usage_percent <= 100);
    for (const metric of ['cpu', 'memory', 'disk', 'network']) assert.equal(snapshot[metric].state, 'available');
    assert.equal(snapshot.memory.total_bytes, input.reference.memory_total_bytes);
    assert.equal(snapshot.disk.total_bytes, input.reference.agent_disk_total_bytes);
    assert.notEqual(snapshot.disk.total_bytes, input.reference.controller_disk_total_bytes);
    for (const metric of ['memory', 'disk']) {
        for (const field of ['total_bytes', 'available_bytes', 'used_bytes']) {
            assert.match(snapshot[metric][field], /^(0|[1-9][0-9]*)$/);
            assert.ok(BigInt(snapshot[metric][field]) <= 18446744073709551615n);
        }
        const cap = snapshot[metric];
        assert.ok(BigInt(cap.used_bytes) + BigInt(cap.available_bytes) <= BigInt(cap.total_bytes));
        const section = region.getByRole('region', { name: labels[metric], exact: true });
        await section.getByText(bytes(cap.total_bytes), { exact: true }).waitFor();
        await section.getByText(bytes(cap.available_bytes), { exact: true }).waitFor();
    }
    await region.getByRole('region', { name: labels.cpu, exact: true })
        .getByText(number(snapshot.cpu.usage_percent, '%'), { exact: true }).waitFor();
    const iface = snapshot.network.interfaces.find(value => value.name === 'lo');
    assert.ok(iface && iface.state === 'available');
    assert.ok(Number.isFinite(iface.rx_bytes_per_second) && Number.isFinite(iface.tx_bytes_per_second));
    assert.ok(iface.rx_bytes_per_second > 0 && iface.tx_bytes_per_second > 0);
    const row = region.locator('tbody tr').filter({ hasText: 'lo' });
    await row.getByText(number(iface.rx_bytes_per_second, ' B/s'), { exact: true }).first().waitFor();
    assert.ok(Date.parse(snapshot.started_at) >= bounds.click_at * 1000 - 1000);
    assert.ok(Date.parse(snapshot.finished_at) <= Date.now() + 1000);
    await region.getByText(snapshot.started_at, { exact: false }).waitFor();
    assert.equal(BigInt(snapshot.memory.used_bytes) + BigInt(snapshot.memory.available_bytes),
        BigInt(snapshot.memory.total_bytes));
    await region.getByText(labels.snapshotState + ': ' + labels.availability.available, { exact: false }).waitFor();
    await save('resource-response.json', dto);

    phase = 'idle_after_completed_snapshot';
    bounds.idle_after_start = Date.now() / 1000;
    const afterReads = requests.length;
    await page.waitForTimeout(3500);
    bounds.idle_after_end = Date.now() / 1000;
    assert.equal(count(), 1);
    assert.equal(requests.length, afterReads);
    assert.equal(requests.filter(value => value.method === 'DELETE').length, 0);
    assert.ok(requests.find(value => value.method === 'POST').csrfPresent);
    assert.ok(requests.filter(value => value.method === 'GET' && value.request_id)
        .every(value => value.request_id === queryID));
    assert.deepEqual(errors, []);
    await page.screenshot({ path: resolve(output, 'resource-ready.png'), fullPage: true });
    await Promise.all(jobs);
    assert.ok(assets.length > 0, 'no compiled assets observed');
} catch (error) {
    failure = { first_step: phase, type: error.name };
    process.exitCode = 1;
    await writeFile(resolve(output, 'private-error.txt'), String(error.stack), { mode: 0o600 });
} finally {
    if (context) for (const cookie of await context.cookies()) secrets.push(cookie.value);
    await Promise.allSettled(jobs);
    await save('private-browser-secrets.json', { values: secrets });
    await save('bounds.json', bounds);
    await save('result.json', { result: failure ? 'fail' : 'pass', failure, bounds,
        resource_posts: count(), resource_requests: requests, actual_assets: assets, errors });
    await browser?.close();
    console.log(JSON.stringify({ result: failure ? 'fail' : 'pass', phase }));
}
