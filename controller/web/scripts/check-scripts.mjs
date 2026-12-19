import assert from 'node:assert/strict'
import { loadDataModules } from './data-test-loader.mjs'

const modules = await loadDataModules()
try {
  const { scripts, displayReport } = await modules.load('data/scripts')
  const { createHTTP, controlledPath } = await modules.load('data/http')
  const report = obj => displayReport({ stdout: JSON.stringify(obj) })
  assert.equal(displayReport({ stdout: 'debug\n{}' }), undefined)
  assert.equal(displayReport({ stdout: '{}', truncated: true }), undefined)
  assert.equal(report({ nested: { key: 123 }, count: 42, live: false }).metrics.length, 2)
  const result = report({ status: 'warning', summary: '85%', metrics: [
    { label: 'used', value: 425, unit: 'GB', max: 500 },
    { label: 'over', value: 200, max: 100 }, { label: 'unit', value: 3, max: 0 },
  ], rows: [{ region: '<img>', count: 1 }, { count: 2, latency: 48 }] })
  assert.equal(result.status, 'warning')
  assert.equal(result.summary, '85%')
  assert.deepEqual(result.metrics.map(m => m.percent), [85, 100, undefined])
  assert.deepEqual(result.table.rows, [['<img>', '1', '—'], ['—', '2', '48']])
  assert.equal(report({ status: 'error' }).status, 'error')
  assert.equal(report(Array(60).fill({ foo: 'bar' })).table.rows.length, 50)
  assert.equal(report([{ nested: { key: 'value' } }]).table.rows[0][0], '—')
  const id = 'script_' + 'a'.repeat(32)
  const path = '/api/v1/scripts/' + id
  for (const [p, method] of [[path, 'POST'], [path + '/run', 'GET'], [path + '?x=1', 'GET'],
    [path + '/cancel', 'PUT'], ['/api/v1/scripts', 'DELETE'], [path + '1', 'GET']]) {
    assert.throws(() => controlledPath(p, method))
  }
  const signal = new AbortController().signal
  const job = { id, revision: 1, name: 'demo', node_id: '', network: false, language: 'shell',
    sync_quota: false, interval_minutes: 15, timeout_seconds: 5, enabled: false, next_at: 0,
    has_secret: true, last_at: 0, last_state: '', last_status: '', source: 'echo ok', runs: [] }
  let response = job, request
  const api = scripts(createHTTP({ csrf: () => 'test', fetcher: async (url, options) => {
    request = { url, ...options }
    return Response.json(response)
  } }))
  assert.deepEqual(await api.read(id, signal), job)
  await api.command(job, 'run', signal)
  assert.equal(request.url, path + '/run')
  assert.equal(request.headers['X-CSRF-Token'], 'test')
  assert.deepEqual(JSON.parse(request.body), { expected_revision: 1, last_run_id: '' })
  response = { ...job, secret: 'ignored' }
  assert.deepEqual(await api.read(id, signal), job)
  for (const changed of [{ last_state: 'running' }, { id: id.replace('a', 'b') }]) {
    response = { ...job, ...changed }
    await assert.rejects(api.read(id, signal))
  }
  console.log('Script reports, limits, identities and command validation passed.')
} finally {
  await modules.cleanup()
}
