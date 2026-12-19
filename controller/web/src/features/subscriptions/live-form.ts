import type { PinWire, RouteWire, SubscriptionEntryWire } from '../../data/contracts'
import { samePin } from '../../data/task-references'

// An entry may deliberately stay on an older revision. Never infer its policy
// from the current draft, a newer publication, or a partial response.
export function selectedUDP(pin: PinWire, route?: RouteWire, entry?: SubscriptionEntryWire): boolean | undefined {
  if (entry && !entry.revoked_at && samePin(entry.route, pin) && entry.business_udp !== undefined) return entry.business_udp
  return route?.published && samePin(route.published, pin) ? route.published_business_udp : undefined
}

export type PublishedRoute = Pick<RouteWire, 'published' | 'published_business_udp'>

export function routeUpdate(entry: SubscriptionEntryWire, next: PublishedRoute | undefined, needsUDP: boolean) {
  const pin = next?.published
  if (entry.revoked_at || !pin || pin.id !== entry.route.id || pin.revision <= entry.route.revision) return
  const udp = next.published_business_udp
  return { pin, udp, blocked: needsUDP && udp !== true }
}

export const dnsLines = (value: string) => value.split('\n').map(v => v.trim()).filter(Boolean)
export const dnsExample = {
  bootstrap: '223.5.5.5\n119.29.29.29',
  proxy: '223.5.5.5\n119.29.29.29',
  direct: 'https://dns.alidns.com/dns-query\nhttps://doh.pub/dns-query',
  business: 'https://1.1.1.1/dns-query',
}
export type Resolver = keyof typeof dnsExample

// Keep in sync with controller/internal/clientdns/validate.go.
function dnsIP(value: string) {
  const octets = value.split('.')
  if (octets.length !== 4 || octets.some(n => !/^(0|[1-9]\d{0,2})$/.test(n) || Number(n) > 255)) return false
  const [a, b] = octets.map(Number)
  return a !== 127 && !(a === 169 && b === 254) && !(a === 198 && (b === 18 || b === 19)) &&
    !(a >= 224 && a <= 239) && value !== '0.0.0.0' && value !== '255.255.255.255'
}
function encrypted(value: string, literal: boolean) {
  const match = /^(https|tls):\/\/([a-z\d.-]+)(?::([1-9]\d{0,4}))?(?:\/([\w./-]+))?$/.exec(value)
  if (!match || value.length > 192 || Number(match[3]) > 65535) return false
  const host = match[2]!
  if (!dnsIP(host) && (literal || !host.includes('.') || host.split('.').every(s => /^(?:\d+|0x[0-9a-f]+)$/.test(s)) ||
    !host.split('.').every(s => /^[a-z\d](?:[a-z\d-]{0,61}[a-z\d])?$/.test(s)))) return false
  return match[1] === 'tls' ? !literal && !match[4] : !!match[4] && match[4].split('/').every(s => s && s !== '.' && s !== '..')
}

export function resolverDiagnostic(kind: Resolver, value: string): { key: string; line?: number } {
  const list = dnsLines(value)
  if (!list.length || list.length > 8) return { key: 'dnsCount' }
  if (new Set(list).size !== list.length) return { key: 'dnsDuplicate' }
  for (let i = 0; i < list.length; i++) {
    const s = list[i]!
    const ok = (kind === 'bootstrap' || kind === 'proxy') && dnsIP(s) || kind !== 'bootstrap' && encrypted(s, kind === 'proxy')
    if (!ok) return { key: kind + 'Format', line: i + 1 }
  }
  return { key: '' }
}

export function resolverError(kind: Resolver, value: string) {
  return resolverDiagnostic(kind, value).key
}

export function hasDomainBusinessDNS(value: string) {
  return dnsLines(value).some(line => !dnsIP(line) && !encrypted(line, true))
}
