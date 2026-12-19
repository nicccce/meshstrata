import type { ID, PinWire, ProxyEndpointWire, PreparationWire } from './contracts'
import { APIError } from './errors'
// P1 public signatures preserved. Q1-A adds real core API consumption below.
export interface SetupChoices {
  protocol: 'vless'; listen_address: string; requested_port: number; pool_first: number; pool_last: number
  advertise_host: string; reality_destination: string; server_names: string[]
  dns: { bootstrap: string[]; resolvers: string[]; ipv6: false }
  canary: { host: string; port: number }; allowed_next_nodes: ID[]
}
export interface SetupPlanWire {
  contract: 'meshstrata.setup.v1'; node_id: ID; node_revision: number
  plan: PinWire; expires_at: string; choices: SetupChoices
}
export interface PreparedRealityHop {
  node_id: ID; node_revision: number; node_config: PinWire; dns: PinWire; socket: PinWire
  endpoint: ProxyEndpointWire & { protocol: 'vless' }; dial_ip: string
}
export type SetupStatusWire = {
  contract: 'meshstrata.setup.v1'; node_id: ID; node_revision: number; plan: PinWire | null
  state: 'unplanned' | 'awaiting_install' | 'awaiting_report' | 'reported' | 'observing' | 'ready' | 'failed' | 'stale'
  report: PinWire | null
  candidate: { dns: PreparationWire['dns']; sockets: PreparationWire['sockets']; endpoint: ProxyEndpointWire & { protocol: 'vless' } } | null
  issue?: { code: string }; observed_at: string | null; expires_at: string | null
  prepared: { allowed_next_nodes?: ID[]; preparation: PreparationWire; hop: PreparedRealityHop } | null
}
export interface DualRealityChoices { ingress: PreparedRealityHop; exit: PreparedRealityHop; egress: PinWire; business_udp: boolean }
export const quickSetupAvailable = false as const
export function requireQuickSetup(): never { throw new APIError({ code: 'NODE_SETUP_NOT_IMPLEMENTED' },501) }

// The installed core setup API is discovered explicitly by the B09 node page.
// Global installer/dual-reality journey flags remain unavailable pending acceptance.
import type { LiveServices } from './context'
import type { Mutation } from './contracts'
import * as d from './decoder'
import { invalid } from './errors'
import { mutationIntent, validateMutation } from './mutation'
import { resourcePath } from './paths'
const bounded = (n: number) => d.array(d.string,n)
const literalFalse: d.Decode<false> = value => value === false ? false : invalid()
const vlessEndpoint: d.Decode<ProxyEndpointWire & { protocol: 'vless' }> = value => {
  const v = d.endpoint(value)
  if (v.protocol !== 'vless' || v.cipher !== '' || !/^[A-Za-z0-9_-]{43}$/.test(v.reality_public_key) || !/^(?:[a-f0-9]{2}){1,8}$/.test(v.short_id) || !v.server_name) return invalid()
  return { ...v, protocol: 'vless' }
}
export const decodeSetupChoices: d.Decode<SetupChoices> = value => {
  const c = d.object<SetupChoices>({ protocol: d.enumOf(['vless']), listen_address: d.string, requested_port: d.integer(0,65535), pool_first: d.integer(1,65535), pool_last: d.integer(1,65535), advertise_host: d.string, reality_destination: d.string, server_names: bounded(8), dns: d.object({ bootstrap: bounded(8), resolvers: bounded(8), ipv6: literalFalse }), canary: d.object({ host: d.string, port: d.integer(1,65535) }), allowed_next_nodes: d.array(d.id,8) })(value)
  if (c.pool_last < c.pool_first || c.pool_last-c.pool_first>1023 || c.requested_port !== 0 && (c.requested_port < c.pool_first || c.requested_port > c.pool_last) || c.server_names.length === 0 || c.dns.bootstrap.length === 0 || c.dns.resolvers.length === 0 || new Set(c.server_names).size !== c.server_names.length || new Set(c.allowed_next_nodes).size !== c.allowed_next_nodes.length) return invalid()
  return c
}
export const decodeSetupPlan: d.Decode<SetupPlanWire> = d.object({ contract: d.enumOf(['meshstrata.setup.v1']), node_id: d.id, node_revision: d.revision, plan: d.pin, expires_at: d.timestamp, choices: decodeSetupChoices })
const same = (a: PinWire,b: PinWire) => a.id === b.id && a.revision === b.revision && a.digest === b.digest
const decodePreparedHop: d.Decode<PreparedRealityHop> = value => {
  const h = d.object<PreparedRealityHop>({ node_id: d.id, node_revision: d.revision, node_config: d.pin, dns: d.pin, socket: d.pin, endpoint: vlessEndpoint, dial_ip: d.string })(value)
  if (!same(h.node_config,h.socket)) return invalid()
  return h
}
export const decodeSetupStatus: d.Decode<SetupStatusWire> = value => {
  const s = d.object<SetupStatusWire>({ contract: d.enumOf(['meshstrata.setup.v1']), node_id: d.id, node_revision: d.revision, plan: d.nullable(d.pin), report: d.nullable(d.pin), state: d.enumOf(['unplanned','awaiting_install','awaiting_report','reported','observing','ready','failed','stale']), issue: d.optional(d.object({ code: d.pattern(/^[A-Z][A-Z0-9_]{0,63}$/) })), observed_at: d.nullable(d.timestamp), expires_at: d.nullable(d.timestamp), candidate: d.nullable(d.object({ dns: d.dns, sockets: d.array(d.socket,1), endpoint: vlessEndpoint })), prepared: d.nullable(d.object({ allowed_next_nodes: d.optional(d.array(d.id,8)), preparation: d.preparation, hop: decodePreparedHop })) })(value)
  if (s.state === 'unplanned' && (s.plan !== null || s.report !== null || s.candidate !== null || s.prepared !== null) || s.state !== 'unplanned' && (!s.plan || !s.expires_at) || (s.report === null) !== (s.candidate === null) || (s.state === 'ready') !== (s.prepared !== null) || s.state !== 'ready' && s.observed_at !== null) return invalid()
  if (s.candidate && s.candidate.sockets.length !== 1) return invalid()
  if (s.prepared) {
    const { preparation: p, hop: h } = s.prepared
    if (!s.report || !s.candidate || !s.observed_at || p.node_id !== s.node_id || h.node_id !== s.node_id || p.revision !== s.node_revision || h.node_revision !== s.node_revision || p.prepared_revision > s.node_revision || !p.observation?.current || p.observation.revision !== s.node_revision || p.observation.observed_at !== s.observed_at || p.sockets.length !== 1 || !same(p.dns.pin,h.dns) || !same(p.sockets[0]!.pin,h.socket) || !same(s.candidate.dns.pin,h.dns) || !same(s.candidate.sockets[0]!.pin,h.socket) || JSON.stringify(h.endpoint) !== JSON.stringify(s.candidate.endpoint)) return invalid()
  }
  return s
}
const unavailable = d.enumOf(['unavailable'])
export const decodeSetupCapabilities = d.object({ contract: d.enumOf(['meshstrata.frontend.v2']), instance_id: d.pattern(/^[A-Za-z0-9_-]{1,128}$/), api: d.object({ auth: d.bool, nodes: d.bool, tasks: d.bool, preparation: d.bool, routes: d.bool, catalog: d.bool, egress: d.bool, subscriptions: d.bool }), journeys: d.object({ node_setup: unavailable, dual_reality: unavailable, cleanup_status: unavailable, bounded_logs: unavailable }), setup: d.object({ contract: d.enumOf(['meshstrata.setup.v1']), control_protocol: d.enumOf(['meshstrata.control.v2.setup-v1']), api_installed: v => v === true ? true : invalid(), installer: unavailable }) })
export function createQuickSetup(services: LiveServices) {
  return Object.freeze({
    discover(signal: AbortSignal) { return services.api.request({ method: 'GET', path: '/api/v1/capabilities?contract=meshstrata.frontend.v2', signal, decode: decodeSetupCapabilities }) },
    status(nodeId: ID, signal: AbortSignal) {
      return services.api.request({ method: 'GET', path: resourcePath('nodes',nodeId,'setup'), signal, decode: value => { const s = decodeSetupStatus(value); return s.node_id === nodeId ? s : invalid() } })
    },
    planIntent(nodeId: ID, choices: SetupChoices, mutation: Mutation, signal: AbortSignal) {
      validateMutation(mutation,'edit')
      return mutationIntent(services.api,{ method: 'POST', path: resourcePath('nodes',nodeId,'setup-plan'), signal, body: { ...mutation, contract: 'meshstrata.setup.v1', choices: decodeSetupChoices(choices) }, decode: value => { const p = decodeSetupPlan(value); return p.node_id === nodeId && p.node_revision === mutation.expected_revision ? p : invalid() } })
    },
    applyIntent(nodeId: ID, plan: PinWire, report: PinWire, mutation: Mutation, signal: AbortSignal) {
      validateMutation(mutation,'edit')
      const p = d.pin(plan), r = d.pin(report)
      return mutationIntent(services.api,{ method: 'POST', path: resourcePath('nodes',nodeId,'setup-apply'), signal, body: { ...mutation, contract: 'meshstrata.setup.v1', plan: p, report: r }, decode: value => { const s = decodeSetupStatus(value); return s.node_id === nodeId && s.plan && s.report && same(s.plan,p) && same(s.report,r) && s.node_revision === mutation.expected_revision+1 ? s : invalid() } })
    },
  })
}
