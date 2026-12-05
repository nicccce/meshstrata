import assert from 'node:assert/strict'
import { readFile, writeFile, mkdir, chmod } from 'node:fs/promises'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { createHash } from 'node:crypto'
const root = resolve(process.argv[2] || '.'), output = resolve(process.argv[3] || '.local/i04b09/browser')
const approval = process.argv[4] ? JSON.parse(await readFile(process.argv[4],'utf8')) : { installer_sha256: 'e'.repeat(64),signer_key_sha256: 'd'.repeat(64) }
await mkdir(output,{ recursive: true, mode: 0o700 }); await chmod(output,0o700)
const { createServer } = await import(pathToFileURL(resolve(root,'controller/web/node_modules/vite/dist/node/index.js')).href)
const { chromium } = await import(pathToFileURL(resolve(root,'.local/browser-check/node_modules/playwright/index.mjs')).href)
const labels = (await import('data:text/javascript,'+encodeURIComponent(await readFile(resolve(root,'controller/web/src/features/nodes/locales/en.ts'),'utf8')))).default.live
const sharedLabels = (await import('data:text/javascript,'+encodeURIComponent(await readFile(resolve(root,'controller/web/src/features/routes/locales/en.ts'),'utf8')))).default.live
const id = (p,n=1) => `${p}_${String(n).padStart(32,'0')}`, pin = (p,n=1) => ({ id: id(p,n),revision: 1,digest: String(n).repeat(64).slice(0,64) })
const exp = () => new Date(Date.now()+20*60000).toISOString(), pageOf = items => ({ items,next_cursor: null })
let logged = false, created = false, plan, report, candidate, setupState = 'unplanned', applyLost = true, createLost = true, planLost = true, denyPlan = false, failDiscover = false, capabilityNodes = true
const node = { id: id('node'),name: 'Browser node',revision: 1,updated_at: new Date().toISOString(),connection_mode: 'direct',role: 'node',control_address: '192.0.2.10:9443',proxy_address: '192.0.2.10',control: 'online',tunnel: 'unknown',verification: 'not_checked',target_dns_revision: 1,last_confirmed_at: null }
const token = 'B'.repeat(43), reissuedToken = 'C'.repeat(43), materials = () => ({ node_id: node.id,revision: node.revision,token: node.revision === 1 ? token : reissuedToken,expires_at: exp(),controller_url: 'https://controller.example.test:9443',ca_pem: 'test-only-ca',ca_fingerprint: 'a'.repeat(64) })
const delivery = process.env.MESHSTRATA_B09_HANDOFF ? JSON.parse(await readFile(process.env.MESHSTRATA_B09_HANDOFF,'utf8')) : undefined
const servedAssets = []
let observeMode = 'accepted', setupReads = 0, expiredObservation = false, foreignPlan = false
const observationChecks = []
const requests = [], errors = [], consoleErrors = [], demoImports = [], checks = []
let liveDemoImports = []
const originalWrites = new Map()
let browser, server, phase = 'startup', page, result = 'failed'
const status = () => {
 const stale = plan && node.revision !== plan.node_revision + (originalWrites.has('apply') ? 1 : 0)
 const s = { contract: 'meshstrata.setup.v1',node_id: node.id,node_revision: node.revision,plan: plan?.plan || null,state: stale ? 'stale' : setupState,report: stale ? null : report || null,candidate: stale ? null : candidate || null,observed_at: null,expires_at: plan?.expires_at || null,prepared: null }
 if (stale) s.issue = { code: 'SETUP_PLAN_STALE' }
 if (!stale && setupState === 'ready') {
  const observed = new Date().toISOString(), preparation = { node_id: node.id,revision: node.revision,prepared_revision: node.revision,dns: candidate.dns,sockets: candidate.sockets,dependencies: [],observation: { revision: node.revision,observed_at: observed,expires_at: expiredObservation ? '2000-01-01T00:00:00Z' : exp(),current: true,capabilities: [{ available: true,protocol: 'vless',business_udp: 'not_checked' }] } }
  s.observed_at = observed; s.prepared = { preparation,hop: { node_id: node.id,node_revision: node.revision,node_config: candidate.sockets[0].pin,dns: candidate.dns.pin,socket: candidate.sockets[0].pin,endpoint: candidate.endpoint,dial_ip: '192.0.2.10' } }
 }
 if (foreignPlan && s.plan) s.plan = { ...s.plan,digest: 'f'.repeat(64) }
 return s
}
function reportPlan() {
 report = pin('report')
 const p = plan.choices
 candidate = { dns: { pin: pin('dns'),...p.dns },sockets: [{ pin: pin('socket'),protocol: 'vless',pool_first: p.pool_first,pool_last: p.pool_last,spec: { address: p.listen_address,requested_port: p.requested_port,transport: 'tcp',certificate: null,private_key: null,reality_key: { id: id('material'),purpose: 'reality_private_key' },reality_destination: p.reality_destination,server_names: p.server_names,short_ids: ['abcd'] } }],endpoint: { host: p.advertise_host,port: p.requested_port,protocol: 'vless',cipher: '',server_name: p.server_names[0],reality_public_key: 'A'.repeat(43),short_id: 'abcd' } }
 setupState = 'reported'
}
try {
 if (delivery) {
  const digest = data => createHash('sha256').update(data).digest('hex')
  if (delivery.controller_binary) assert.equal(digest(await readFile(delivery.controller_binary)),delivery.controller_sha256)
  assert.equal(digest(await readFile(delivery.frontend_manifest)),delivery.frontend_manifest_sha256)
  assert.equal(digest(await readFile(delivery.index_html)),delivery.index_html_sha256)
  const manifest = JSON.parse(await readFile(delivery.frontend_manifest,'utf8'))
  const { createServer: createStaticServer } = await import('node:http')
  const httpServer = createStaticServer(async (request,response) => {
   const pathname = new URL(request.url,'http://localhost').pathname, relative = pathname === '/' ? 'index.html' : pathname.slice(1)
   try {
    if (!Object.hasOwn(manifest,relative)) { response.writeHead(404).end(); return }
    const bytes = await readFile(resolve(delivery.frontend_dist,relative)), hash = digest(bytes)
    if (hash !== manifest[relative]) { response.writeHead(500).end(); return }
    servedAssets.push({ path: relative,sha256: hash,matches_candidate: true })
    response.setHeader('Content-Type',relative.endsWith('.js') ? 'application/javascript' : relative.endsWith('.css') ? 'text/css' : 'text/html');response.end(bytes)
   } catch { response.writeHead(500).end() }
  })
  server = { httpServer,listen: () => new Promise(resolve => httpServer.listen(0,'127.0.0.1',resolve)),close: () => new Promise(resolve => httpServer.close(resolve)) }
 } else {
  server = await createServer({ configFile: resolve(root,'controller/web/vite.config.ts'),root: resolve(root,'controller/web'),server: { host: '127.0.0.1',port: 0,strictPort: false,watch: null,hmr: false },logLevel: 'error' })
 }
 await server.listen(); const origin = `http://127.0.0.1:${server.httpServer.address().port}`
 browser = await chromium.launch({ headless: true,executablePath: resolve(root,'.local/browser-check/browsers/chromium_headless_shell-1194/chrome-linux/headless_shell'),args: ['--no-sandbox'] })
 const context = await browser.newContext({ viewport: { width: 1280,height: 900 },locale: 'en-US',permissions: ['clipboard-read','clipboard-write'],acceptDownloads: true })
 page = await context.newPage(); page.setDefaultTimeout(25000)
 page.on('pageerror',() => errors.push('pageerror'))
 page.on('console',m => { if (m.type() === 'error' && !m.text().includes('Failed to load resource')) consoleErrors.push(m.text().slice(0,120)) })
 page.on('request',r => { if (/\/demo\/(workspace|seeds)|useSimulatedTask/.test(r.url())) demoImports.push('demo import') })
 await page.route('**/api/v1/**',async route => {
  const req = route.request(), url = new URL(req.url()), path = url.pathname, method = req.method(), body = req.postData() ? JSON.parse(req.postData()) : undefined
  requests.push({ method,path })
  let value, code = 200
  if (path.endsWith('/auth/login')) { logged = true; code = 204 }
  else if (path.endsWith('/auth/logout')) { logged = false; code = 204 }
  else if (path.endsWith('/auth/session')) { value = logged ? { username: 'admin',expires_at: exp(),csrf_token: 'c'.repeat(43) } : { error: { code: 'UNAUTHENTICATED' } }; code = logged ? 200 : 401 }
  else if (path.endsWith('/capabilities')) {
   if (url.search && failDiscover) { code = 501; value = { error: { code: 'SETUP_UNSUPPORTED' } } }
   else { value = { contract: url.search ? 'meshstrata.frontend.v2' : 'meshstrata.frontend.v1',instance_id: 'b09_browser',api: { auth: true,nodes: capabilityNodes,tasks: true,preparation: true,routes: true,catalog: true,egress: true,subscriptions: true },journeys: { node_setup: 'unavailable',dual_reality: 'unavailable',cleanup_status: 'unavailable',bounded_logs: 'unavailable' } }; if (url.search) value.setup = { contract: 'meshstrata.setup.v1',control_protocol: 'meshstrata.control.v2.setup-v1',api_installed: true,installer: 'unavailable' } }
  } else if (path === '/api/v1/nodes' && method === 'POST') {
   assert.equal(req.headers()['x-csrf-token'],'c'.repeat(43)); assert.equal(body.expected_revision,0)
   if (originalWrites.has('create')) assert.equal(req.postData(),originalWrites.get('create')); else originalWrites.set('create',req.postData())
   created = true; node.name = body.name
   if (createLost) { createLost = false; await route.abort('failed'); return }
   value = materials()
  } else if (path === '/api/v1/nodes') value = pageOf(created ? [node] : [])
  else if (path === `/api/v1/nodes/${node.id}`) value = node
  else if (path.endsWith('/metadata') && method === 'GET') value = { node_id: node.id,revision: 1,node_revision: node.revision,country: '',city: '',manual_location: false,regulation: 'unknown',tags: [],updated_at: node.updated_at }
  else if (path.endsWith('/location') && method === 'GET') value = { node_id:node.id,ip:'',address_source:'none',source:'none',state:'no_public_ip',error_code:'',checked_at:'',expires_at:'',metadata:{node_id:node.id,revision:1,node_revision:node.revision,country:'',city:'',manual_location:false,regulation:'unknown',tags:[],updated_at:node.updated_at} }
  else if (path.endsWith('/enrollment') && method === 'GET') value = { node_id: node.id,state: 'issued',expires_at: exp(),relay_node_id: null }
  else if (path.endsWith('/enrollment') && method === 'POST') { node.revision++; value = materials() }
  else if (path.endsWith('/setup-plan')) {
   if (denyPlan) { denyPlan = false; code = 403; value = { error: { code: 'LOCAL_POLICY_DENIED' } } }
   else {
    assert.equal(body.expected_revision,node.revision); assert.equal(body.choices.canary.host,'192.0.2.20')
    if (!plan || plan.node_revision !== node.revision) { plan = { contract: 'meshstrata.setup.v1',node_id: node.id,node_revision: node.revision,plan: { ...pin('setup',node.revision),digest: createHash('sha256').update(JSON.stringify(body.choices)).digest('hex') },expires_at: exp(),choices: body.choices }; report = undefined; candidate = undefined; setupState = 'awaiting_report' }
    if (originalWrites.has('plan'+node.revision)) assert.equal(req.postData(),originalWrites.get('plan'+node.revision)); else originalWrites.set('plan'+node.revision,req.postData())
    if (planLost) { planLost = false; await route.abort('failed'); return }
    value = plan
   }
  } else if (path.endsWith('/setup-apply')) {
   assert.deepEqual(body.plan,plan.plan); assert.deepEqual(body.report,report)
   if (originalWrites.has('apply')) assert.equal(req.postData(),originalWrites.get('apply')); else { originalWrites.set('apply',req.postData()); node.revision++; setupState = 'observing' }
   if (applyLost) { applyLost = false; await route.abort('failed'); return }
   code = 202; value = status()
  } else if (path.endsWith('/observe')) {
   assert.equal(body.expected_revision,node.revision)
   if (observeMode === 'accepted') { setupState = 'ready'; code = 202; value = { request_id: id('request'),state: 'pending',expires_at: exp() } }
   else { code = 409; value = { error: { code: observeMode === 'busy' ? 'OBSERVATION_BUSY' : 'OBSERVATION_BACKOFF' } } }
  }
  else if (path.endsWith('/setup')) { setupReads++; value = status() }
  else if (['/api/v1/routes','/api/v1/subscriptions','/api/v1/tasks','/api/v1/rule-profiles'].includes(path)) value = pageOf([])
  else { code = 404; value = { error: { code: 'NOT_FOUND' } } }
  await route.fulfill({ status: code,contentType: 'application/json',body: code === 204 ? '' : JSON.stringify(value) })
 })
 const button = key => page.getByRole('button',{ name: labels[key],exact: true }), field = key => page.getByLabel(labels[key],{ exact: true }), check = key => field(key)
 const replay = () => page.getByRole('button',{ name: sharedLabels.replay,exact: true }).click()
 const record = name => checks.push(name)
 phase = 'normal-login';
 await page.goto(origin+'/#/login'); await page.locator('#live-password').fill('browser-test-password'); await page.getByRole('button',{ name: 'Sign in',exact: true }).click()
 await page.getByRole('heading',{ name: 'Overview',exact: true }).waitFor()
 phase = 'normal-sidebar'; await page.getByRole('link',{ name: 'Nodes',exact: true }).first().click(); phase = 'normal-add'; await page.getByRole('link',{ name: labels.add,exact: true }).click()
 await field('name').fill('Browser node'); await field('controlAddress').fill('192.0.2.10:9443'); await field('address').fill('192.0.2.10'); await button('create').click()
 await button('replayCredential').waitFor(); await button('replayCredential').click(); await page.getByRole('heading',{ name: 'Browser node',exact: true }).waitFor()
 await button('generate').waitFor(); assert.equal(await field('oneTimeToken').count(),0); assert.ok(!(await page.locator('body').innerText()).includes(token)); record('normal_login_sidebar_create_sensitive_response_exact_replay')
 phase = 'explicit-plan-replay'
 for (const [key,value] of Object.entries({ listen: '0.0.0.0',advertised: '192.0.2.10',first: '23000',last: '23003',requested: '0',destination: '192.0.2.20:4443',names: 'test.example',bootstrap: '192.0.2.53',resolvers: '192.0.2.53',canary: '192.0.2.20',canaryPort: '8080' })) await field(key).fill(value)
 const approveChoices = page.getByLabel(new RegExp(labels.approveChoices))
 await approveChoices.check(); await button('generate').click(); await replay(); await page.getByText(labels.states.awaiting_report,{ exact: false }).waitFor(); record('explicit_choices_plan_exact_body_key_replay')
 phase = 'public-command-sensitive-download'
 for (const [key,value] of Object.entries({ trustHash: approval.signer_key_sha256,caFingerprint: 'a'.repeat(64),apiEndpoint: '192.0.2.1:8443',protectEndpoints: '127.0.0.1:8081',protectNetworks: '198.18.0.0/16',protectInterfaces: 'tun-extra' })) await field(key).fill(value)
 await check('approveTrust').check(); assert.equal(await button('copyCommand').isDisabled(),true); assert.equal(await button('downloadInput').isDisabled(),true)
 for (const invalid of ['g'.repeat(64),'a'.repeat(63),'A'.repeat(64)]) { await field('installerHash').fill(invalid); await check('approveTrust').check(); assert.equal(await button('copyCommand').isDisabled(),true); assert.equal(await field('command').count(),0) }
 await field('installerHash').fill(approval.installer_sha256); await check('approveTrust').check(); await field('command').waitFor(); const command = await field('command').inputValue(); assert.ok(!command.includes(token)); assert.ok(command.includes("'--installer-sha256' '"+approval.installer_sha256+"'")); assert.ok(command.includes("'--trust-key-sha256' '"+approval.signer_key_sha256+"'")); assert.ok(command.includes("'--ca-fingerprint' '"+'a'.repeat(64)+"'")); assert.ok(command.includes('--input-stdin')); assert.ok(command.includes('--protect-endpoint'))
 await button('copyCommand').click(); assert.equal(await page.evaluate(() => navigator.clipboard.readText()),command)
 await check('approveInput').check(); const downloaded = page.waitForEvent('download'); await button('downloadInput').click(); const download = await downloaded
 const inputPath = resolve(output,'node-setup.input'); await download.saveAs(inputPath); await chmod(inputPath,0o600)
 const input = JSON.parse(await readFile(inputPath,'utf8')); assert.deepEqual(input.plan,plan); assert.equal(input.enrollment_token,token); assert.equal(input.contract,'meshstrata.setup.v1')
 await writeFile(resolve(output,'command.txt'),command,{ mode: 0o600 }); await field('names').fill('changed.example'); assert.equal(await button('downloadInput').isDisabled(),true); await field('names').fill('test.example')
 await field('system').selectOption('openrc'); await check('approveTrust').check(); assert.ok(!(await field('command').inputValue()).startsWith('sudo')); await button('copyCommand').click(); await writeFile(resolve(output,'openrc-command.txt'),await page.evaluate(() => navigator.clipboard.readText()),{ mode: 0o600 })
 const writesBeforeGate = requests.filter(r => r.method === 'POST' && r.path.endsWith('/setup-plan')).length
 await field('first').fill('1023'); await page.getByRole('heading',{ name: 'Browser node',exact: true }).waitFor(); assert.equal(await button('generate').isDisabled(),true); assert.deepEqual(consoleErrors,[]); await field('last').fill('1024'); await approveChoices.check(); await page.getByText(labels.openrcUnsupported,{ exact: true }).waitFor(); assert.equal(await button('generate').isDisabled(),true); assert.equal(await button('copyCommand').isDisabled(),true); assert.equal(await button('downloadInput').isDisabled(),true); assert.equal(await field('command').count(),0)
 await field('first').fill('1024'); await approveChoices.check(); assert.equal(await button('generate').isDisabled(),false)
 await field('system').selectOption('systemd'); await field('first').fill('1'); await field('last').fill('2'); await approveChoices.check(); assert.equal(await button('generate').isDisabled(),false); await check('approveTrust').check(); assert.equal(await button('copyCommand').isDisabled(),false)
 assert.equal(requests.filter(r => r.method === 'POST' && r.path.endsWith('/setup-plan')).length,writesBeforeGate); await field('first').fill('23000'); await field('last').fill('23003'); await approveChoices.check(); record('independent_installer_hash_required_invalid_rejected_openrc_pool_gate_ubuntu_low_ports_preserved')
 await button('showToken').click(); assert.equal(await field('oneTimeToken').inputValue(),token); await button('hideToken').click(); assert.equal(await field('oneTimeToken').count(),0)
 const stored = await page.evaluate(() => JSON.stringify({ ...localStorage })); assert.ok(!stored.includes(token)); assert.ok(!page.url().includes(token)); record('installer_public_command_clipboard_explicit_private_input_download_and_token_reveal')
 phase = 'reissue-stale-explicit-reapproval'
 await page.getByText(labels.reissue,{ exact: true }).click(); await button('confirmReissue').click(); await page.getByText(labels.stale,{ exact: true }).waitFor(); assert.equal(await field('oneTimeToken').count(),0); assert.equal(await approveChoices.isChecked(),false)
 assert.equal(await button('generate').isDisabled(),true); await approveChoices.check(); await button('generate').click(); await page.getByText(labels.states.awaiting_report,{ exact: false }).waitFor(); assert.equal(plan.node_revision,2); assert.equal(node.revision,2); record('reissue_stales_plan_same_choices_reapprove_new_revision_without_automatic_cas')
 phase = 'real-error-ui'
 denyPlan = true; await button('generate').click(); await page.getByText('403 LOCAL_POLICY_DENIED',{ exact: true }).waitFor(); assert.equal(node.revision,2); record('real_policy_error_preserves_choices_and_revision')
 phase = 'refresh-restores-public-report'
 reportPlan(); await page.reload(); await page.getByRole('heading',{ name: 'Browser node',exact: true }).waitFor(); await page.getByRole('heading',{ name: labels.reportReview,exact: true }).waitFor(); assert.equal(await field('oneTimeToken').count(),0); assert.equal(await button('apply').isDisabled(),true); record('refresh_restores_server_report_without_secret_or_approval')
 phase = 'report-apply-exact-replay-observation'
 await check('approveReport').check(); await button('apply').click(); await replay(); await page.getByText(labels.states.observing,{ exact: false }).waitFor(); assert.equal(await page.getByRole('link',{ name: labels.openRoute,exact: true }).count(),0)
 await button('observe').click(); await page.getByRole('link',{ name: labels.openRoute,exact: true }).waitFor(); assert.equal(node.revision,3); record('exact_full_plan_report_apply_replay_then_observe_current_ready')
 const readyLink = () => page.getByRole('link',{ name: labels.openRoute,exact: true })
 const observePosts = () => requests.filter(r => r.method === 'POST' && r.path.endsWith('/observe')).length
 async function beginBusy() {
  observeMode = 'busy'; setupState = 'observing'; expiredObservation = false; foreignPlan = false
  await button('refresh').click(); await page.getByText(labels.states.observing,{ exact: false }).waitFor()
  await button('observe').waitFor({ state: 'visible' })
  const before = { reads: setupReads,posts: observePosts() }
  await button('observe').click()
  return before
 }
 async function readsAfter(count) { const deadline = Date.now()+10000; while (setupReads < count && Date.now() < deadline) await new Promise(resolve => setTimeout(resolve,25)); assert.ok(setupReads >= count) }
 phase = 'observation-busy-still-observing-then-current-ready'
 let before = await beginBusy(); await readsAfter(before.reads+2)
 assert.equal(await readyLink().count(),0); await button('stop').waitFor(); assert.equal(observePosts(),before.posts+1)
 setupState = 'ready'; await readyLink().waitFor(); assert.equal(observePosts(),before.posts+1)
 observationChecks.push('409_BUSY_reads_same_node_plan_until_actual_current_ready_without_reposting'); record(observationChecks.at(-1))
 phase = 'observation-busy-expired-evidence-and-cancellation'
 before = await beginBusy(); expiredObservation = true; setupState = 'ready'; await readsAfter(before.reads+2)
 assert.equal(await readyLink().count(),0); await button('stop').waitFor(); await button('stop').click(); const cancelledReads = setupReads
 await new Promise(resolve => setTimeout(resolve,1800)); assert.equal(setupReads,cancelledReads); assert.equal(observePosts(),before.posts+1); assert.equal(await readyLink().count(),0)
 observationChecks.push('BUSY_with_expired_ready_evidence_never_displays_ready_and_cancel_stops_reads'); record(observationChecks.at(-1))
 phase = 'observation-busy-terminal-failed'
 before = await beginBusy(); setupState = 'failed'; await page.getByText(labels.states.failed,{ exact: false }).waitFor(); assert.equal(await readyLink().count(),0); assert.equal(await button('stop').count(),0)
 observationChecks.push('BUSY_poll_stops_on_server_terminal_failed_without_ready'); record(observationChecks.at(-1))
 phase = 'observation-busy-terminal-stale'
 before = await beginBusy(); setupState = 'stale'; await page.getByText(labels.states.stale,{ exact: false }).waitFor(); assert.equal(await readyLink().count(),0); assert.equal(await button('stop').count(),0)
 observationChecks.push('BUSY_poll_stops_on_server_terminal_stale_without_ready'); record(observationChecks.at(-1))
 phase = 'observation-busy-replaced-plan'
 before = await beginBusy(); foreignPlan = true; setupState = 'ready'; await page.getByText('409 SETUP_PLAN_STALE',{ exact: true }).waitFor(); assert.equal(await readyLink().count(),0); assert.equal(await button('stop').count(),0)
 observationChecks.push('BUSY_never_adopts_ready_from_a_different_plan'); record(observationChecks.at(-1))
 phase = 'observation-other-409-preserved'
 foreignPlan = false; setupState = 'observing'; await button('refresh').click(); await page.getByText(labels.states.observing,{ exact: false }).waitFor(); observeMode = 'backoff'; const errorReads = setupReads
 await button('observe').click(); await page.getByText('409 OBSERVATION_BACKOFF',{ exact: true }).waitFor(); assert.equal(setupReads,errorReads); assert.equal(await readyLink().count(),0)
 observationChecks.push('other_409_is_preserved_without_followup_poll'); record(observationChecks.at(-1))
 phase = 'observation-busy-timeout'
 await page.clock.install(); before = await beginBusy(); await readsAfter(before.reads+1); assert.equal(await readyLink().count(),0)
 await page.clock.runFor(61000); await page.getByText('0 POLL_EXPIRED',{ exact: true }).waitFor(); assert.equal(await readyLink().count(),0); assert.equal(await button('stop').count(),0); assert.equal(observePosts(),before.posts+1); await page.clock.resume()
 observationChecks.push('BUSY_without_valid_evidence_stops_with_original_bounded_poll_timeout'); record(observationChecks.at(-1))
 observeMode = 'accepted'; setupState = 'ready'; await button('refresh').click(); await readyLink().waitFor()
 await page.getByRole('link',{ name: labels.openRoute,exact: true }).click(); await page.getByRole('heading',{ name: 'Route draft and publication',exact: true }).waitFor(); record('current_ready_normal_link_to_existing_route_editor')
 phase = 'zh-mobile-relogin-recovery'
 await page.getByRole('link',{ name: 'Nodes',exact: true }).first().click(); await page.getByRole('link',{ name: 'Browser node',exact: true }).click()
 await page.getByLabel('Language',{ exact: false }).selectOption('zh-CN'); await page.setViewportSize({ width: 390,height: 844 }); await page.getByRole('heading',{ name: '3. 检查公共报告、应用并观察',exact: true }).waitFor(); assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 2)); await page.screenshot({ path: resolve(output,'node-ready-zh-mobile.png'),fullPage: true }); record('bilingual_390px_node_flow_no_overflow')
 await page.getByLabel('语言',{ exact: false }).selectOption('en'); await page.setViewportSize({ width: 1280,height: 900 })
 await page.getByRole('button',{ name: 'Sign out',exact: true }).click(); await page.locator('#live-password').fill('browser-test-password'); await page.getByRole('button',{ name: 'Sign in',exact: true }).click(); await page.getByRole('heading',{ name: 'Overview',exact: true }).waitFor(); await page.getByRole('link',{ name: 'Nodes',exact: true }).first().click(); await page.getByRole('link',{ name: 'Browser node',exact: true }).click(); await page.getByRole('link',{ name: labels.openRoute,exact: true }).waitFor(); assert.equal(await field('oneTimeToken').count(),0); record('signout_relogin_server_current_ready_restoration_without_secret')
 phase = 'unsupported-discovery'
 failDiscover = true; await button('refresh').click(); await page.getByText('501 SETUP_UNSUPPORTED',{ exact: true }).waitFor(); assert.equal(await button('generate').count(),0); record('unsupported_setup_discovery_real_error_and_step_gate')
 assert.deepEqual(errors,[]); assert.deepEqual(demoImports,[]); assert.deepEqual(consoleErrors,[])
 liveDemoImports = [...demoImports]; phase = 'preserve-offline-demo'
 await page.getByRole('button',{ name: 'Enter offline demo',exact: true }).click(); await page.getByRole('heading',{ name: 'Overview',exact: true }).waitFor(); const demoStart = requests.length
 await page.getByRole('link',{ name: 'Nodes',exact: true }).first().click(); await page.getByRole('button',{ name: 'Add Node',exact: true }).click()
 await page.getByLabel('Node name',{ exact: true }).fill('Preserved demo node'); await page.getByLabel('Proxy access address',{ exact: true }).fill('node.example.invalid'); await page.getByRole('button',{ name: 'Continue',exact: true }).click(); await page.getByRole('button',{ name: 'Generate install command',exact: true }).click()
 const demoCommand = await page.getByLabel('Installation command',{ exact: true }).inputValue(); assert.ok(demoCommand.split('\n').every(line => line.startsWith('# '))); assert.equal(requests.length,demoStart); assert.deepEqual(errors,[]); record('preserved_offline_demo_wizard_inert_command_no_business_api')
 result = 'passed'
} catch (error) { process.exitCode = 1; console.error(`B09 browser check failed in ${phase}; raw diagnostics suppressed.`); await writeFile(resolve(output,'failure-detail.txt'), String(error.message).replaceAll(token,'[redacted]').replaceAll(reissuedToken,'[redacted]'),{ mode: 0o600 }) }
finally {
 await writeFile(resolve(output,'result.json'),JSON.stringify({ result,phase,checks,page_errors: errors,unexpected_console: consoleErrors,live_demo_imports: liveDemoImports,demo_import_count_after_explicit_demo: demoImports.length,request_count: requests.length,observation_checks: observationChecks,candidate_controller_sha256: delivery?.controller_sha256,candidate_index_sha256: delivery?.index_html_sha256,served_candidate_assets: servedAssets,scope: 'Full production entry with mocked HTTP; not a real installer/service or platform acceptance' },null,2),{ mode: 0o600 })
 if (result === 'failed' && page) { await page.screenshot({ path: resolve(output,'failed.png'),fullPage: true }).catch(() => {}); await writeFile(resolve(output,'failed-ui.txt'),(await page.locator('body').innerText()).replaceAll(token,'[redacted]').replaceAll(reissuedToken,'[redacted]'),{ mode: 0o600 }).catch(() => {}) }
 await browser?.close(); await server?.close()
 if (result === 'passed') console.log(`B09 production-entry browser checks passed: ${checks.length} flow assertions; no page errors or live demo imports.`)
}
