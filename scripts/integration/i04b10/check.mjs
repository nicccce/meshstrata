import assert from 'node:assert/strict'
import { resolve } from 'node:path'
import { readFile, readdir } from 'node:fs/promises'
import { loadModules } from './loader.mjs'
const root = resolve(process.argv[2] ?? '.'), modules = await loadModules(root)
let phase = 'load', count = 0
try {
  const { createB10, dualRealityInput, fingerprint, routeInput } = await modules.load('data/b10/index')
  const { createReviewState, createMutationSlot } = await modules.load('data/b10/state')
  const { createHTTP } = await modules.load('data/http'), { createSharedRead } = await modules.load('data/read')
  const { createRequestScope, createCursorPages } = await modules.load('data/operations')
  const D = await modules.load('data/decoder')
  const pin = (prefix,n=1,d='a') => ({ id: prefix+'_'+'1'.repeat(32), revision: n, digest: d.repeat(64) })
  const nodeID = 'node_'+'2'.repeat(32), targetPin = pin('egresstarget'), policyPin = pin('egresspolicy'), routePin = pin('route'), dns = pin('dns'), socket = pin('socket')
  const endpoint = { host: 'relay.example', port: 0, protocol: 'vless', cipher: '', server_name: 'www.example', reality_public_key: 'b'.repeat(43), short_id: 'abcd' }
  const hop = { node_id: nodeID, node_revision: 3, node_config: socket, socket, dns, endpoint, dial_ip: '192.0.2.10' }
  const input = dualRealityInput('fixed', { ingress: hop, exit: { ...hop, node_id: 'node_'+'3'.repeat(32) }, egress: policyPin, business_udp: false })
  assert.deepEqual(input.hops.map(h => h.node_config),[socket,socket]); assert.equal(input.business_udp,false)
  assert.throws(() => dualRealityInput('bad',{ ingress: { ...hop, node_config: pin('node') }, exit: { ...hop,node_id: 'node_'+'3'.repeat(32) },egress:policyPin,business_udp:false }))
  assert.throws(() => routeInput({ pin: routePin, name: 'list only', egress: policyPin, egress_is_default: true, business_udp: false, published: null }))
  count += 4
  let mode = 'normal', requests = [], savedRoute = { ...input, pin: routePin, published: null, private_key: 'DROP_SERVER_FIELD' }
  const api = createHTTP({ csrf: () => 'csrf-memory', fetcher: async (path, options) => {
    const body = options.body ? JSON.parse(options.body) : undefined
    requests.push({ path, method: options.method, body, raw: options.body })
    assert.equal(options.headers.Origin,undefined); assert.equal(options.credentials,'same-origin')
    if (mode === '404') return Response.json({ error: { code: 'NOT_FOUND' } },{ status: 404 })
    if (mode === '409') return Response.json({ error: { code: 'REVISION_CONFLICT', current_revision: 8 } },{ status: 409 })
    if (mode === 'drop') { mode = 'normal'; throw Error('injected lost response') }
    if (path.endsWith('/publish')) return Response.json({ task_id: 'task_'+'4'.repeat(32) },{ status: 202 })
    if (path.endsWith('/validate')) return Response.json({ pin: routePin,nodes: [nodeID],blocking: [],warnings: [] },{ status: 202 })
    if (path === '/api/v1/routes') return Response.json(savedRoute,{ status: 202 })
    if (path === '/api/v1/egress-targets') return Response.json({ pin: targetPin },{ status: 202 })
    if (path === '/api/v1/egress-policies') return Response.json({ pin: policyPin },{ status: 202 })
    if (options.method === 'DELETE') return Response.json({ id: routePin.id, archived: true, cleanup: 'pending' },{ status: 202 })
    return Response.json(savedRoute)
  } })
  const services = { api, read: createSharedRead(api), capabilities: { routes:true,egress:true,nodeSetup:false,dualReality:false }, session: {} }, b = createB10(services), signal = new AbortController().signal
  assert.equal(b.quickAvailable(),false)
  phase = 'real-shape-202'
  const saved = await b.saveRoute(input).execute(signal)
  assert.equal(saved.private_key,undefined); assert.deepEqual(saved.pin,routePin); assert.equal(saved.hops[0].endpoint.port,0)
  const target = await b.nodeDefault('Node default',nodeID).execute(signal)
  assert.deepEqual(target.pin,targetPin); assert.deepEqual(requests.at(-1).body.target,{ node_id:nodeID,type:'node_default',interface:'',host:'',dial_ip:'',port:0,authenticated:false })
  await b.matchPolicy('MATCH',nodeID,dns,target.pin).execute(signal)
  assert.deepEqual(requests.at(-1).body.rules,[{ destination:'MATCH',target:targetPin,no_resolve:false }]); assert.deepEqual(requests.at(-1).body.dns,dns)
  const review = await b.review(routePin,signal); assert.deepEqual(review.pin,routePin)
  const state = createReviewState(); state.saved(input,saved); state.accept(input,review); assert.equal(state.canPublish(input,routePin),true)
  const changed = structuredClone(input); changed.egress.digest = 'f'.repeat(64); assert.equal(state.canPublish(changed,routePin),false)
  state.invalidate(); assert.equal(state.canPublish(input,routePin),false); assert.throws(() => state.accept(changed,review))
  assert.ok((await b.publish(routePin,'2026-11-27T10:00:00Z').execute(signal)).task_id)
  assert.equal((await b.archive('routes',routePin).execute(signal)).cleanup,'pending')
  count += 12
  phase = '404-409'
  mode = '404'; await assert.rejects(b.read.route(routePin.id,signal),e => e.status === 404)
  mode = '409'; await assert.rejects(b.saveRoute(input,routePin).execute(signal),e => e.status === 409 && e.problem.current_revision === 8)
  assert.equal(fingerprint(input),fingerprint(routeInput(saved))); count += 3
  phase = 'exact-replay'
  mode = 'drop'; const slot = createMutationSlot(), intent = b.saveRoute(input,routePin)
  await assert.rejects(slot.run(intent,signal),e => e.failure === 'unknown_outcome')
  assert.equal(slot.unknown,true); const original = requests.at(-1)
  assert.throws(() => slot.run(b.saveRoute(input,routePin),signal),e => e.problem.code === 'UNKNOWN_INTENT_PENDING')
  await slot.replay(signal); const replay = requests.at(-1)
  assert.equal(original.raw,replay.raw); assert.equal(original.path,replay.path); assert.equal(slot.unknown,false); count += 6
  phase = 'cancel-generation'
  let finish
  const scope = createRequestScope(), pending = scope.run(() => new Promise(resolve => { finish = resolve }))
  scope.cancel(); finish(saved); await assert.rejects(pending,e => e.failure === 'cancelled')
  const stale = b.saveRoute(input,routePin); api.invalidate(); await assert.rejects(stale.execute(signal),e => e.problem.code === 'SESSION_CHANGED')
  const cursors = createCursorPages(); cursors.next({ items:[],next_cursor:'opaque_ABC=' }); assert.equal(cursors.cursor,'opaque_ABC='); cursors.previous(); assert.equal(cursors.cursor,undefined); count += 4
  phase = 'live-source-boundary'
  for (const feature of ['routes','route-editor','egress']) {
    for (const file of await readdir(resolve(root,`controller/web/src/features/${feature}`))) {
      if (!file.startsWith('Live') && file !== 'live.ts') continue
      const raw = await readFile(resolve(root,`controller/web/src/features/${feature}/${file}`),'utf8')
      assert.ok(!/demo\/|useWorkspace|useSimulatedTask|localStorage|sessionStorage|\bfetch\s*\(/.test(raw),file)
    }
  }
  for (const path of ['routes/RoutesPage','routes/RouteDetailPage','route-editor/RouteEditorPage']) {
    const raw = await readFile(resolve(root,`controller/web/src/features/${path}.vue`),'utf8')
    assert.ok(raw.includes('defineAsyncComponent')); assert.ok(!/useWorkspace|useSimulatedTask/.test(raw))
  }
  count += 4
  process.stdout.write(`B10 checks passed (${count} assertions/groups): Pin, real 202 shapes, Node Default/MATCH, review invalidation, 404/409, exact replay, generation/cursor, live boundary.\n`)
} catch (e) { process.stderr.write(`B10 check failure in ${phase}: ${e.name}: ${e.message}\n`); process.exitCode = 1 }
finally { await modules.cleanup() }
