import assert from 'node:assert/strict'
import { loadDataModules } from './data-test-loader.mjs'
const chunks = []; for await (const chunk of process.stdin) chunks.push(chunk)
const input = JSON.parse(Buffer.concat(chunks).toString()); chunks.length = 0
const modules = await loadDataModules()
let context, phase = 'load'
try {
  const { createLiveContext } = await modules.load('data/context'), { createHTTP } = await modules.load('data/http')
  const D = await modules.load('data/decoder'), { newMutation, mutationIntent } = await modules.load('data/mutation')
  let cookie = '', dropRename = true
  // Test-only browser emulation: native Node fetch has no cookie jar/automatic Origin.
  // Production createHTTP never writes Origin/Cookie and accepts only relative paths.
  const browserFetch = async (path,options) => {
    assert.ok(path.startsWith('/api/v1/')); assert.equal(options.headers.Origin,undefined); assert.equal(options.headers.Cookie,undefined)
    const response = await fetch(new URL(path,input.origin),{ ...options, headers: { ...options.headers, Origin: input.origin, ...(cookie ? { Cookie: cookie } : {}) } })
    const setCookie = response.headers.get('set-cookie'); if (setCookie) cookie = setCookie.split(';')[0]
    if (options.method === 'PATCH' && dropRename) { dropRename = false; await response.arrayBuffer(); throw Error('injected lost response') }
    return response
  }
  const signal = new AbortController().signal
  context = createLiveContext({ fetcher: browserFetch })
  assert.equal(await context.session.restore(signal),null)
  await context.session.login(input.username,input.password,signal)
  const capabilities = await context.refreshCapabilities(signal)
  assert.equal(capabilities.routes,true); assert.equal(capabilities.nodeSetup,false); assert.equal(capabilities.cleanupStatus,false)
  phase = 'node-create'
  const before = await context.read.nodes({},signal); assert.equal(before.items.length,0)
  const created = await context.api.request({ method: 'POST', path: '/api/v1/nodes', body: { ...newMutation(0), name: 'adapter-node', connection_mode: 'direct', role: 'node', control_address: '127.0.0.1:9443', proxy_address: '127.0.0.1' }, signal, decode: D.object({ node_id: D.id, revision: D.revision }) })
  const node = await context.read.node(created.node_id,signal)
  phase = 'rename-replay'
  const rename = mutationIntent(context.api,{ method: 'PATCH', path: '/api/v1/nodes/'+node.id, body: { ...newMutation(node.revision), name: 'adapter-renamed' }, signal, decode: D.node })
  await assert.rejects(rename.execute(signal),e => e.problem.code === 'OUTCOME_UNKNOWN')
  const replayed = await rename.execute(signal); assert.equal(replayed.name,'adapter-renamed'); assert.equal(replayed.revision,node.revision+1)
  await assert.rejects(context.data.renameNode(node.id,'stale',newMutation(node.revision),signal),e => e.status === 409 && e.problem.current_revision === replayed.revision)
  const badCSRF = createHTTP({ fetcher: browserFetch, csrf: () => 'invalid' })
  await assert.rejects(badCSRF.request({ method: 'PATCH', path: '/api/v1/nodes/'+node.id, body: { ...newMutation(replayed.revision), name: 'forbidden' }, signal, decode: D.node }),e => e.status === 403)
  phase = 'remove-task'
  const accepted = await context.api.request({ method: 'POST', path: '/api/v1/nodes/'+node.id+'/remove', body: newMutation(replayed.revision), signal, decode: D.taskAccepted })
  const task = await context.read.task(accepted.task_id,signal); assert.equal(task.id,accepted.task_id)
  // A synchronous catalog result is also 202, with a real Pin rather than a Task.
  phase = 'profile'
  const profile = await context.api.request({ method: 'POST', path: '/api/v1/rule-profiles', body: { ...newMutation(0), name: 'Safe default', source: 'MATCH,All-Proxies', sets: [] }, signal, decode: D.pinAccepted })
  assert.equal((await context.read.profile(profile.pin.id,signal)).source,'MATCH,All-Proxies')
  await assert.rejects(context.api.request({ method: 'POST', path: '/api/v1/rule-profiles', body: { ...newMutation(0), name: 'Invalid', source: 'INVALID', sets: [] }, signal, decode: D.pinAccepted }),e => e.status === 400 && e.issues.length > 0)
  phase = 'password-logout'
  await context.session.changePassword(input.password,'adapter-new-password-2026',signal)
  const revoked = createHTTP({ fetcher: browserFetch }); await assert.rejects(revoked.request({ method: 'GET', path: '/api/v1/nodes', signal, decode: D.page(D.node) }),e => e.status === 401)
  await context.session.login(input.username,'adapter-new-password-2026',signal); await context.session.logout(signal)
  assert.equal(await context.session.restore(signal),null)
} catch {
  // Even assertion diagnostics must not serialize unexpected secret-bearing values.
  process.stderr.write(`I04-P1 real adapter check failed in ${phase} (raw diagnostics suppressed)\n`); process.exitCode = 1
} finally { context?.dispose(); input.password = ''; await modules.cleanup() }
