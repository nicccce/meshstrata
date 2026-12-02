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
  const { readyPublicHop,samePreparedHop } = await modules.load('data/prepared-route')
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
  for (const name of ['settings']) { await router.push(`/${name}`); assert.equal(router.currentRoute.value.name,'live-unavailable') }
  flags.catalog=false; await live.refreshCapabilities(live.signal)
  assert.equal(livePageAvailable(live,'subscription-new'),false); assert.equal(livePageAvailable(live,'subscriptions'),true)
  await router.push('/subscription-new'); assert.equal(router.currentRoute.value.name,'live-unavailable')
  const originalSignal=live.signal
  await live.session.logout(live.lifecycleSignal); assert.equal(originalSignal.aborted,true)
  await router.push('/routes'); assert.equal(router.currentRoute.value.name,'login')
  assert.equal(liveDestination(createDemoContext(),'nodes'),undefined)
  const pin = {id:'socket_'+'1'.repeat(32),revision:1,digest:'a'.repeat(64)}
  const hop = {node_id:'node_'+'1'.repeat(32),node_revision:2,node_config:pin,socket:pin,dns:{...pin,id:'dns_'+'1'.repeat(32)},dial_ip:'192.0.2.1',endpoint:{host:'192.0.2.1'}}
  const status = {node_id:hop.node_id,state:'ready',expires_at:new Date(Date.now()+60000).toISOString(),prepared:{hop,preparation:{observation:{current:true,expires_at:new Date(Date.now()+10000).toISOString()}}}}
  assert.equal(readyPublicHop(status,hop.node_id).hop,hop)
  for (const value of [{...status,state:'stale'},{...status,expires_at:'2000-01-01T00:00:00Z'},{...status,prepared:{...status.prepared,preparation:{observation:{current:true,expires_at:'2000-01-01T00:00:00Z'}}}}]) assert.throws(()=>readyPublicHop(value,hop.node_id))
  assert.equal(samePreparedHop(hop,{...hop}),true); assert.equal(samePreparedHop(hop,{...hop,node_revision:3}),false); assert.equal(samePreparedHop(hop,{...hop,socket:{...pin,digest:'b'.repeat(64)}}),false)
  live.dispose()
} finally { await modules.cleanup() }
const api = await readFile(resolve(src,'api.ts'),'utf8'); assert.ok(!/await fetch\(/.test(api),'legacy system read must use shared HTTP')
console.log(`Live dependency boundary passed: ${visited.size} shared modules, no demo/feature state or storage dependency; session restoration, CSRF logout, page capability gates, unsupported pages and ready material expiry checked`)
