import assert from 'node:assert/strict'
import { loadDataModules } from './data-test-loader.mjs'

const modules = await loadDataModules(['features/route-editor/validation.ts', 'features/subscriptions/live-form.ts', 'features/rule-profiles/live-rules.ts'])
try {
  const { validName, validProtocol, endpointErrors } = await modules.load('features/route-editor/validation')
  const { dnsExample, resolverError } = await modules.load('features/subscriptions/live-form')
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
