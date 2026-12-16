import assert from 'node:assert/strict'
import { readFile, writeFile, mkdir } from 'node:fs/promises'
import { resolve, dirname } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { createServer } from 'node:http'
import { createHash } from 'node:crypto'
import { usageSubscription, usageResult } from './usage-fixture.mjs'
const root = resolve(dirname(fileURLToPath(import.meta.url)), '../../..')
const dist = resolve(process.argv[2] || '.local/b16-usage-ui/dist'), output = resolve(process.argv[3] || '.local/b16-usage-ui/browser')
await mkdir(output, { recursive: true, mode: 0o700 })
const labels = {}
for (const locale of ['en', 'zh-CN']) labels[locale] = (await import('data:text/javascript,' + encodeURIComponent(await readFile(resolve(root, `controller/web/src/features/subscriptions/locales/${locale}.ts`), 'utf8')))).default.usageLive
const { chromium } = await import(pathToFileURL(resolve(root, '.local/browser-check/node_modules/playwright/index.mjs')).href)
const subscriptions = [usageSubscription(), usageSubscription(2)], requests = [], errors = [], external = [], checks = [], failures = []
let browser, server, page, logged = false, mode = 'active', held = [], phase = 'launch', passed = false
const block = (locale = 'en') => page.getByRole('region', { name: labels[locale].title, exact: true })
const queries = () => requests.filter(request => request.path.endsWith('/usage/query'))
const list = items => ({ items, next_cursor: null })
const history = async (locale = 'en') => {
  const section = block(locale).getByRole('region', { name: labels[locale].historyTitle, exact: true })
  assert.deepEqual(await section.locator('dd').allTextContents(), [labels[locale].unavailable, labels[locale].unavailable, labels[locale].unavailable])
}
async function query(locale = 'en') {
  const response = page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname.endsWith('/usage/query'))
  await block(locale).getByRole('button', { name: labels[locale].query, exact: true }).click()
  return response
}
try {
  server = createServer(async (request, response) => {
    const relative = new URL(request.url, 'http://localhost').pathname.slice(1) || 'index.html'
    if (!/^(?:index\.html|assets\/[A-Za-z0-9_.-]+)$/.test(relative)) { response.writeHead(404).end(); return }
    try {
      const data = await readFile(resolve(dist, relative))
      response.setHeader('Content-Type', relative.endsWith('.js') ? 'application/javascript' : relative.endsWith('.css') ? 'text/css' : 'text/html')
      response.end(data)
    } catch { response.writeHead(404).end() }
  })
  await new Promise(done => server.listen(0, '127.0.0.1', done))
  const origin = 'http://127.0.0.1:' + server.address().port
  browser = await chromium.launch({ headless: true, executablePath: resolve(root, '.local/browser-check/browsers/chromium_headless_shell-1194/chrome-linux/headless_shell'), args: ['--no-sandbox'] })
  const context = await browser.newContext({ locale: 'en-US', viewport: { width: 1280, height: 960 } })
  page = await context.newPage(); page.setDefaultTimeout(15000)
  page.on('pageerror', () => errors.push('pageerror'))
  page.on('requestfailed', request => { if (new URL(request.url()).pathname.endsWith('/usage/query')) failures.push('usage request aborted') })
  await context.route('**/*', async route => {
    const url = new URL(route.request().url())
    if (url.protocol.startsWith('http') && url.origin !== origin) { external.push(url.hostname); await route.abort(); return }
    await route.continue()
  })
  await page.route('**/api/v1/**', async route => {
    const request = route.request(), url = new URL(request.url()), path = url.pathname, method = request.method(), body = request.postDataJSON()
    requests.push({ path, method, body, query: url.search, csrf: !!request.headers()['x-csrf-token'] })
    let value, status = 200, headers = {}
    if (path.endsWith('/auth/login')) { logged = true; status = 204 }
    else if (path.endsWith('/auth/session')) { status = logged ? 200 : 401; value = logged ? { username: 'admin', expires_at: '2099-12-08T00:00:00Z', csrf_token: 'c'.repeat(43) } : { error: { code: 'UNAUTHENTICATED' } } }
    else if (path.endsWith('/capabilities')) value = { contract: 'meshstrata.frontend.v1', instance_id: 'usage_fixture', api: { auth: true, nodes: true, tasks: true, preparation: true, routes: true, catalog: true, egress: true, subscriptions: true }, journeys: { node_setup: 'unavailable', dual_reality: 'unavailable', cleanup_status: 'unavailable', bounded_logs: 'unavailable' } }
    else if (path === '/api/v1/subscriptions') value = list(subscriptions)
    else if (['/api/v1/nodes', '/api/v1/routes', '/api/v1/tasks'].includes(path)) value = list([])
    else {
      const subscription = subscriptions.find(item => path.startsWith('/api/v1/subscriptions/' + item.id))
      if (!subscription) { status = 404; value = { error: { code: 'NOT_FOUND' } } }
      else if (path.endsWith('/usage/query')) {
        assert.equal(method, 'POST'); assert.deepEqual(Object.keys(body), ['request_id']); assert.match(body.request_id, /^usageq_[0-9a-f]{32}$/); assert.ok(request.headers()['x-csrf-token']); assert.equal(url.search, '')
        if (['busy', 'stale', 'rate', 'capacity', 'missing'].includes(mode)) {
          const error = { busy: [409, 'USAGE_BUSY'], stale: [409, 'USAGE_QUERY_STALE'], rate: [429, 'USAGE_RATE_LIMIT'], capacity: [503, 'USAGE_CAPACITY'], missing: [404, 'NOT_FOUND'] }[mode]
          status = error[0]; value = { error: { code: error[1] } }; if (mode === 'rate') headers['Retry-After'] = '2'
        } else {
          value = usageResult(subscription, body.request_id, ['held', 'foreign', 'old_id', 'history_bad'].includes(mode) ? 'active' : mode)
          if (mode === 'foreign') value.subscription_id = subscriptions[1].id
          if (mode === 'old_id') value.request_id = 'usageq_' + 'f'.repeat(32)
          if (mode === 'history_bad') value.history.uploaded_bytes = '0'
          if (mode === 'held') {
            const late = usageResult(subscription, body.request_id, 'large')
            held.push(async () => { try { await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(late) }) } catch {} })
            return
          }
        }
      } else value = subscription
    }
    await route.fulfill({ status, headers, contentType: 'application/json', ...(status === 204 ? {} : { body: JSON.stringify(value) }) })
  })
  phase = 'normal-navigation'
  await page.goto(origin + '/#/login'); await page.locator('#live-password').fill('fixture-password'); await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await page.getByRole('heading', { name: 'Overview', exact: true }).waitFor(); await page.getByRole('link', { name: 'Subscriptions', exact: true }).first().click()
  await page.getByRole('link', { name: subscriptions[0].name, exact: true }).click(); await block().getByText(labels.en.notQueried, { exact: true }).waitFor(); await history()
  await page.waitForTimeout(3500); assert.equal(queries().length, 0); checks.push('normal subscription detail and 3.5s idle perform no usage request; historical metrics independently unavailable')
  phase = 'active'
  assert.equal((await query()).status(), 200); await block().getByText('3,072 B', { exact: true }).first().waitFor(); await history(); assert.equal(queries().length, 1)
  const afterActive = queries().length; await page.waitForTimeout(3500); assert.equal(queries().length, afterActive); checks.push('one explicit POST shows entry-only active connection bytes and complete totals; no idle polling afterwards')
  phase = 'complete-zero'
  mode = 'zero'; assert.equal((await query()).status(), 200); const total = block().getByRole('region', { name: labels.en.totals, exact: true }); await total.getByText('0', { exact: true }).waitFor(); assert.deepEqual(await total.locator('dd').allTextContents(), ['0', '0 B', '0 B', '0 B']); await history(); checks.push('complete empty active snapshot displays true zero while lifetime bytes/connections remain unavailable; values may decrease')
  phase = 'uint64'
  mode = 'large'; await query(); await block().getByText('18,446,744,073,709,551,615 B', { exact: true }).first().waitFor(); checks.push('uint64 maximum survives actual JSON decoder and compiled page formatting without Number rounding')
  phase = 'partial'
  mode = 'partial'; await query(); await block().getByText(labels.en.noPartialTotal, { exact: true }).waitFor(); assert.deepEqual(await total.locator('dd').allTextContents(), Array(4).fill(labels.en.unavailable)); await block().getByText(/Entry node offline/).waitFor(); const cells = block().locator('tbody tr').nth(1).locator('td'); assert.equal((await cells.allTextContents())[1], labels.en.unavailable); checks.push('partial entry coverage keeps valid rows, exposes offline reason and withholds complete totals instead of filling missing values with zero')
  for (const missing of ['offline', 'unsupported', 'unknown']) {
    phase = missing; mode = missing; await query(); await block().getByText(labels.en.noPartialTotal, { exact: true }).waitFor(); assert.deepEqual(await total.locator('dd').allTextContents(), Array(4).fill(labels.en.unavailable)); await history(); checks.push(missing + ' remains unavailable independently from complete zero')
  }
  phase = 'errors'
  for (const failure of ['busy', 'stale', 'rate', 'capacity', 'missing', 'foreign', 'old_id', 'history_bad']) {
    mode = failure; await query(); const expected = { busy: 'USAGE_BUSY', stale: 'USAGE_QUERY_STALE', rate: 'USAGE_RATE_LIMIT', capacity: 'USAGE_CAPACITY', missing: 'NOT_FOUND', foreign: 'INVALID_API_RESPONSE', old_id: 'INVALID_API_RESPONSE', history_bad: 'INVALID_API_RESPONSE' }[failure]; await block().getByRole('alert').getByText(new RegExp(expected)).waitFor(); await block().getByRole('heading', { name: labels.en.previous, exact: true }).waitFor(); await history()
  }
  checks.push('busy/stale/rate/capacity/old API and foreign-subscription/request/history responses preserve prior result with truthful errors')
  phase = 'cancel-and-late'
  mode = 'zero'; await query(); await total.getByText('0', { exact: true }).waitFor()
  mode = 'held'; const beforeCancel = queries().length; await block().getByRole('button', { name: labels.en.query, exact: true }).click(); await block().getByText(labels.en.inProgress, { exact: true }).waitFor(); await block().getByRole('button', { name: labels.en.cancel, exact: true }).click(); await block().getByText(labels.en.cancelled, { exact: true }).waitFor(); for (const finish of held.splice(0)) await finish(); await page.waitForTimeout(100); assert.deepEqual(await total.locator('dd').allTextContents(), ['0', '0 B', '0 B', '0 B']); assert.equal(queries().length, beforeCancel + 1); checks.push('cancel aborts one HTTP wait; late successful bytes cannot replace previous snapshot; no invented cancel API or retry')
  phase = 'switch-subscription'
  mode = 'held'; await block().getByRole('button', { name: labels.en.query, exact: true }).click(); await block().getByText(labels.en.inProgress, { exact: true }).waitFor(); const oldRequest = queries().at(-1).body.request_id
  await page.getByRole('link', { name: 'Subscriptions', exact: true }).first().click(); await page.getByRole('link', { name: subscriptions[1].name, exact: true }).click(); await block().getByText(labels.en.notQueried, { exact: true }).waitFor(); for (const finish of held.splice(0)) await finish(); await page.waitForTimeout(100); await block().getByText(labels.en.notQueried, { exact: true }).waitFor(); mode = 'active'; await query(); assert.notEqual(queries().at(-1).body.request_id, oldRequest); await block().getByText(subscriptions[1].entries[0].id, { exact: true }).waitFor(); assert.equal(await block().getByText(subscriptions[0].entries[0].id, { exact: true }).count(), 0); checks.push('switching subscription cancels old wait and isolates late data and entry identities from the next subscription')
  phase = 'revision-change'
  mode = 'held'; await block().getByRole('button', { name: labels.en.query, exact: true }).click(); await block().getByText(labels.en.inProgress, { exact: true }).waitFor(); subscriptions[1] = { ...subscriptions[1], revision: 4, desired_revision: 4 }
  await page.getByRole('button', { name: 'Refresh', exact: true }).click(); await block().getByText(labels.en.changed, { exact: true }).waitFor(); for (const finish of held.splice(0)) await finish(); await block().getByText(labels.en.notQueried, { exact: true }).waitFor(); checks.push('subscription revision change aborts and clears stale scope before an old response can render')
  phase = 'timeout'
  mode = 'active'; await query(); await page.clock.install(); mode = 'held'; await block().getByRole('button', { name: labels.en.query, exact: true }).click(); await page.clock.fastForward(16000); await block().getByRole('alert').getByText(/STATUS_QUERY_TIMEOUT/).waitFor(); await page.clock.resume(); for (const finish of held.splice(0)) await finish(); checks.push('bounded client timeout aborts one request and never starts polling or repeated sampling')
  phase = 'Chinese-mobile'
  await page.getByLabel('Language', { exact: false }).selectOption('zh-CN'); mode = 'zero'; await query('zh-CN'); await block('zh-CN').getByRole('region', { name: labels['zh-CN'].totals, exact: true }).getByText('0', { exact: true }).waitFor(); await history('zh-CN'); await page.setViewportSize({ width: 390, height: 844 }); assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 2)); checks.push('Chinese compiled detail keeps units, zero/missing/history semantics and fits 390px')
  phase = 'renewal'
  await page.getByRole('button', { name: '续期并更新身份', exact: true }).click()
  const expiry = page.locator('fieldset [type=datetime-local]')
  assert.equal(await expiry.evaluate(input => new Date(input.value).toISOString()), '2100-01-07T01:00:00.000Z')
  await expiry.fill('2099-12-07T01:00')
  await page.locator('fieldset .field-error').waitFor()
  assert.equal(await expiry.getAttribute('aria-invalid'), 'true')
  checks.push('renewal defaults to 30 days after current expiry and rejects earlier dates')
  assert.ok(failures.length >= 2); assert.equal(queries().filter(request => request.method !== 'POST').length, 0); assert.equal(requests.filter(request => ['DELETE', 'PATCH'].includes(request.method)).length, 0); assert.deepEqual(errors, []); assert.deepEqual(external, []); checks.push('only the agreed POST body is sent; real browser aborts recorded; no subscription mutations, page exceptions or external service requests'); passed = true
} catch (error) {
  process.exitCode = 1; await writeFile(resolve(output, 'failure.txt'), String(error.message), { mode: 0o600 }); console.error('Usage compiled-page fixture failed at ' + phase)
} finally {
  await writeFile(resolve(output, 'result.json'), JSON.stringify({ passed, phase, checks, page_errors: errors, external_requests: external, usage_requests: queries().length, aborted_usage_requests: failures.length, index_sha256: createHash('sha256').update(await readFile(resolve(dist, 'index.html'))).digest('hex'), scope: 'Clean compiled production entry with synthetic contract HTTP fixtures. Not a real Controller/Agent or Mihomo/platform acceptance.' }, null, 2), { mode: 0o600 })
  await browser?.close(); if (server) await new Promise(done => server.close(done)); if (passed) console.log('Usage compiled-page fixtures passed: ' + checks.length + ' checks')
}
