import assert from 'node:assert/strict'
import { loadDataModules } from './data-test-loader.mjs'

const modules = await loadDataModules()
try {
  const { createHTTP, controlledPath } = await modules.load('data/http')
  const { readQuotas, quotaIntent, quotaAmount, quotaBytes, quotaPercent } = await modules.load('data/traffic-quota')
  assert.equal(quotaBytes('0.5', 'GB'), '500000000')
  assert.equal(quotaBytes('1.5', 'GiB'), '1610612736')
  assert.equal(quotaBytes('2', 'TiB'), '2199023255552')
  assert.equal(quotaBytes('9007199254740993', 'B'), '9007199254740993')
  assert.equal(quotaPercent('99999999999999999', '100000000000000000'), 99.9)
  for (const text of ['-1', '1e9', 'NaN', '1.1234567', '9999999999999999999']) assert.equal(quotaBytes(text, 'GB'), undefined)
  for (const value of ['500000000', '1610612736', '1000000000000', '9007199254740993', '9223372036854775807']) {
    const { amount, unit } = quotaAmount(value)
    assert.equal(quotaBytes(amount, unit), value)
  }

  const a = 'node_' + '1'.repeat(32), b = 'node_' + '2'.repeat(32)
  const first = { node_id: a, revision: 1, interfaces: [], policy: null, usage: null }
  const second = { ...first, node_id: b }
  const url = '/api/v1/traffic/quotas?node_id=' + a
  const write = '/api/v1/nodes/' + a + '/traffic-quota'
  for (const path of [url + '&node_id=' + a, url + '&unexpected=1', url + '1', write, url.replace('node_', 'sub_')]) {
    assert.throws(() => controlledPath(path, 'GET'))
  }
  assert.throws(() => controlledPath(write + '?extra=1', 'PUT'))
  assert.throws(() => controlledPath(url, 'POST'))
  const signal = new AbortController().signal
  let response = { items: [first, second] }
  const requests = []
  const api = createHTTP({ csrf: () => 'test', fetcher: async (path, options) => {
    requests.push({ path, options })
    return Response.json(response)
  } })
  const results = await readQuotas(api, [a, b], signal)
  assert.deepEqual(results, response.items)
  assert.equal(requests[0].path, url + '&node_id=' + b)
  await assert.rejects(readQuotas(api, [b, a], signal))
  const policy = { interface: 'eth0', direction: 'rx', limit_bytes: '1000', warn_percent: 80, reset_day: 15, utc_offset: 0 }
  const usage = { status: 'unknown', sample_count: 0, expected_samples: 1, starts_at: '2027-01-15T00:00:00Z',
    resets_at: '2027-02-15T00:00:00Z', as_of: '2027-01-15T00:01:00Z', used_bytes: null, remaining_bytes: null }
  response = { ...first, revision: 2, policy, usage }
  const intent = quotaIntent(api, first, policy)
  await intent.execute(signal)
  await intent.execute(signal)
  assert.equal(requests[2].options.headers['X-CSRF-Token'], 'test')
  assert.equal(requests[2].path, write)
  assert.equal(requests[2].options.body, requests[3].options.body)
  assert.equal(JSON.parse(requests[2].options.body).expected_revision, 1)
  response = { items: [{ ...response, usage: { ...usage, used_bytes: '0' } }] }
  await assert.rejects(readQuotas(api, [a], signal))
  console.log('Traffic quota units, precision, batch identities, mutations and unknown usage passed.')
} finally {
  await modules.cleanup()
}
