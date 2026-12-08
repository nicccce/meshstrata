import assert from 'node:assert/strict'
import { loadDataModules } from './data-test-loader.mjs'
import { uid, usageSubscription, usageResult } from './usage-fixture.mjs'
const modules = await loadDataModules()
try {
  const { decodeSubscriptionUsage, createSubscriptionUsage, usageUint64 } = await modules.load('data/subscription-usage')
  const { createHTTP, controlledPath } = await modules.load('data/http')
  const sub = usageSubscription(), id = uid('usageq'), signal = new AbortController().signal
  for (const mode of ['active', 'zero', 'large', 'partial', 'offline', 'unsupported', 'unknown']) {
    const result = decodeSubscriptionUsage(usageResult(sub, id, mode), sub, id)
    if (mode === 'zero') assert.equal(result.totals.active_connections, '0')
    if (mode === 'large') assert.equal(result.totals.active_uploaded_bytes, '18446744073709551615')
    if (['partial', 'offline', 'unsupported', 'unknown'].includes(mode)) assert.equal(result.totals, null)
    assert.deepEqual(result.history, { uploaded_bytes: null, downloaded_bytes: null, connections_established: null })
  }
  for (const value of [0, 18446744073709552000, '18446744073709551616', '-1', '01', '1.1', '']) assert.throws(() => usageUint64(value))
  const change = fn => { const data = usageResult(sub, id); fn(data); return data }
  for (const invalid of [
    change(v => { v.request_id = uid('usageq', 2) }), change(v => { v.subscription_id = uid('subscription', 2) }),
    change(v => { v.entries[0].identity_id = uid('identity', 999) }), change(v => { v.entries[0].generation++ }),
    change(v => { v.entries[0].route.digest = 'f'.repeat(64) }), change(v => { v.entries.push(v.entries[0]) }),
    change(v => { v.totals.active_connections = '0' }), change(v => { v.history.uploaded_bytes = '0' }),
    change(v => { v.coverage = 'partial' }), change(v => { v.entries[0].state = 'unavailable'; v.entries[0].reason = 'offline' }),
  ]) assert.throws(() => decodeSubscriptionUsage(invalid, sub, id))
  assert.throws(() => decodeSubscriptionUsage(change(v => { v.subscription_revision++ }), sub, id), e => e.problem.code === 'USAGE_QUERY_STALE')
  const future = usageResult(sub, id); future.entries[0].reason = 'future_reason'; const safe = decodeSubscriptionUsage(future, sub, id); assert.equal(safe.state, 'partial'); assert.equal(safe.totals, null); assert.equal(safe.entries[0].active_connections, null)
  const requests = [], api = createHTTP({ csrf: () => 'csrf-memory', fetcher: async (path, options) => { requests.push({ path, options }); return new Response(JSON.stringify(usageResult(sub, id)), { headers: { 'content-type': 'application/json' } }) } })
  const service = createSubscriptionUsage({ api, capabilities: { subscriptions: true } })
  await service.query(sub, id, signal)
  assert.equal(requests.length, 1); assert.equal(requests[0].options.method, 'POST'); assert.equal(requests[0].path, `/api/v1/subscriptions/${sub.id}/usage/query`)
  assert.deepEqual(JSON.parse(requests[0].options.body), { request_id: id }); assert.equal(requests[0].options.headers['X-CSRF-Token'], 'csrf-memory')
  for (const method of ['GET', 'DELETE']) assert.throws(() => controlledPath(requests[0].path, method))
  assert.throws(() => controlledPath(requests[0].path + '?node_id=' + uid('node'), 'POST'))
  console.log('Usage contract checks passed: exact scope/identity/generation/route/revision, precision, full zero, partial/null, unknown reason, no history fabrication, one POST/CSRF and no polling/cancel API.')
} finally { await modules.cleanup() }
