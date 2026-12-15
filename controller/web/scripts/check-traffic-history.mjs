import assert from 'node:assert/strict'
import { loadDataModules } from './data-test-loader.mjs'

const modules = await loadDataModules()
try {
  const { createHTTP, controlledPath } = await modules.load('data/http')
  const { readTrafficHistory } = await modules.load('data/traffic-history')
  const requests = []
  let payload = {
    kind: 'node', started_at: '2026-12-14T00:00:00Z', ended_at: '2026-12-15T00:00:00Z',
    end_slot: 29957760, next_offset: 50, items: [{
      id: 'node_' + '1'.repeat(32), name: 'Node', interface: 'eth0',
      received_bytes: '9007199254740993', transmitted_bytes: '7', total_bytes: '9007199254741000',
      sample_count: 20, coverage: 'partial',
    }],
  }
  const api = createHTTP({ fetcher: async path => {
    requests.push(path)
    return new Response(JSON.stringify(payload), { status: 200, headers: { 'Content-Type': 'application/json' } })
  } })
  const signal = new AbortController().signal
  const first = await readTrafficHistory(api, 'node', '24', 'total_desc', 0, undefined, signal)
  assert.equal(first.items[0].total_bytes, '9007199254741000')
  assert.equal(requests[0], '/api/v1/traffic/history?kind=node&hours=24&sort=total_desc')
  payload = { ...payload, next_offset: null, items: [] }
  await readTrafficHistory(api, 'node', '24', 'total_desc', 50, first.end_slot, signal)
  assert.equal(requests[1], '/api/v1/traffic/history?kind=node&hours=24&sort=total_desc&offset=50&end_slot=29957760')
  for (const path of [
    '/api/v1/traffic/history?kind=node&hours=24&sort=total_desc&offset=-1',
    '/api/v1/traffic/history?kind=node&hours=24&sort=total_desc&kind=route',
    '/api/v1/traffic/history?kind=node&hours=24&sort=total_desc&token=secret',
  ]) assert.throws(() => controlledPath(path, 'GET'))
  assert.throws(() => controlledPath('/api/v1/traffic/history?kind=node&hours=24&sort=total_desc', 'POST'))
  payload = { ...payload, end_slot: first.end_slot + 1 }
  await assert.rejects(readTrafficHistory(api, 'node', '24', 'total_desc', 50, first.end_slot, signal))
  payload = { ...payload, end_slot: first.end_slot, items: [{ ...first.items[0], total_bytes: '1' }] }
  await assert.rejects(readTrafficHistory(api, 'node', '24', 'total_desc', 50, first.end_slot, signal))
  console.log('Traffic history checks passed: path validation, fixed-window paging and exact large counters.')
} finally {
  await modules.cleanup()
}
