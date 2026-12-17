import { onlineEndpointValid, setupIPv4, splitEntries, type InstallerOptions } from '../../data/installer'
import { validDialIP } from '../../data/address'
import type { SetupChoices } from '../../data/quick-setup'

const hostname = (value: string) => value.length <= 253 && value.split('.').every(label => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/i.test(label))
const sni = (value: string) => value === value.toLowerCase() && hostname(value) && !setupIPv4(value)
const port = (value: string, min = 1) => /^(?:0|[1-9]\d{0,4})$/.test(value) && Number(value) >= min && Number(value) <= 65535

export function nodeAddress(value: string) {
  if (!value || /[\s/@?#\\]/.test(value)) return undefined
  let host = value, service = ''
  if (value.startsWith('[')) {
    const match = /^(\[[^\]]+\])(?::([0-9]+))?$/.exec(value)
    if (!match) return undefined
    host = match[1]!
    service = match[2] ?? ''
  } else if (value.split(':').length === 2) {
    const match = /^([^:]+):([0-9]+)$/.exec(value)
    if (!match) return undefined
    host = match[1]!
    service = match[2]!
  }
  if (service && !port(service)) return undefined
  if (host.includes(':')) {
    try {
      const authority = host.startsWith('[') ? host : `[${host}]`
      if (!new URL(`https://${authority}`).hostname.startsWith('[')) return undefined
    } catch { return undefined }
  } else if (/^[0-9.]+$/.test(host) ? !setupIPv4(host) : !hostname(host)) return undefined
  return { host, service }
}

export function managementEndpoint(url: string): string {
  try {
    const parsed = new URL(url)
    const endpoint = `${parsed.hostname}:${parsed.port || '443'}`
    return parsed.protocol === 'https:' && onlineEndpointValid(endpoint) ? endpoint : ''
  } catch { return '' }
}

export interface CreationForm { name: string; control: string; proxy: string }
export function creationValues(form: CreationForm, customControl: boolean): CreationForm {
  const proxy = form.proxy.trim()
  return { name: form.name.trim(), control: customControl ? form.control.trim() : proxy, proxy }
}
export function creationErrors(form: CreationForm) {
  const errors: Partial<Record<keyof CreationForm, string>> = {}
  if (!form.name.trim()) errors.name = 'required'
  else if (new TextEncoder().encode(form.name.trim()).length > 128 || /[\x00\r\n]/.test(form.name)) errors.name = 'nameFormat'
  for (const key of ['control', 'proxy'] as const) {
    const value = form[key].trim()
    if (!value) errors[key] = 'required'
    else if (!nodeAddress(value)) errors[key] = 'nodeAddress'
  }
  return errors
}
export function creationHintError(value: string) {
  const trimmed = value.trim()
  if (!trimmed) return 'required'
  if (/^[a-z]+:\/\//i.test(trimmed) || trimmed.includes('/')) return 'urlNotAllowed'
  if (trimmed.includes('[') || trimmed.split(':').length > 2) return 'ipv6NotSupported'
  return nodeAddress(trimmed) ? undefined : 'nodeAddress'
}

export const defaultDNS = { bootstrap: '1.1.1.1', resolvers: 'https://1.1.1.1/dns-query' }
export function proxyHostname(proxy = '') {
  const host = nodeAddress(proxy)?.host.toLowerCase()
  return host && host.includes('.') && sni(host) ? host : undefined
}
export function firstIPv4(addresses: string[] = []) {
  return addresses.find(ip => onlineEndpointValid(`${ip}:1`))
}

interface NetworkDefaults {
  reality?: { destination: string; server_name: string }
  canaries: { host: string; port: number }[]
}

export function setupDefaults(proxy = '', defaults?: NetworkDefaults, resolvedIP = '') {
  const address = nodeAddress(proxy)
  const ipv4 = firstIPv4([address?.host || '', resolvedIP]) || ''
  const probe = defaults?.canaries[0]
  const requested = Number(address?.service || 0)
  const customPool = requested !== 0 && (requested < 20000 || requested > 20099)
  return {
    listen: '0.0.0.0', advertised: ipv4, requested: String(requested),
    first: String(customPool ? requested : 20000), last: String(customPool ? requested : 20099),
    destination: defaults?.reality?.destination ?? '', names: defaults?.reality?.server_name ?? '',
    ...defaultDNS, canary: probe?.host ?? '', canaryPort: String(probe?.port ?? 80), next: [] as string[],
  }
}

type SetupForm = ReturnType<typeof setupDefaults>
function resolver(value: string) {
  if (onlineEndpointValid(`${value}:1`)) return true
  const match = /^https:\/\/([^/]+)\/dns-query$/.exec(value)
  const address = match && nodeAddress(match[1]!)
  return !!address && onlineEndpointValid(`${address.host}:${address.service || '443'}`)
}
export function setupFormChoices(form: SetupForm, system: InstallerOptions['system']) {
  const errors: Partial<Record<keyof SetupForm, string>> = {}
  const names = splitEntries(form.names), bootstrap = splitEntries(form.bootstrap), resolvers = splitEntries(form.resolvers)
  if (!form.advertised) errors.advertised = 'required'
  else if (!onlineEndpointValid(`${form.advertised}:1`)) errors.advertised = 'ipv4'
  if (!form.listen) errors.listen = 'required'
  else if (form.listen !== '0.0.0.0' && !onlineEndpointValid(`${form.listen}:1`)) errors.listen = 'ipv4'
  if (!form.destination) errors.destination = 'required'
  else if (!onlineEndpointValid(form.destination)) errors.destination = 'endpoint'
  if (!form.canary) errors.canary = 'required'
  else if (!validDialIP(form.canary)) errors.canary = 'canaryIP'
  if (!names.length) errors.names = 'required'
  else if (names.length > 8 || names.some(name => !sni(name)) || new Set(names).size !== names.length) errors.names = 'sni'
  if (!bootstrap.length) errors.bootstrap = 'required'
  else if (bootstrap.length > 8 || bootstrap.some(ip => !onlineEndpointValid(`${ip}:1`))) errors.bootstrap = 'dnsBootstrap'
  if (!resolvers.length) errors.resolvers = 'required'
  else if (resolvers.length > 8 || resolvers.some(value => !resolver(value))) errors.resolvers = 'dnsResolver'
  if (form.next.length > 8 || new Set(form.next).size !== form.next.length) errors.next = 'nextNodes'
  for (const key of ['first', 'last', 'canaryPort', 'requested'] as const) {
    if (!form[key]) errors[key] = 'required'
    else if (!port(form[key], key === 'requested' ? 0 : 1)) errors[key] = key === 'requested' ? 'requested' : 'port'
  }
  const first = Number(form.first), last = Number(form.last), requested = Number(form.requested)
  if (!errors.first && system === 'openrc' && first < 1024) errors.first = 'openrc'
  if (!errors.first && !errors.last && (last < first || last - first > 1023)) errors.last = 'pool'
  if (!errors.first && !errors.last && !errors.requested && requested && (requested < first || requested > last)) errors.requested = 'inPool'
  if (Object.keys(errors).length) return { errors }
  const value: SetupChoices = {
    protocol: 'vless', listen_address: form.listen, requested_port: requested, pool_first: first, pool_last: last,
    advertise_host: form.advertised, reality_destination: form.destination, server_names: names,
    dns: { bootstrap, resolvers, ipv6: false }, canary: { host: form.canary, port: Number(form.canaryPort) }, allowed_next_nodes: form.next,
  }
  return { errors, value }
}
