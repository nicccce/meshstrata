import assert from 'node:assert/strict'
import { createRouter, createMemoryHistory } from 'vue-router'
import { loadDataModules } from './data-test-loader.mjs'
const modules = await loadDataModules()
try {
  const { createHTTP } = await modules.load('data/http'), D = await modules.load('data/decoder')
  const { createLiveData } = await modules.load('data/live'), { createDemoData } = await modules.load('data/demo')
  const { createLiveContext, createDemoContext } = await modules.load('data/context')
  const { mutationIntent, newMutation, immutablePin } = await modules.load('data/mutation')
  const { createCursorPages, pollUntil, createRequestScope } = await modules.load('data/operations')
  const { createLiveDraftStore } = await modules.load('data/drafts')
  const { createTaskReferences, taskLocation } = await modules.load('data/task-references')
  const id = kind => kind + '_' + '1'.repeat(32), signal = new AbortController().signal
  const now = '2026-11-26T00:00:00Z', pin = { id: id('route'), revision: 1, digest: 'a'.repeat(64) }
  const wire = { id: id('node'), name: 'Test', revision: 2, updated_at: now, connection_mode: 'reverse_tunnel', role: 'node', control_address: 'controller.example.invalid', proxy_address: null, control: 'online', tunnel: 'offline', verification: 'not_checked', target_dns_revision: 1, last_confirmed_at: null }
  const taskWire = { id: id('task'), revision: 1, kind: 'publish', subject: { id: id('route'), revision: 1 }, state: 'running', deadline: now, created_at: now, nodes: [] }
  const calls = []; let value = { items: [wire], next_cursor: null }, status = 200, csrf = 'first', fail = false, retry = undefined
  const api = createHTTP({ csrf: () => csrf, fetcher: async (path,options) => {
    calls.push({ path, options }); if (fail) throw Error('raw secret and URL')
    return new Response(status === 204 ? null : JSON.stringify(value),{ status, headers: { 'Content-Type': 'application/json', ...(retry ? { 'Retry-After': retry } : {}) } })
  } })
  const data = createLiveData(api)
  assert.equal(calls.length,0)
  const page = await data.listNodes({},signal)
  assert.equal(page.items[0].mode,'reverse'); assert.equal(page.items[0].address,undefined)
  const opts = calls[0].options
  assert.equal(opts.credentials,'same-origin'); assert.equal(opts.cache,'no-store'); assert.equal(opts.redirect,'error'); assert.equal(opts.referrerPolicy,'no-referrer'); assert.ok(opts.signal instanceof AbortSignal)
  assert.equal(opts.headers.Origin,undefined)
  assert.equal(D.node({ ...wire, token: 'hidden', private_key: 'hidden' }).token,undefined)
  assert.throws(() => D.node({ ...wire, revision: 9007199254740992 }))
  assert.throws(() => D.pin({ ...pin, digest: '' })); assert.ok(Object.isFrozen(immutablePin(pin)))
  for (const path of ['https://evil.invalid/api/v1/nodes','//evil.invalid','/api/v1/nodes/../system','/api/v1/nodes?token=secret','/api/v1/nodes?limit=2&limit=3','/subscriptions/v1/config/secret','/api/v1/auth/initialize','/api/v1/nodes#secret','/api/v1/nodes?cursor=a%0Ab']) await assert.rejects(api.request({ method: 'GET', path, signal, decode: D.node }))
  assert.equal(calls.length,1,'invalid paths never reach fetch')
  value = { error: { code: 'REVISION_CONFLICT', current_revision: 3, fields: [{ path: '/name', code: 'INVALID_ARGUMENT', params: { password: 'secret' } }] }, issues: [{ path: '/source', line: 3, column: 2, code: 'INVALID_ARGUMENT' }], raw: 'secret' }; status = 409
  await assert.rejects(data.renameNode(id('node'),'Rename',{ expected_revision: 2, idempotency_key: 'key' },signal),e => e.status === 409 && e.failure === 'conflict' && e.problem.current_revision === 3 && e.issues[0].line === 3 && e.problem.fields[0].params === undefined && !JSON.stringify(e).includes('secret'))
  assert.equal(calls.at(-1).options.headers['X-CSRF-Token'],'first'); csrf = 'second'
  status = 403; value = { error: { code: 'FORBIDDEN' } }
  await assert.rejects(data.renameNode(id('node'),'Rename',{ expected_revision: 2, idempotency_key: 'key' },signal),e => e.failure === 'forbidden')
  assert.equal(calls.at(-1).options.headers['X-CSRF-Token'],'second')
  status = 429; retry = '2'; value = { error: { code: 'RATE_LIMITED' } }
  await assert.rejects(data.listNodes({},signal),e => e.retryAfterMs === 2000 && e.failure === 'rate_limited')
  status = 501; retry = undefined; value = { error: { code: 'NOT_IMPLEMENTED' } }
  await assert.rejects(data.listNodes({},signal),e => e.failure === 'unsupported')
  status = 204; await api.request({ method: 'POST', path: '/api/v1/auth/logout', signal, response: 'empty' })
  await assert.rejects(api.request({ method: 'GET', path: '/api/v1/nodes', signal, decode: D.page(D.node) }))
  status = 202; value = { task_id: id('task') }
  assert.equal((await api.request({ method: 'POST', path: '/api/v1/routes', body: {}, signal, decode: D.taskAccepted })).task_id,id('task'))
  value = { request_id: id('observation'), state: 'pending', expires_at: now }
  assert.equal((await api.request({ method: 'POST', path: '/api/v1/nodes/'+id('node')+'/observe', body: {}, signal, decode: D.observationAccepted })).state,'pending')
  value = { pin }; assert.equal((await api.request({ method: 'POST', path: '/api/v1/rule-profiles', body: {}, signal, decode: D.pinAccepted })).pin.id,pin.id)
  const original = { ...newMutation(2), name: 'Original' }, intent = mutationIntent(api,{ method: 'PATCH', path: '/api/v1/nodes/'+id('node'), signal, body: original, decode: D.node })
  original.name = 'Edited'; assert.ok(Object.isFrozen(intent.body)); fail = true
  await assert.rejects(intent.execute(signal),e => e.problem.code === 'OUTCOME_UNKNOWN' && !e.message.includes('secret'))
  const originalBytes = calls.at(-1).options.body; fail = false; status = 200; value = wire
  await intent.execute(signal); assert.equal(calls.at(-1).options.body,originalBytes)
  const beforeConflict = calls.length; status = 409; value = { error: { code: 'REVISION_CONFLICT', current_revision: 4 } }
  await assert.rejects(intent.execute(signal)); assert.equal(calls.length,beforeConflict+1,'no CAS retry')
  api.invalidate(); await assert.rejects(intent.execute(signal),e => e.problem.code === 'SESSION_CHANGED')
  let release
  const staleAPI = createHTTP({ fetcher: () => new Promise(resolve => { release = resolve }) })
  const old = staleAPI.request({ method: 'GET', path: '/api/v1/nodes', signal, decode: D.page(D.node) }); staleAPI.invalidate()
  release(new Response(JSON.stringify({ items: [], next_cursor: null }),{ headers: { 'Content-Type': 'application/json' } }))
  await assert.rejects(old,e => e.problem.code === 'STALE_RESPONSE')
  const cancelledSignal = new AbortController(); cancelledSignal.abort(); await assert.rejects(data.listNodes({},cancelledSignal.signal))
  const demo = createDemoData(() => page.items), demoContext = createDemoContext()
  assert.equal(demoContext.api,null); assert.equal(demoContext.read,null); assert.equal(demoContext.capabilities.nodes,false)
  const beforeDemo = calls.length; assert.equal((await demo.getNode(id('node'),signal)).name,'Test'); await assert.rejects(demo.getTask(id('task'),signal)); assert.equal(calls.length,beforeDemo)
  let authCalls = 0, authenticated = false, authStatus = 401, invalidations = 0
  const capWire = { contract: 'meshstrata.frontend.v1', instance_id: 'instance_a', api: { auth: true, nodes: true, tasks: true, preparation: true, routes: true, catalog: true, egress: true, subscriptions: true }, journeys: { node_setup: 'unavailable', dual_reality: 'unavailable', cleanup_status: 'unavailable', bounded_logs: 'unavailable' } }
  const live = createLiveContext({ fetcher: async (path,options) => {
    authCalls++
    if (path.endsWith('/login')) { authenticated = true; return new Response(null,{ status: 204 }) }
    if (path.endsWith('/logout') || path.endsWith('/password')) { assert.equal(options.headers['X-CSRF-Token'],'a'.repeat(43)); authenticated = false; return new Response(null,{ status: 204 }) }
    if (path.endsWith('/session')) return new Response(JSON.stringify(authenticated ? { username: 'admin', expires_at: new Date(Date.now()+60000).toISOString(), csrf_token: 'a'.repeat(43) } : { error: { code: 'UNAUTHENTICATED' } }),{ status: authenticated ? 200 : 401, headers: { 'Content-Type': 'application/json' } })
    if (path.endsWith('/capabilities')) return new Response(JSON.stringify(capWire),{ headers: { 'Content-Type': 'application/json' } })
    return new Response(JSON.stringify({ error: { code: authStatus === 401 ? 'UNAUTHENTICATED' : 'FORBIDDEN' } }),{ status: authStatus, headers: { 'Content-Type': 'application/json' } })
  } })
  assert.equal(authCalls,0); assert.equal(await live.session.restore(signal),null); assert.equal(live.session.state.value.state,'anonymous')
  const authScope = createRequestScope(live.lifecycleSignal), oldQueryScope = createRequestScope(live.signal)
  await live.session.login('admin','only memory',authScope.signal); assert.equal(oldQueryScope.signal.aborted,true); assert.equal(authScope.signal.aborted,false); assert.equal(live.session.state.value.state,'authenticated'); assert.equal(live.session.state.value.csrf_token,undefined)
  await live.refreshCapabilities(signal); assert.equal(live.capabilities.nodes,true); assert.equal(live.capabilities.nodeSetup,false); assert.equal(live.capabilities.dualReality,false); assert.equal(live.capabilities.cleanupStatus,false)
  authStatus = 403; await assert.rejects(live.read.nodes({},signal),e => e.status === 403); assert.equal(live.session.state.value.state,'authenticated')
  const generation = live.api.generation; live.api.signal.addEventListener('abort',() => invalidations++)
  authStatus = 401; await Promise.allSettled([live.read.nodes({},signal),live.read.tasks({},signal)])
  assert.equal(invalidations,1); assert.equal(live.api.generation,generation+1); assert.equal(live.capabilities.nodes,false)
  await live.session.login('admin','only memory',signal); await live.session.logout(signal); assert.equal(live.session.state.value.state,'anonymous')
  await live.session.login('admin','only memory',signal); await live.session.changePassword('only memory','changed memory',signal); assert.equal(live.session.state.value.state,'anonymous'); live.dispose()
  const pages = createCursorPages(); assert.equal(pages.cursor,undefined); assert.equal(pages.next({ items: [], next_cursor: 'opaque_-=' }),true); assert.equal(pages.cursor,'opaque_-='); pages.previous(); assert.equal(pages.cursor,undefined); pages.reset(); assert.equal(pages.next({ items: [], next_cursor: null }),false)
  let attempts = 0
  assert.equal(await pollUntil({ signal, query: async () => ++attempts, done: v => v === 2, budgetMs: 200, intervalMs: 10 }),2)
  await assert.rejects(pollUntil({ signal, query: async () => 0, done: () => false, budgetMs: 20, intervalMs: 10 }),e => e.problem.code === 'POLL_EXPIRED')
  await assert.rejects(pollUntil({ signal, query: () => new Promise(() => {}), done: () => false, budgetMs: 20 }),e => e.problem.code === 'POLL_EXPIRED')
  const scope = createRequestScope(); const pending = pollUntil({ signal: scope.signal, query: async () => 0, done: () => false, budgetMs: 500, intervalMs: 100 }); scope.cancel(); await assert.rejects(pending,e => e.failure === 'cancelled')
  let admission = 0
  const { APIError } = await modules.load('data/errors')
  assert.equal(await pollUntil({ signal, query: async () => { if (++admission === 1) throw new APIError({ code: 'OBSERVATION_BUSY' },409); return true }, done: Boolean, budgetMs: 100, intervalMs: 10, retryObservationAdmission: true }),true)
  const memory = new Map(), storage = { getItem: k => memory.get(k) ?? null, setItem: (k,v) => memory.set(k,v), removeItem: k => memory.delete(k) }
  const draft = { id: 'draft-a', feature: 'routes', name: 'Safe draft', nodeIds: [id('node')], routeIds: [], updatedAt: now }
  const store = createLiveDraftStore({ mode: 'live', instance: 'one', subject: 'admin' },storage); store.save(draft); assert.equal(store.load(draft.id).name,draft.name)
  for (const bad of [{ token: 'x' },{ data: { password: 'x' } },{ name: 'https://secret.invalid' },{ name: 'proxies:\n  password: secret' },{ response: wire },{ data: { yaml: 'text' } }]) assert.throws(() => store.save({ ...draft, ...bad }))
  assert.equal(createLiveDraftStore({ mode: 'live', instance: 'two', subject: 'admin' },storage).load(draft.id),undefined)
  assert.equal(createLiveDraftStore({ mode: 'live', instance: 'one', subject: 'another' },storage).load(draft.id),undefined)
  const references = createTaskReferences(); assert.equal(references.source(taskWire),undefined); references.remember(taskWire.id,{ kind: 'route', id: pin.id }); assert.equal(references.source(taskWire).kind,'route'); references.clear(); assert.equal(references.source(taskWire),undefined); assert.equal(taskLocation(taskWire.id).params.releaseId,taskWire.id)
  const { createSafeReturnTo } = await modules.load('app/query'), router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/nodes/:nodeId', name: 'node-detail', component: {} },{ path: '/login', name: 'login', component: {} },{ path: '/:pathMatch(.*)*', name: 'not-found', component: {} }] }), safe = createSafeReturnTo(router.resolve)
  assert.equal(safe('/nodes/'+id('node')+'?tab=dns&token=x'),'/nodes/'+id('node')+'?tab=dns'); for (const bad of ['//evil.invalid','/login','/nodes/%5Cevil','/nodes/%0Aevil']) assert.equal(safe(bad),undefined)
  // Wire families: safe projections, omitted detail fields, nulls, full Pin and draft port=0.
  const endpoint = { host: 'example.invalid', port: 0, protocol: 'vless', cipher: '', server_name: 'example.invalid', reality_public_key: 'public', short_id: 'abcd' }
  assert.equal(D.route({ pin, name: 'Draft', hops: [{ node_id: id('node'), node_config: pin, dns: pin, endpoint, dial_ip: '127.0.0.1' }], egress: pin, egress_is_default: true, business_udp: false, published: null }).hops[0].endpoint.port,0)
  assert.equal(D.route({ pin, name: 'List', egress: pin, egress_is_default: true, business_udp: false, published: null }).hops,undefined)
  assert.equal(D.catalog({ pin, name: 'Catalog', credential_ref: 'hidden' }).credential_ref,undefined)
  for (const protocol of ['ss2022', 'trojan', 'vless', 'hysteria2', 'tuic', 'anytls']) {
    assert.equal(D.endpoint({ ...endpoint, protocol }).protocol, protocol)
  }
  assert.equal(D.route({ pin, name: 'List', egress: pin, egress_is_default: true, business_udp: false, published: pin, published_business_udp: true }).published_business_udp, true)
  const preparation = { node_id: id('node'), revision: 2, prepared_revision: 2, dns: { pin, bootstrap: ['127.0.0.1'], resolvers: ['127.0.0.1'], ipv6: false }, sockets: [], dependencies: [], observation: null }
  assert.equal(D.preparation(preparation).observation,null)
  assert.throws(() => D.preparation({ ...preparation, dependencies: new Array(202).fill(id('node')) }))
  assert.equal(D.egress({ pin, name: 'Default', node_id: id('node'), verification: 'not_checked', target: { node_id: id('node'), type: 'node_default', interface: '', host: '', dial_ip: '', port: 0, authenticated: false } }).target.port,0)
  const sub = { id: id('subscription'), name: 'Sub', revision: 1, updated_at: now, expires_at: now, revoked_at: null, profile: pin, entries: [], sync: 'pending', preferences: { mode: 'tun', ipv6: false, business_udp: false, all_routes_group: true, group_by_exit: false, selections: [], dns: { bootstrap: [], proxy_servers: [], business: [] } }, desired_revision: 1, confirmed_revision: null, operations: [] }
  assert.equal(D.subscription({ ...sub, token: 'hidden' }).token,undefined); assert.equal(D.subscription(sub).confirmed_revision,null)
  const entry = { id: id('entry'), identity_id: id('identity'), generation: 1, route: pin, name: 'Pinned', expires_at: now, revoked_at: null, sync: 'confirmed', cleanup: 'none', protocol: 'tuic', business_udp: true }
  assert.equal(D.subscription({ ...sub, entries: [entry] }).entries[0].business_udp, true)
  assert.throws(() => D.subscription({ ...sub, entries: [{ ...entry, business_udp: 'true' }] }))
  assert.throws(() => D.subscription({ ...sub, operations: new Array(1025).fill({}) }))
  assert.equal(D.downloadLink('https://download.example.invalid')({ download_url: 'https://download.example.invalid/subscriptions/v1/config/'+'a'.repeat(43) }).download_url.startsWith('https:'),true)
  for (const link of ['https://evil.invalid/subscriptions/v1/config/'+'a'.repeat(43),'http://download.example.invalid/subscriptions/v1/config/'+'a'.repeat(43),'https://download.example.invalid/subscriptions/v1/provider/'+'a'.repeat(43)]) assert.throws(() => D.downloadLink('https://download.example.invalid')({ download_url: link }))
  let expireCalls = 0
  const expiring = createLiveContext({ fetcher: async () => { expireCalls++; return new Response(JSON.stringify({ username: 'admin', expires_at: new Date(Date.now()+25).toISOString(), csrf_token: 'a'.repeat(43) }),{ headers: { 'Content-Type': 'application/json' } }) } })
  await Promise.all([expiring.session.restore(signal),expiring.session.restore(signal)]); assert.equal(expireCalls,1,'concurrent restore deduplicates')
  await new Promise(resolve => setTimeout(resolve,40)); assert.equal(expiring.session.state.value.state,'anonymous'); expiring.dispose()
  const expiredScope = new AbortController(), scopedStore = createLiveDraftStore({ mode: 'live', instance: 'one', subject: 'admin' },storage,expiredScope.signal)
  expiredScope.abort(); assert.throws(() => scopedStore.save(draft),e => e.problem.code === 'DRAFT_SCOPE_EXPIRED')
  const disposed = createLiveContext({ fetcher: async () => { throw Error('must never be called') } }); disposed.dispose()
  await assert.rejects(disposed.read.nodes({},signal),e => e.failure === 'cancelled')
  // A late old logout must not erase a newer login's memory session.
  let releaseLogout
  const racing = createLiveContext({ fetcher: async path => {
    if (path.endsWith('/logout')) return new Promise(resolve => { releaseLogout = resolve })
    if (path.endsWith('/login')) return new Response(null,{ status: 204 })
    return new Response(JSON.stringify({ username: 'admin', expires_at: new Date(Date.now()+60000).toISOString(), csrf_token: 'a'.repeat(43) }),{ headers: { 'Content-Type': 'application/json' } })
  } })
  await racing.session.login('admin','in memory',signal)
  const oldLogout = racing.session.logout(signal); oldLogout.catch(() => {})
  await racing.session.login('admin','newer in memory',signal)
  releaseLogout(new Response(null,{ status: 204 })); await assert.rejects(oldLogout)
  assert.equal(racing.session.state.value.state,'authenticated'); racing.dispose()
  // A delayed log response for another node must never populate Activity.
  const { readNodeLogs } = await modules.load('data/node-logs')
  const publicEntry = { time: now, level: 'INFO', msg: 'Agent started' }
  const tail = { contract: 'meshstrata.node.logs.v1', node_id: wire.id,
    records: [{ ...publicEntry, ignored: 'private' }], truncated: false, skipped: 0 }
  const logAPI = createHTTP({ csrf: () => 'test', fetcher: async () => Response.json(tail) })
  assert.deepEqual((await readNodeLogs(logAPI, wire.id, 1, 4096, signal)).records, [publicEntry])
  tail.node_id = 'node_' + '2'.repeat(32)
  await assert.rejects(readNodeLogs(logAPI, wire.id, 1, 4096, signal), e => e.problem.code === 'INVALID_API_RESPONSE')
  console.log('I04-P1 data boundaries passed: HTTP/decoders/session/CSRF/statuses/replay/CAS/generation/cancellation/pagination/polling/drafts/references/demo-live isolation')
} finally { await modules.cleanup() }
