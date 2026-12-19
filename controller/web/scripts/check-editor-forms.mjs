import assert from 'node:assert/strict'
import { loadDataModules } from './data-test-loader.mjs'

const modules = await loadDataModules(['features/route-editor/validation.ts', 'features/subscriptions/live-form.ts', 'features/rule-profiles/live-rules.ts', 'features/nodes/listener.ts'])
try {
  const { listenerPorts, transportName } = await modules.load('features/nodes/listener')
  assert.equal(transportName('tcp_udp'), 'TCP + UDP')
  assert.equal(listenerPorts({ spec: { requested_port: 443 }, pool_first: 0, pool_last: 0 }), '443')
  assert.equal(listenerPorts({ spec: { requested_port: 0 }, pool_first: 24001, pool_last: 24001 }), '24001')
  assert.equal(listenerPorts({ spec: { requested_port: 0 }, pool_first: 24001, pool_last: 24049 }), '24001–24049')
  const { validName, validProtocol, endpointErrors, socketTransport, ssPoolIssue } = await modules.load('features/route-editor/validation')
  const { dnsExample, resolverError, selectedUDP, routeUpdate } = await modules.load('features/subscriptions/live-form')
  const pin = { id: 'route1', revision: 2, digest: 'a'.repeat(64) }
  const published = { published: pin, business_udp: false, published_business_udp: true }
  assert.equal(selectedUDP(pin, published), true)
  assert.equal(selectedUDP({ ...pin, revision: 1 }, published), undefined)
  assert.equal(selectedUDP(pin, { published: pin, business_udp: true }), undefined)
  assert.equal(selectedUDP(pin, { ...published, published_business_udp: false }), false)
  const prior = { ...pin, revision: 1, digest: 'b'.repeat(64) }
  const entry = { route: prior, revoked_at: null, business_udp: false }
  assert.deepEqual(routeUpdate(entry, published, true), { pin, udp: true, blocked: false })
  assert.equal(routeUpdate(entry, { published: pin, published_business_udp: false }, true).blocked, true)
  assert.equal(routeUpdate(entry, { published: pin }, true).blocked, true)
  assert.equal(routeUpdate(entry, { published: pin }, false).blocked, false)
  assert.equal(routeUpdate(entry, { published: prior }, true), undefined)
  assert.equal(routeUpdate({ ...entry, revoked_at: '2026-01-01T00:00:00Z' }, published, true), undefined)
  assert.equal(routeUpdate(entry, { published: { ...pin, id: 'other' } }, true), undefined)
  assert.equal(selectedUDP(prior, published, entry), false)
  assert.equal(selectedUDP(prior, published, { ...entry, business_udp: true }), true)
  assert.equal(selectedUDP(prior, published, { ...entry, revoked_at: '2026-01-01T00:00:00Z' }), undefined)
  assert.equal(selectedUDP(prior, published), undefined)
  assert.equal(selectedUDP(pin, published, entry), true)
  assert.equal(selectedUDP({ ...pin, digest: prior.digest }, published), undefined)
  assert.equal(selectedUDP(pin, { ...published, published_business_udp: undefined }), undefined)
  const ss = { protocol: 'ss2022', config: pin }
  const tcp = { pin, protocol: 'ss2022', spec: { transport: 'tcp' } }
  const both = { pin: prior, protocol: 'ss2022', spec: { transport: 'tcp_udp' } }
  const unrelated = { ...both, protocol: 'tuic' }
  assert.equal(ssPoolIssue(ss, [tcp, both], false), undefined)
  assert.deepEqual(ssPoolIssue(ss, [tcp, both, unrelated], true).options, [both])
  assert.deepEqual(ssPoolIssue({ ...ss, config: prior }, [tcp, both], false).options, [tcp])
  assert.deepEqual(ssPoolIssue(ss, [tcp], true).options, [])
  assert.equal(ssPoolIssue({ ...ss, protocol: 'anytls' }, [tcp], true), undefined)
  for (const udp of [true, false]) {
    for (const protocol of ['tuic', 'hysteria2']) assert.equal(socketTransport(protocol, udp), 'udp')
    for (const protocol of ['vless', 'trojan', 'anytls']) assert.equal(socketTransport(protocol, udp), 'tcp')
    assert.equal(socketTransport('ss2022', udp), udp ? 'tcp_udp' : 'tcp')
  }
  for (const protocol of ['tuic', 'anytls', 'trojan', 'hysteria2']) {
    const tls = { protocol, publicKey: '', shortID: '', cipher: '', sni: 'test.example' }
    assert.ok(validProtocol(tls))
    assert.equal(validProtocol({ ...tls, sni: '' }), false)
  }
  const ok = { host: false, dialIP: false, port: false }
  assert.ok(validName('直连'))
  for (const value of [' ', 'a\nb', '测'.repeat(43)]) assert.equal(validName(value), false)
  assert.deepEqual(endpointErrors('edge.example', '192.0.2.3', 0), ok)
  assert.deepEqual(endpointErrors('2001:db8::1', '2001:db8::1', 65535), ok)
  assert.ok(endpointErrors('192.0.2.1', '192.0.2.2', 443).dialIP)
  assert.ok(endpointErrors('192.0.2.256', '192.0.2.2', 443).host)
  for (const port of [0, 65536, 1.5, NaN]) assert.ok(endpointErrors('edge.example', '192.0.2.3', port, 1).port)
  for (const ip of ['0.0.0.0', '224.0.0.1', '::', '::ffff:c000:201', 'ff02::1']) {
    assert.ok(endpointErrors('edge.example', ip, 443).dialIP)
  }
  const vless = { protocol:'vless', publicKey:'B'.repeat(42)+'A', shortID:'01', sni:'test.example', cipher:'' }
  assert.ok(validProtocol(vless))
  for (const invalid of [{ publicKey:'A'.repeat(43) }, { shortID:'a' }, { sni:'https://test.example' }]) {
    assert.equal(validProtocol({ ...vless, ...invalid }), false)
  }
  for (const [kind, example] of Object.entries(dnsExample)) {
    assert.equal(resolverError(kind, example), '')
    assert.equal(resolverError(kind, example+'\n'+example), 'dnsDuplicate')
    assert.equal(resolverError(kind, Array(9).fill(example.split('\n')[0]).join('\n')), 'dnsCount')
  }
  assert.equal(resolverError('business', '1.1.1.1'), 'businessFormat')
  assert.equal(resolverError('bootstrap', dnsExample.business), 'bootstrapFormat')
  for (const invalid of ['127.0.0.1', '198.18.0.1', 'https://1.1.1.1:65536/query', 'https://1.1.1.1/../dns']) {
    assert.equal(resolverError('proxy', invalid), 'proxyFormat')
  }
  assert.equal(resolverError('direct', 'tls://dot.pub:853'),'')
  assert.equal(resolverError('business', 'https://dns.cloudflare.com/dns-query'),'')
  assert.equal(resolverError('business', 'https://dns.cloudflare.com/dns-query#DIRECT'),'businessFormat')
  const rules = await modules.load('features/rule-profiles/live-rules')
  for (const source of Object.values(rules.templates)) assert.ok(rules.fallbackOf(source))
  assert.equal(rules.fallbackOf(rules.templates.selected), 'DIRECT')
  const original = "rules:\n    - 'MATCH,All-Proxies' # fallback"
  assert.equal(rules.insertRules(rules.withFallback(original,'DIRECT'), ['DOMAIN,a.test,PROXY']),"rules:\n    - DOMAIN,a.test,PROXY\n    - 'MATCH,DIRECT' # fallback")
  assert.equal(rules.importedRules("proxies:\n  - {password: test-secret}\nrules:\n  - 'DOMAIN,www.example,MyGroup'\n  - 'MATCH,MyGroup'\ndns:\n  enable: true"),"DOMAIN,www.example,PROXY\nMATCH,PROXY")
  assert.equal(rules.importedRules('proxies:\n  - secret'), '')
  const linked = 'RULE-SET,one,DIRECT\nRULE-SET,two,PROXY\nMATCH,DIRECT'
  assert.deepEqual([...rules.referencedSets(rules.removeSetRules(linked,'one'))], ['two'])
  console.log('Route and subscription field validation passed.')
} finally {
  await modules.cleanup()
}
