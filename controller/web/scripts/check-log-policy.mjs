import assert from 'node:assert/strict'
import { loadDataModules } from './data-test-loader.mjs'
import { policyNodeID, baseLogPolicy, logSettings, nodeLogPolicy } from './log-policy-fixture.mjs'
const modules = await loadDataModules()
try {
  const { createLogPolicy, decodeLogPolicy, decodeLogSettings, validDebugDuration } = await modules.load('data/log-policy')
  const { createHTTP, controlledPath } = await modules.load('data/http')
  const signal = new AbortController().signal, id = policyNodeID(1), startup = logSettings(false)
  assert.equal(decodeLogSettings(startup).controller.report.revision, 0)
  assert.equal(decodeLogSettings(startup).configured, false)
  const legacy = logSettings(false); legacy.policy.level = 'debug'; legacy.controller.report.policy.level = 'debug'; legacy.controller.report.effective_level = 'debug'
  assert.equal(decodeLogSettings(legacy).policy.level, 'debug'); legacy.configured = true; assert.throws(() => decodeLogSettings(legacy))
  assert.equal(decodeLogPolicy({ ...baseLogPolicy(), file_bytes: 300, total_bytes: 200 }).total_bytes, 200)
  for (const values of [{ ...baseLogPolicy(), level: 'debug' }, { ...baseLogPolicy(), file_bytes: 0 }, { ...baseLogPolicy(), files: 1025 }, { ...baseLogPolicy(), total_bytes: 1099511627777 }, { ...baseLogPolicy(), retention_seconds: 1.5 }]) assert.throws(() => decodeLogPolicy(values))
  for (const duration of [0, 3601, NaN, 1.5]) assert.equal(validDebugDuration(duration), false)
  assert.equal(validDebugDuration(1), true); assert.equal(validDebugDuration(3600), true)
  let response = logSettings(true), lose = true
  const requests = [], api = createHTTP({ csrf: () => 'csrf-memory', fetcher: async (path, options) => {
    requests.push({ path, options }); if (lose && options.method === 'POST') { lose = false; throw Error('lost response') }
    return new Response(JSON.stringify(response), { headers: { 'content-type': 'application/json' } })
  } })
  const service = createLogPolicy({ api, capabilities: { nodes: true } })
  await service.read(signal)
  const intent = service.startDebug(1, 7)
  await assert.rejects(intent.execute(signal), e => e.problem.code === 'OUTCOME_UNKNOWN')
  response = { ...response, revision: 2, replayed: true, operation_revision: 2, debug_until: '2026-12-08T08:00:07Z', debug_state: 'active' }
  await intent.execute(signal)
  const posts = requests.filter(request => request.options.method === 'POST'); assert.equal(posts.length, 2); assert.equal(posts[0].options.body, posts[1].options.body)
  const body = JSON.parse(posts[0].options.body); assert.deepEqual(Object.keys(body).sort(), ['duration_seconds', 'expected_revision', 'idempotency_key']); assert.equal(body.duration_seconds, 7); assert.equal(body.expected_revision, 1); assert.equal(posts[0].options.headers['X-CSRF-Token'], 'csrf-memory')
  await service.save(2, { ...baseLogPolicy(), file_bytes: 300, total_bytes: 200 }).execute(signal); assert.equal(requests.at(-1).options.method, 'PUT'); assert.equal(JSON.parse(requests.at(-1).options.body).policy.total_bytes, 200)
  await service.stopDebug(2).execute(signal); assert.equal(requests.at(-1).options.method, 'DELETE'); assert.deepEqual(Object.keys(JSON.parse(requests.at(-1).options.body)).sort(), ['expected_revision', 'idempotency_key'])
  response = nodeLogPolicy(id, logSettings(), 'unsupported'); await service.node(id, signal)
  response = nodeLogPolicy(id, logSettings(), 'confirmed'); await service.refreshNode(id, signal); assert.deepEqual(Object.keys(JSON.parse(requests.at(-1).options.body)), ['request_id']); assert.equal(requests.at(-1).options.method, 'POST'); assert.equal(requests.at(-1).path, `/api/v1/nodes/${id}/logs/policy/refresh`)
  response.node_id = policyNodeID(2); await assert.rejects(service.node(id, signal), e => e.problem.code === 'INVALID_API_RESPONSE')
  for (const [path, method] of [['/api/v1/settings/logs/debug', 'PUT'], [`/api/v1/nodes/${id}/logs/policy/refresh`, 'GET'], ['/api/v1/settings/logs?path=secret', 'GET']]) assert.throws(() => controlledPath(path, method))
  console.log('Log-policy contracts passed: startup/management separation, legitimate independent limits, bounded base/debug inputs, CSRF/CAS, immutable exact replay, explicit refresh-only scope and node association.')
} finally { await modules.cleanup() }
