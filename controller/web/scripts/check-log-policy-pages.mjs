import assert from 'node:assert/strict'
import { readFile, writeFile, mkdir } from 'node:fs/promises'
import { resolve, dirname } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { createServer } from 'node:http'
import { createHash } from 'node:crypto'
import { logSettings, nodeLogPolicy, policyReport, policyNodeID } from './log-policy-fixture.mjs'
const root = resolve(dirname(fileURLToPath(import.meta.url)), '../../..'), dist = resolve(process.argv[2] || '.local/b16-log-policy-ui/dist'), output = resolve(process.argv[3] || '.local/b16-log-policy-ui/browser')
await mkdir(output, { recursive: true, mode: 0o700 })
const labels = {}
for (const locale of ['en', 'zh-CN']) labels[locale] = (await import('data:text/javascript,' + encodeURIComponent(await readFile(resolve(root, `controller/web/src/features/settings/locales/${locale}.ts`), 'utf8')))).default
const { chromium } = await import(pathToFileURL(resolve(root, '.local/browser-check/node_modules/playwright/index.mjs')).href)
const clone = value => JSON.parse(JSON.stringify(value)), stamp = '2026-12-08T08:00:00Z'
const nodes = [1, 2, 3].map(n => ({ id: policyNodeID(n), name: 'Policy node ' + n, revision: 7, updated_at: stamp, connection_mode: 'direct', role: 'node', control_address: '127.0.0.1:9443', proxy_address: '127.0.0.1', control: n === 2 ? 'offline' : 'online', tunnel: 'unknown', verification: 'not_checked', target_dns_revision: 1, last_confirmed_at: null }))
let browser, server, page, logged = false, saved = logSettings(false), loseNextDebug = false, holdNode = false, holdGlobalRead = false, held = [], phase = 'launch', passed = false
const ledger = new Map(), requests = [], errors = [], external = [], checks = []
const l = locale => labels[locale].logPolicy
const panel = (locale = 'en') => page.getByRole('region', { name: l(locale).title, exact: true })
const agent = (locale = 'en') => panel(locale).getByRole('region', { name: l(locale).agents, exact: true })
const controller = (locale = 'en') => panel(locale).getByRole('region', { name: l(locale).controller, exact: true })
const mutations = () => requests.filter(r => r.path.startsWith('/api/v1/settings/logs') && r.method !== 'GET')
const refreshes = () => requests.filter(r => r.path.endsWith('/logs/policy/refresh'))
const countGET = () => requests.filter(r => r.method === 'GET').length
const field = (key, locale = 'en') => panel(locale).getByLabel(l(locale)[key], { exact: false })
const clickWrite = async (key, method, locale = 'en') => {
  const response = page.waitForResponse(r => r.request().method() === method && new URL(r.url()).pathname.startsWith('/api/v1/settings/logs'))
  const [result] = await Promise.all([response, panel(locale).getByRole('button', { name: l(locale)[key], exact: true }).click()])
  return result
}
try {
  server = createServer(async (request, response) => {
    const relative = new URL(request.url, 'http://localhost').pathname.slice(1) || 'index.html'
    if (!/^(?:index\.html|assets\/[A-Za-z0-9_.-]+)$/.test(relative)) { response.writeHead(404).end(); return }
    try { response.setHeader('Content-Type', relative.endsWith('.js') ? 'application/javascript' : relative.endsWith('.css') ? 'text/css' : 'text/html'); response.end(await readFile(resolve(dist, relative))) } catch { response.writeHead(404).end() }
  })
  await new Promise(done => server.listen(0, '127.0.0.1', done)); const origin = 'http://127.0.0.1:' + server.address().port
  browser = await chromium.launch({ headless: true, executablePath: resolve(root, '.local/browser-check/browsers/chromium_headless_shell-1194/chrome-linux/headless_shell'), args: ['--no-sandbox'] })
  const context = await browser.newContext({ locale: 'en-US', viewport: { width: 1280, height: 960 } })
  page = await context.newPage(); page.setDefaultTimeout(15000); page.on('pageerror', () => errors.push('pageerror'))
  await context.route('**/*', async route => { const url = new URL(route.request().url()); if (url.protocol.startsWith('http') && url.origin !== origin) { external.push(url.hostname); await route.abort(); return } await route.continue() })
  await page.route('**/api/v1/**', async route => {
    const request = route.request(), url = new URL(request.url()), path = url.pathname, method = request.method(), body = request.postDataJSON()
    requests.push({ path, method, body, csrf: !!request.headers()['x-csrf-token'] })
    let value, status = 200
    if (path.endsWith('/auth/login')) { logged = true; status = 204 }
    else if (path.endsWith('/auth/session')) { status = logged ? 200 : 401; value = logged ? { username: 'admin', expires_at: '2099-12-08T00:00:00Z', csrf_token: 'c'.repeat(43) } : { error: { code: 'UNAUTHENTICATED' } } }
    else if (path.endsWith('/capabilities')) value = { contract: 'meshstrata.frontend.v1', instance_id: 'policy_fixture', api: { auth: true, nodes: true, tasks: true, preparation: true, routes: true, catalog: true, egress: true, subscriptions: true }, journeys: { node_setup: 'unavailable', dual_reality: 'unavailable', cleanup_status: 'unavailable', bounded_logs: 'unavailable' } }
    else if (path === '/api/v1/settings/location') value = { revision: 1, enabled: false, configured: false, provider: 'ipinfo_core', updated_at: stamp }
    else if (path === '/api/v1/nodes') value = { items: nodes, next_cursor: null }
    else if (['/api/v1/routes', '/api/v1/tasks', '/api/v1/subscriptions'].includes(path)) value = { items: [], next_cursor: null }
    else if (path.startsWith('/api/v1/settings/logs')) {
      assert.equal(url.search, '')
      if (method === 'GET') {
        value = clone(saved); value.replayed = false; value.operation_revision = 0
        if (holdGlobalRead) { holdGlobalRead = false; const late = clone(value); held.push(async () => { try { await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(late) }) } catch {} }); return }
      } else {
        assert.ok(request.headers()['x-csrf-token']); assert.ok(body.idempotency_key); assert.ok(Number.isSafeInteger(body.expected_revision))
        const digest = JSON.stringify({ path, method, body }), old = ledger.get(body.idempotency_key)
        if (old) { assert.equal(old.digest, digest); value = { ...clone(saved), replayed: true, operation_revision: old.revision } }
        else if (body.expected_revision !== saved.revision) { status = 409; value = { error: { code: 'REVISION_CONFLICT', current_revision: saved.revision } } }
        else {
          saved.revision++; saved.replayed = false; saved.operation_revision = saved.revision; saved.controller.state = 'pending'
          if (method === 'PUT') { assert.deepEqual(Object.keys(body).sort(), ['expected_revision', 'idempotency_key', 'policy']); assert.ok(['error', 'warn', 'info'].includes(body.policy.level)); saved.policy = clone(body.policy); saved.configured = true; saved.debug_until = null; saved.debug_state = 'stopped' }
          else if (method === 'POST') { assert.deepEqual(Object.keys(body).sort(), ['duration_seconds', 'expected_revision', 'idempotency_key']); assert.ok(body.duration_seconds >= 1 && body.duration_seconds <= 3600); saved.debug_until = new Date(Date.now() + body.duration_seconds * 1000).toISOString(); saved.debug_state = 'active' }
          else { assert.equal(method, 'DELETE'); assert.deepEqual(Object.keys(body).sort(), ['expected_revision', 'idempotency_key']); saved.debug_until = null; saved.debug_state = 'stopped' }
          ledger.set(body.idempotency_key, { digest, revision: saved.revision }); value = clone(saved)
          if (method === 'POST' && loseNextDebug) { loseNextDebug = false; await route.abort(); return }
        }
      }
    } else if (/\/logs\/policy(?:\/refresh)?$/.test(path)) {
      const node = nodes.find(n => path.includes(n.id)); assert.ok(node); assert.equal(url.search, '')
      const mode = node.id === policyNodeID(2) ? 'offline' : node.id === policyNodeID(3) ? 'unsupported' : method === 'POST' ? 'confirmed' : 'pending'
      value = nodeLogPolicy(node.id, saved, mode)
      if (method === 'POST') {
        assert.deepEqual(Object.keys(body), ['request_id']); assert.ok(request.headers()['x-csrf-token']); value.actual.logging.dropped = '18446744073709551615'
        if (holdNode) { holdNode = false; const late = clone(value); held.push(async () => { try { await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(late) }) } catch {} }); return }
      }
    } else { status = 404; value = { error: { code: 'NOT_FOUND' } } }
    await route.fulfill({ status, contentType: 'application/json', ...(status === 204 ? {} : { body: JSON.stringify(value) }) })
  })
  phase = 'normal-settings-logs'; await page.goto(origin + '/#/login'); await page.locator('#live-password').fill('fixture-password'); await page.getByRole('button', { name: 'Sign in', exact: true }).click(); await page.getByRole('heading', { name: 'Overview', exact: true }).waitFor(); await page.getByRole('link', { name: 'Settings', exact: true }).first().click(); await page.getByRole('link', { name: labels.en.sections.logs, exact: true }).click(); await panel().getByRole('heading', { name: l('en').defaultsOnly, exact: true }).waitFor()
  await controller().getByText(labels.en.logPolicy.sources.startup_config, { exact: false }).waitFor(); assert.equal(await controller().locator('dd').nth(1).innerText(), 'info'); assert.equal(await field('baseLevel').inputValue(), 'warn'); assert.equal(await panel().getByRole('button', { name: l('en').startDebug, exact: true }).isDisabled(), true)
  const reads = countGET(); await page.waitForTimeout(3500); assert.equal(countGET(), reads); assert.equal(mutations().length, 0); assert.equal(refreshes().length, 0); checks.push('normal Settings -> Logs reads only; database defaults are distinct from startup_config revision0 and idle sends no writes/remote refresh')
  phase = 'form-bounds'; await field('fileBytes').fill('0'); assert.equal(await panel().getByRole('button', { name: l('en').save, exact: true }).isDisabled(), true); await field('fileBytes').fill('300'); await field('totalBytes').fill('200'); await field('retention').fill('1'); await field('files').fill('1025'); assert.equal(await panel().getByRole('button', { name: l('en').save, exact: true }).isDisabled(), true); await field('files').fill('4'); await field('baseLevel').selectOption('error'); assert.equal(await field('baseLevel').locator('option[value=debug]').count(), 0); assert.equal((await clickWrite('save', 'PUT')).status(), 200); await panel().getByRole('heading', { name: l('en').savedPolicy, exact: true }).waitFor(); await controller().getByText(l('en').states.pending, { exact: false }).waitFor(); assert.equal(await controller().locator('dd').nth(1).innerText(), 'info'); checks.push('bounded form allows independent total<file and rejects invalid ranges/permanent debug; saved success remains distinct from actual pending startup report')
  phase = 'debug-idempotency'; await field('debugSeconds').fill('3601'); await field('confirmed').check(); assert.equal(await panel().getByRole('button', { name: l('en').startDebug, exact: true }).isDisabled(), true); await field('debugSeconds').fill('5'); assert.equal(await field('confirmed').isChecked(), false); await field('confirmed').check(); loseNextDebug = true; await panel().getByRole('button', { name: l('en').startDebug, exact: true }).click(); await panel().getByText(l('en').outcomeUnknown, { exact: true }).waitFor(); const deadline = saved.debug_until, lost = clone(mutations().at(-1)); const replay = page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname.endsWith('/settings/logs/debug')); await panel().getByRole('button', { name: l('en').replay, exact: true }).click(); assert.equal((await replay).status(), 200); assert.equal(saved.debug_until, deadline); assert.deepEqual(mutations().at(-1).body, lost.body); await panel().getByText(deadline, { exact: false }).first().waitFor(); checks.push('explicit bounded duration and approval required; uncertain POST replays identical CAS/body/key and never extends saved debug deadline')
  phase = 'expiry'; saved.controller = { state: 'confirmed', report: { ...policyReport(saved.revision, saved.policy), effective_level: 'debug', debug_state: 'active', debug_until: saved.debug_until } }; await panel().getByRole('button', { name: l('en').read, exact: true }).click(); await controller().locator('dd').nth(1).getByText('debug', { exact: true }).waitFor(); const writesBeforeExpiry = mutations().length, refreshBeforeExpiry = refreshes().length; await page.clock.install(); await page.clock.fastForward(6000); await panel().getByText(l('en').expired, { exact: true }).waitFor(); assert.equal(mutations().length, writesBeforeExpiry); assert.equal(refreshes().length, refreshBeforeExpiry)
  saved.debug_state = 'expired'; saved.controller.report = { ...policyReport(saved.revision, saved.policy), debug_state: 'expired', debug_until: saved.debug_until }; await panel().getByRole('button', { name: l('en').read, exact: true }).click(); await controller().locator('dd').nth(1).getByText('error', { exact: true }).waitFor(); await controller().getByText(l('en').debugStates.expired, { exact: true }).waitFor(); await page.clock.resume(); checks.push('local expiry notice never auto-stops/refreshes and does not fabricate runtime restoration; explicit server report shows restored base level')
  phase = 'stop-and-save'; await field('debugSeconds').fill('60'); await field('confirmed').check(); await clickWrite('startDebug', 'POST'); assert.equal((await clickWrite('stopDebug', 'DELETE')).status(), 200); await panel().getByText(l('en').noDebug, { exact: true }).waitFor(); await field('confirmed').check(); await clickWrite('startDebug', 'POST'); await field('fileBytes').fill('400'); await field('totalBytes').fill('300'); await clickWrite('save', 'PUT'); await panel().getByText(l('en').noDebug, { exact: true }).waitFor(); assert.equal(saved.policy.file_bytes, 400); checks.push('explicit early DELETE ends override and subsequent base PUT also clears prior debug while preserving base limits')
  phase = 'CAS-conflict'; await field('retention').fill('17'); saved.revision++; saved.policy.retention_seconds = 2; assert.equal((await clickWrite('save', 'PUT')).status(), 409); assert.equal(await field('retention').inputValue(), '17'); assert.equal(await panel().getByRole('button', { name: l('en').save, exact: true }).isDisabled(), true); page.once('dialog', dialog => dialog.accept()); await panel().getByRole('button', { name: l('en').read, exact: true }).click(); await field('retention').waitFor(); await page.waitForFunction(() => [...document.querySelectorAll('input')].some(i => i.value === '2')); assert.equal(await field('retention').inputValue(), '2'); checks.push('concurrent policy revision returns409, retains draft and blocks overwrite until explicit confirmed reread')
  phase = 'agent-cache-refresh'; await agent().getByLabel(l('en').selectNode, { exact: false }).selectOption(policyNodeID(1)); await agent().getByRole('region', { name: policyNodeID(1), exact: true }).waitFor(); const beforeRefresh = refreshes().length; await page.waitForTimeout(3500); assert.equal(refreshes().length, beforeRefresh); const refresh = page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname.endsWith('/logs/policy/refresh')); await agent().getByRole('button', { name: l('en').refreshNode, exact: true }).click(); assert.equal((await refresh).status(), 200); await agent().getByText(/18,446,744,073,709,551,615/).waitFor(); await agent().getByText(l('en').states.confirmed, { exact: false }).waitFor(); checks.push('selected Agent cached read is passive; explicit refresh uses request_id only, confirms independently and keeps dropped uint64 precision')
  phase = 'offline-old-agent'; await agent().getByLabel(l('en').selectNode, { exact: false }).selectOption(policyNodeID(2)); await agent().getByText(l('en').states.offline, { exact: false }).waitFor(); assert.equal(await agent().getByRole('button', { name: l('en').refreshNode, exact: true }).isDisabled(), true); await agent().getByLabel(l('en').selectNode, { exact: false }).selectOption(policyNodeID(3)); await agent().getByText(l('en').states.unsupported, { exact: false }).waitFor(); await agent().getByText(l('en').notConfigured, { exact: true }).waitFor(); assert.equal(await agent().getByRole('button', { name: l('en').refreshNode, exact: true }).isDisabled(), true); checks.push('offline last report and unsupported null report are explicit; unsupported/offline cannot issue Agent refresh')
  phase = 'late-node-result'; await agent().getByLabel(l('en').selectNode, { exact: false }).selectOption(policyNodeID(1)); await agent().getByRole('button', { name: l('en').refreshNode, exact: true }).waitFor(); holdNode = true; await agent().getByRole('button', { name: l('en').refreshNode, exact: true }).click(); await agent().getByRole('button', { name: l('en').stopWaiting, exact: true }).waitFor(); await agent().getByLabel(l('en').selectNode, { exact: false }).selectOption(policyNodeID(2)); await agent().getByRole('region', { name: policyNodeID(2), exact: true }).waitFor(); for (const finish of held.splice(0)) await finish(); assert.equal(await agent().getByRole('region', { name: policyNodeID(1), exact: true }).count(), 0); checks.push('switching Agent aborts/ignores delayed old-node refresh and never overwrites the selected node')
  phase = 'node-client-timeout'; await agent().getByLabel(l('en').selectNode, { exact: false }).selectOption(policyNodeID(1)); holdNode = true; await agent().getByRole('button', { name: l('en').refreshNode, exact: true }).click(); const postsBeforeTimeout = refreshes().length; await page.clock.fastForward(8000); await agent().getByRole('alert').getByText(/STATUS_QUERY_TIMEOUT/).waitFor(); assert.equal(refreshes().length, postsBeforeTimeout); for (const finish of held.splice(0)) await finish(); checks.push('Agent refresh has a bounded client deadline, keeps prior report and never retries in the background')
  phase = 'explicit-cancellation'
  holdNode = true
  await agent().getByRole('button', { name: l('en').refreshNode, exact: true }).click()
  await agent().getByRole('button', { name: l('en').stopWaiting, exact: true }).click()
  for (const finish of held.splice(0)) await finish()
  await agent().getByRole('button', { name: l('en').refreshNode, exact: true }).waitFor()
  assert.equal(await agent().getByRole('button', { name: l('en').stopWaiting, exact: true }).count(), 0)
  assert.equal(await agent().getByText(l('en').states.confirmed, { exact: false }).count(), 0)
  holdGlobalRead = true
  await panel().getByRole('button', { name: l('en').read, exact: true }).click()
  await panel().getByRole('button', { name: l('en').stopWaiting, exact: true }).click()
  for (const finish of held.splice(0)) await finish()
  await panel().getByText(l('en').readCancelled, { exact: true }).waitFor()
  checks.push('explicit stop-waiting cancels Agent and global reads; late replies cannot claim confirmation or replace the saved view')
  phase = 'leave-pending-refresh'
  holdNode = true
  await agent().getByRole('button', { name: l('en').refreshNode, exact: true }).click()
  await agent().getByRole('button', { name: l('en').stopWaiting, exact: true }).waitFor()
  await page.getByRole('link', { name: labels.en.sections.location, exact: true }).click()
  await page.getByRole('heading', { name: labels.en.liveLocation.title, exact: true }).waitFor()
  for (const finish of held.splice(0)) await finish()
  await page.getByRole('link', { name: labels.en.sections.logs, exact: true }).click()
  await panel().getByRole('heading', { name: l('en').savedPolicy, exact: true }).waitFor()
  assert.equal(await agent().getByLabel(l('en').selectNode, { exact: false }).inputValue(), '')
  checks.push('leaving Logs cancels the pending Agent scope; returning reads fresh settings without reviving the prior node result')
  phase = 'dirty-navigation'; await field('files').fill('5'); page.once('dialog', dialog => dialog.dismiss()); await page.getByRole('link', { name: labels.en.sections.location, exact: true }).click(); await panel().waitFor(); assert.equal(await field('files').inputValue(), '5'); page.once('dialog', dialog => dialog.accept()); await page.getByRole('link', { name: labels.en.sections.location, exact: true }).click(); await page.getByRole('heading', { name: labels.en.liveLocation.title, exact: true }).waitFor(); await page.getByRole('link', { name: labels.en.sections.logs, exact: true }).click(); await panel().getByRole('heading', { name: l('en').savedPolicy, exact: true }).waitFor(); checks.push('unsaved policy guards section navigation; Location remains functional and returning Logs rereads saved values')
  phase = 'Chinese-mobile'; await page.getByLabel('Language', { exact: false }).selectOption('zh-CN'); await panel('zh-CN').getByRole('heading', { name: l('zh-CN').title, exact: true }).waitFor(); await field('fileBytes', 'zh-CN').fill('128'); await field('totalBytes', 'zh-CN').fill('64'); await clickWrite('save', 'PUT', 'zh-CN'); await page.setViewportSize({ width: 390, height: 844 }); assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 2)); checks.push('Chinese normal Logs entry edits exact byte limits and fits390px without claiming other component logging is managed')
  await page.screenshot({ path: resolve(output, 'logs-zh-390.png'), fullPage: true })
  assert.deepEqual(errors, []); assert.deepEqual(external, []); assert.equal(requests.filter(r => r.method !== 'GET' && !r.path.startsWith('/api/v1/settings/logs') && !r.path.endsWith('/logs/policy/refresh') && !r.path.endsWith('/auth/login')).length, 0); checks.push('policy actions do not mutate node identity/ready, location credentials or external services'); passed = true
} catch (error) { process.exitCode = 1; await writeFile(resolve(output, 'failure.txt'), String(error.message), { mode: 0o600 }); console.error('Log-policy compiled-page fixture failed at ' + phase) }
finally { await writeFile(resolve(output, 'result.json'), JSON.stringify({ passed, phase, checks, page_errors: errors, external_requests: external, global_writes: mutations().length, explicit_agent_refreshes: refreshes().length, index_sha256: createHash('sha256').update(await readFile(resolve(dist, 'index.html'))).digest('hex'), scope: 'Clean compiled production entry with synthetic policy HTTP fixtures. Runtime restoration/rotation and platform effects are not real-service acceptance.' }, null, 2), { mode: 0o600 }); await browser?.close(); if (server) await new Promise(done => server.close(done)); if (passed) console.log('Log-policy compiled-page fixtures passed: ' + checks.length + ' checks') }
