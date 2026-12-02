import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { resolve } from 'node:path'
import { loadModules } from './loader.mjs'
const chunks = []; for await (const chunk of process.stdin) chunks.push(chunk)
const input = JSON.parse(Buffer.concat(chunks).toString()); chunks.length = 0
const modules = await loadModules(resolve(process.argv[2] ?? '.'))
let context, phase = 'load'
try {
  const { createLiveContext } = await modules.load('data/context'), { createB10 } = await modules.load('data/b10/index')
  const { newMutation, mutationIntent } = await modules.load('data/mutation'), D = await modules.load('data/decoder')
  const signal = new AbortController().signal
  let cookie = '', drop = false, bodies = []
  const browserFetch = async (path,options) => {
    assert.equal(options.headers.Origin,undefined); assert.equal(options.headers.Cookie,undefined)
    const response = await fetch(new URL(path,input.origin),{ ...options, headers: { ...options.headers, Origin: input.origin, ...(cookie ? { Cookie: cookie } : {}) } })
    if (response.headers.get('set-cookie')) cookie = response.headers.get('set-cookie').split(';')[0]
    if (path.endsWith('/preparation') && response.ok) { const v = await response.clone().json(); process.stdout.write('Preparation response shape: '+JSON.stringify({dependencies:Array.isArray(v.dependencies)?'array':v.dependencies===null?'null':typeof v.dependencies,sockets:Array.isArray(v.sockets)?'array':typeof v.sockets,observation:v.observation===null?'null':typeof v.observation})+'\n') }
    if (path === '/api/v1/egress-targets' && options.method === 'POST') {
      bodies.push(options.body)
      if (drop) { drop = false; await response.arrayBuffer(); throw Error('injected response loss') }
    }
    return response
  }
  phase = 'login'; context = createLiveContext({ fetcher: browserFetch })
  await context.session.login(input.username,input.password,signal); await context.refreshCapabilities(signal)
  assert.equal(context.capabilities.routes,true); assert.equal(context.capabilities.dualReality,false)
  const b = createB10(context.services())
  phase = 'node'; const node = await context.api.request({ method: 'POST',path:'/api/v1/nodes',body: { ...newMutation(0), name:'B10 exit fixture',connection_mode:'direct',role:'node',control_address:'127.0.0.1:19443',proxy_address:'192.0.2.10' },signal,decode:D.object({node_id:D.id,revision:D.revision}) })
  phase = 'preparation'
  const digest = value => createHash('sha256').update(JSON.stringify(value)).digest('hex')
  const dnsBody = { bootstrap:['192.0.2.53'],resolvers:['udp://192.0.2.53:53'],ipv6:false }
  const dns = { pin:{id:'dns_'+'5'.repeat(32),revision:1,digest:digest(dnsBody)},...dnsBody }
  const spec = { address:'127.0.0.1',requested_port:0,transport:'tcp',certificate:null,private_key:null,reality_key:null,reality_destination:'',server_names:[],short_ids:[] }
  const sockets = [{protocol:'ss2022',pin:{id:'socket_'+'6'.repeat(32),revision:1,digest:digest(spec)},spec,pool_first:31000,pool_last:31010}]
  const prepared = await context.api.request({ method:'PUT',path:`/api/v1/nodes/${node.node_id}/preparation`,body:{ ...newMutation(node.revision),dns,sockets },signal,decode:D.object({dns:D.dns,sockets:D.array(D.socket),observation:D.nullable(D.object({revision:D.revision}))}) })
  assert.equal(prepared.observation,null)
  // P1 returns dependencies:null for a newly prepared node. Keep strict shared decoder behavior; this is test-only projection.
  await assert.rejects(context.read.preparation(node.node_id,signal),e => e.problem.code === 'INVALID_API_RESPONSE')
  phase = 'target-lost-replay'; drop = true
  const intent = b.nodeDefault('B10 Node Default',node.node_id)
  await assert.rejects(intent.execute(signal),e => e.problem.code === 'OUTCOME_UNKNOWN')
  const target = await intent.execute(signal)
  assert.equal(bodies[0],bodies[1]); bodies.length = 0
  const targetDetail = await b.read.egressTarget(target.pin.id,signal)
  assert.equal(targetDetail.target.type,'node_default'); assert.equal(targetDetail.node_id,node.node_id); assert.equal(targetDetail.verification,'not_checked')
  const targetList = await b.read.egressTargets({limit:1},signal,node.node_id)
  assert.equal(targetList.items.length,1); assert.equal(targetList.items[0].target,undefined)
  phase = 'policy'; const policy = await b.matchPolicy('B10 single MATCH',node.node_id,prepared.dns.pin,target.pin).execute(signal)
  const policyDetail = await b.read.egressPolicy(policy.pin.id,signal)
  assert.deepEqual(policyDetail.dns,prepared.dns.pin); assert.deepEqual(policyDetail.rules,[{destination:'MATCH',target:target.pin,no_resolve:false}])
  assert.deepEqual(policyDetail.targets,[target.pin])
  phase = 'route-draft'; const draft = await b.saveRoute({name:'B10 fixed draft',hops:[{node_id:node.node_id,node_config:prepared.sockets[0].pin,dns:prepared.dns.pin,endpoint:{host:'192.0.2.10',port:0,protocol:'ss2022',cipher:'2022-blake3-aes-128-gcm',server_name:'',reality_public_key:'',short_id:''},dial_ip:'192.0.2.10'}],egress:policy.pin,egress_is_default:true,business_udp:false}).execute(signal)
  const reread = await b.read.route(draft.pin.id,signal); assert.deepEqual(reread.pin,draft.pin); assert.deepEqual(reread.hops[0].node_config,prepared.sockets[0].pin)
  phase = 'real-blocked-review'; const review = await b.review(draft.pin,signal)
  assert.ok(review.blocking.length > 0); assert.equal(draft.published,null)
  phase = 'CAS409'; const updated = await b.saveRoute({ ...reread,name:'B10 draft revision 2' },draft.pin).execute(signal)
  await assert.rejects(b.saveRoute({ ...reread,name:'B10 stale' },draft.pin).execute(signal),e => e.status === 409 && e.problem.current_revision === updated.pin.revision)
  phase = 'reference-block'; const refs = await b.read.references('egress-targets',target.pin.id,{limit:10},signal)
  assert.ok(refs.items.includes(policy.pin.id)); await assert.rejects(b.archive('egress-targets',target.pin).execute(signal),e => e.problem.code === 'DEPENDENCY_IN_USE')
  phase = 'missing404'; await assert.rejects(b.read.route('route_'+'f'.repeat(32),signal),e => e.status === 404)
  process.stdout.write('B10 real P1 binary HTTPS/SQLite passed: actual preparation DNS/socket Pin, Node Default target lost-response exact replay/read/list, single MATCH policy, route draft/re-read/revision409, honestly blocked review without Agent, references/archive block,404. Known P1 preparation dependencies:null decoder gap retained. No publish/Agent/forwarding validation.\n')
  await context.session.logout(signal)
} catch (e) { process.stderr.write(`B10 real closure failed at ${phase}: ${e.problem?.code ?? e.name} status=${e.status ?? 0} (raw diagnostics suppressed)\n`); process.exitCode = 1 }
finally { input.password=''; context?.dispose(); await modules.cleanup() }
