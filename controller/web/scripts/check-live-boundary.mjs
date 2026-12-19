import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { resolve, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import ts from 'typescript'
import { loadDataModules } from './data-test-loader.mjs'
import { createRouter, createMemoryHistory } from 'vue-router'
const src = fileURLToPath(new URL('../src/',import.meta.url)), visited = new Set()
async function walk(path) {
  if (visited.has(path)) return; visited.add(path)
  const raw = await readFile(path,'utf8'), ast = ts.createSourceFile(path,raw,ts.ScriptTarget.Latest,true)
  assert.ok(!/console\.|localStorage|sessionSecrets|useSimulatedTask|demo\/workspace|demo\/seeds/.test(raw),`live dependency crosses boundary: ${path}`)
  for (const statement of ast.statements) {
    if (!ts.isImportDeclaration(statement) || statement.importClause?.isTypeOnly || !ts.isStringLiteral(statement.moduleSpecifier)) continue
    const specifier = statement.moduleSpecifier.text
    if (specifier.startsWith('.')) { assert.ok(!specifier.includes('features/')); await walk(resolve(dirname(path),`${specifier}.ts`)) }
  }
}
await walk(resolve(src,'data/context.ts'))
await walk(resolve(src,'data/prepared-route.ts'))
await walk(resolve(src,'data/node-setup.ts'))
await walk(resolve(src,'data/installer.ts'))
const modules = await loadDataModules()
try {
  const { createLiveContext,createDemoContext } = await modules.load('data/context')
  const { liveDestination,livePageAvailable } = await modules.load('app/access')
  const { restoreLiveSession } = await modules.load('app/live-session')
  const { readyPublicHop,samePreparedHop,createPreparedRoute } = await modules.load('data/prepared-route')
  const { decodeSetupStatus } = await modules.load('data/quick-setup')
  const { socket } = await modules.load('data/decoder')
  let loggedIn = false
  const flags = { auth:true,nodes:true,tasks:true,preparation:true,routes:true,catalog:true,egress:true,subscriptions:true }
  const live = createLiveContext({ fetcher: async (path,options) => {
    if (path.endsWith('/login')) { loggedIn = true; return new Response(null,{status:204}) }
    if (path.endsWith('/logout')) { assert.ok(options.headers['X-CSRF-Token']); loggedIn = false; return new Response(null,{status:204}) }
    const value = path.endsWith('/session') ? loggedIn ? {username:'admin',expires_at:new Date(Date.now()+60000).toISOString(),csrf_token:'a'.repeat(43)} : {error:{code:'UNAUTHENTICATED'}} : {contract:'meshstrata.frontend.v1',instance_id:'live_test',api:flags,journeys:{node_setup:'unavailable',dual_reality:'unavailable',cleanup_status:'unavailable',bounded_logs:'unavailable'}}
    return new Response(JSON.stringify(value),{status:path.endsWith('/session') && !loggedIn ? 401 : 200,headers:{'content-type':'application/json'}})
  } })
  const router = createRouter({history:createMemoryHistory(),routes:['login','routes','route-new','nodes','node-new','node-detail','settings','subscriptions','subscription-new','release-detail','live-unavailable'].map(name=>({path:`/${name}`,name,component:{}}))})
  router.beforeEach(async to => { await restoreLiveSession(live); const name = liveDestination(live,String(to.name)); if (name) return {name} })
  await router.push('/route-new'); assert.equal(router.currentRoute.value.name,'login')
  await live.session.login('admin','only memory',live.lifecycleSignal)
  await router.push('/route-new'); assert.equal(router.currentRoute.value.name,'route-new')
  for (const name of ['routes','nodes','node-new','node-detail','subscriptions','subscription-new','release-detail']) { await router.push(`/${name}`); assert.equal(router.currentRoute.value.name,name) }
  await router.push('/settings'); assert.equal(router.currentRoute.value.name,'settings')
  flags.catalog=false; await live.refreshCapabilities(live.signal)
  assert.equal(livePageAvailable(live,'subscription-new'),false); assert.equal(livePageAvailable(live,'subscriptions'),true)
  await router.push('/subscription-new'); assert.equal(router.currentRoute.value.name,'live-unavailable')
  const originalSignal=live.signal
  await live.session.logout(live.lifecycleSignal); assert.equal(originalSignal.aborted,true)
  await router.push('/routes'); assert.equal(router.currentRoute.value.name,'login')
  assert.equal(liveDestination(createDemoContext(),'nodes'),undefined)
  const pin = {id:'socket_'+'1'.repeat(32),revision:1,digest:'a'.repeat(64)}
  const endpoint = {host:'192.0.2.1',port:23450,protocol:'vless',cipher:'',server_name:'test.example',reality_public_key:'a'.repeat(43),short_id:'0123'}
  const dns = {pin:{...pin,id:'dns_'+'1'.repeat(32)},bootstrap:['192.0.2.53'],resolvers:['192.0.2.53'],ipv6:false}
  const sockets = [{pin,protocol:'vless',pool_first:23450,pool_last:23451,spec:{address:'0.0.0.0',requested_port:23450,transport:'tcp',certificate:null,private_key:null,reality_key:null,reality_destination:'192.0.2.10:443',server_names:['test.example'],short_ids:['0123']}}]
  const fixed = { ...sockets[0], pool_first: 0, pool_last: 0 }
  assert.deepEqual(socket(fixed), fixed)
  assert.throws(() => socket({ ...fixed, spec: { ...fixed.spec, requested_port: 0 } }))
  assert.throws(() => socket({ ...fixed, pool_last: 23451 }))
  assert.throws(() => socket({ ...sockets[0], pool_last: 23449 }))
  const hop = {node_id:'node_'+'1'.repeat(32),node_revision:4,node_config:pin,socket:pin,dns:dns.pin,dial_ip:'192.0.2.1',endpoint}
  const observation = {revision:4,observed_at:new Date().toISOString(),expires_at:new Date(Date.now()+10000).toISOString(),current:true,capabilities:[]}
  const preparation = {node_id:hop.node_id,revision:4,prepared_revision:2,dns,sockets,dependencies:[],observation}
  const status = {contract:'meshstrata.setup.v1',node_id:hop.node_id,node_revision:4,state:'ready',plan:{...pin,id:'setup_'+'1'.repeat(32)},report:{...pin,id:'report_'+'1'.repeat(32)},observed_at:observation.observed_at,expires_at:'2000-01-01T00:00:00Z',candidate:{dns,sockets,endpoint},prepared:{hop,preparation}}
  const ready = readyPublicHop(decodeSetupStatus(status),hop.node_id)
  assert.equal(ready.preparation.prepared_revision,2)
  assert.equal(ready.hop.node_revision,4)
  assert.equal(ready.expiresAt,Date.parse(observation.expires_at))
  for (const value of [{...preparation,prepared_revision:5},{...preparation,observation:{...observation,revision:2}}]) assert.throws(()=>decodeSetupStatus({...status,prepared:{hop,preparation:value}}))
  for (const value of [{...status,state:'stale'},{...status,prepared:{hop,preparation:{...preparation,observation:{...observation,expires_at:'2000-01-01T00:00:00Z'}}}}]) assert.throws(()=>readyPublicHop(value,hop.node_id))
  assert.equal(samePreparedHop(hop,{...hop}),true); assert.equal(samePreparedHop(hop,{...hop,node_revision:3}),false); assert.equal(samePreparedHop(hop,{...hop,socket:{...pin,digest:'b'.repeat(64)}}),false)
  let current = true
  const manual = createPreparedRoute({
    api: { request: ({ path }) => path.endsWith('/setup') ? { state: 'unplanned' } : { api: flags } },
    read: {
      node: () => ({ id: hop.node_id, mode: 'direct', revision: 4, name: 'Manual', address: endpoint.host }),
      preparation: () => ({ ...preparation, observation: { ...observation, current, capabilities: [{ protocol: 'tuic', available: true, business_udp: 'not_checked' }] },
        sockets: [{ ...sockets[0], protocol: 'tuic', spec: { ...sockets[0].spec, transport: 'udp' } }] }),
    },
  })
  const signal = new AbortController().signal
  const inventory = await manual.read(hop.node_id, signal)
  assert.equal(inventory.preparation.sockets[0].protocol, 'tuic')
  assert.equal(inventory.hop, undefined)
  current = false
  await assert.rejects(manual.read(hop.node_id, signal), error => error.problem.code === 'PREPARATION_NOT_READY')
  live.dispose()
} finally { await modules.cleanup() }
const api = await readFile(resolve(src,'api.ts'),'utf8'); assert.ok(!/await fetch\(/.test(api),'legacy system read must use shared HTTP')
console.log(`Live dependency boundary passed: ${visited.size} shared modules, no demo/feature state or storage dependency; session restoration, CSRF logout, page capability gates, unsupported pages and ready material expiry checked`)
