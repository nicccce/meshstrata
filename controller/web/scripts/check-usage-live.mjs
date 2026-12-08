// Optional composition-QA entry: real compiled page -> real HTTPS Controller ->
// already managed Agent. This script installs nothing and has no API mock.
import assert from 'node:assert/strict'
import { readFile, writeFile, mkdir } from 'node:fs/promises'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { X509Certificate, createHash } from 'node:crypto'
const input = JSON.parse(await readFile(process.argv[2], 'utf8'))
const root = resolve(input.root || '.'), output = resolve(input.output), origin = new URL(input.origin).origin
assert.equal(new URL(origin).protocol, 'https:')
assert.ok(Array.isArray(input.subscription_ids) && input.subscription_ids.length > 0)
input.subscription_ids.forEach(id => assert.match(id, /^subscription_[a-f0-9]{32}$/))
await mkdir(output, { recursive: true, mode: 0o700 })
const cert = new X509Certificate(await readFile(input.web_cert_file))
const spki = createHash('sha256').update(cert.publicKey.export({ type: 'spki', format: 'der' })).digest('base64')
const { chromium } = await import(pathToFileURL(resolve(root, '.local/browser-check/node_modules/playwright/index.mjs')).href)
let browser, page, passed = false, phase = 'launch'
const checks = [], external = [], errors = [], calls = [], snapshots = []
try {
  browser = await chromium.launch({ headless: true, executablePath: resolve(root, '.local/browser-check/browsers/chromium_headless_shell-1194/chrome-linux/headless_shell'), args: ['--no-sandbox', `--ignore-certificate-errors-spki-list=${spki}`] })
  const context = await browser.newContext({ locale: 'en-US', viewport: { width: 1280, height: 960 } })
  page = await context.newPage(); page.setDefaultTimeout(20000); page.on('pageerror', () => errors.push('pageerror'))
  page.on('request', request => { if (new URL(request.url()).pathname.endsWith('/usage/query')) calls.push({ path: new URL(request.url()).pathname, method: request.method(), body: request.postDataJSON() }) })
  await context.route('**/*', async route => { const url = new URL(route.request().url()); if (url.protocol.startsWith('http') && url.origin !== origin) { external.push(url.hostname); await route.abort(); return } await route.continue() })
  phase = 'login'; await page.goto(origin + '/#/login'); await page.locator('#live-password').fill(input.password); await page.getByRole('button', { name: 'Sign in', exact: true }).click(); await page.getByRole('heading', { name: 'Overview', exact: true }).waitFor()
  const read = path => page.evaluate(async path => { const result = await fetch(path, { credentials: 'same-origin', cache: 'no-store' }); if (!result.ok) throw Error('owned fixture read failed'); return result.json() }, path)
  const settings = await read('/api/v1/settings/location'); assert.equal(settings.enabled, false, 'use an owned fixture with external geolocation disabled')
  for (const id of input.subscription_ids) {
    phase = 'query-' + id
    const before = await read('/api/v1/subscriptions/' + id)
    await page.getByRole('link', { name: 'Subscriptions', exact: true }).first().click(); await page.getByRole('link', { name: before.name, exact: true }).click()
    const block = page.getByRole('region', { name: 'Usage', exact: true }); await block.waitFor()
    const idle = calls.length; await page.waitForTimeout(3500); assert.equal(calls.length, idle)
    const response = page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname === '/api/v1/subscriptions/' + id + '/usage/query')
    await block.getByRole('button', { name: 'Query Usage', exact: true }).click(); const result = await response; assert.equal(result.status(), 200)
    const value = await result.json(), request = result.request().postDataJSON()
    assert.deepEqual(Object.keys(request), ['request_id']); assert.equal(value.request_id, request.request_id); assert.equal(value.subscription_id, id); assert.equal(value.subscription_revision, before.revision); assert.equal(value.semantics, 'active_connection_snapshot')
    assert.deepEqual(value.history, { uploaded_bytes: null, downloaded_bytes: null, connections_established: null }); assert.equal(value.history_reason, 'kernel_active_snapshot_only')
    await block.getByText('Snapshot availability:', { exact: false }).waitFor(); assert.deepEqual(await block.getByRole('region', { name: 'Historical usage', exact: true }).locator('dd').allTextContents(), ['Unavailable', 'Unavailable', 'Unavailable'])
    if (input.expected?.[id]) for (const [key, expected] of Object.entries(input.expected[id])) assert.equal(value.totals?.[key], expected)
    const afterCount = calls.length; await page.waitForTimeout(3500); assert.equal(calls.length, afterCount); assert.equal(afterCount, idle + 1)
    assert.deepEqual(await read('/api/v1/subscriptions/' + id), before)
    snapshots.push(value); checks.push({ subscription_id: id, state: value.state, coverage: value.coverage, single_explicit_post: true, idle_before_ms: 3500, idle_after_ms: 3500, subscription_unchanged: true })
  }
  assert.deepEqual(errors, []); assert.deepEqual(external, []); assert.ok(calls.every(call => call.method === 'POST')); passed = true
} catch (error) {
  process.exitCode = 1; await writeFile(resolve(output, 'failure.txt'), String(error.message).replaceAll(input.password, '[redacted]'), { mode: 0o600 }); console.error('Real Usage page failed at ' + phase)
} finally {
  await writeFile(resolve(output, 'result.json'), JSON.stringify({ passed, phase, checks, calls, snapshots, external_requests: external, page_errors: errors, scope: 'Real HTTPS fixture only; no API mocks, installation or external location provider. Fixture/kernel provenance and active-connection setup belong to the QA owner.' }, null, 2), { mode: 0o600 })
  await browser?.close(); if (passed) console.log('Real Usage page passed for ' + checks.length + ' subscriptions')
}
