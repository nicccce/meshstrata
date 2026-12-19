import type { LiveServices } from '../context'
import { requireCapability } from '../context'
import type { HopWire, PinWire, RouteWire, EgressTargetWire } from '../contracts'
import type { DualRealityChoices, PreparedRealityHop } from '../quick-setup'
import { quickSetupAvailable } from '../quick-setup'
import * as D from '../decoder'
import { newMutation, mutationIntent, immutablePin } from '../mutation'
import { resourcePath } from '../paths'
import { samePin } from '../task-references'
import { APIError, argument } from '../errors'

export interface RouteInput { name: string; hops: HopWire[]; egress: PinWire; egress_is_default: boolean; business_udp: boolean }
export type ManagedResource = 'routes' | 'egress-targets' | 'egress-policies'
// Public fields only, including complete SocketSpec pins. No material/private key object enters the form.
export function preparedHop(h: PreparedRealityHop): HopWire {
  if (!samePin(h.socket,h.node_config) || h.endpoint.protocol !== 'vless' || !h.endpoint.reality_public_key) throw new APIError({ code: 'PREPARED_PUBLIC_MATERIAL_REQUIRED' })
  return D.hop({ node_id: h.node_id, node_config: h.socket, dns: h.dns, endpoint: h.endpoint, dial_ip: h.dial_ip })
}
export function dualRealityInput(name: string, choices: DualRealityChoices): RouteInput {
  if (choices.ingress.node_id === choices.exit.node_id || typeof choices.business_udp !== 'boolean') return argument()
  return { name, hops: [preparedHop(choices.ingress),preparedHop(choices.exit)], egress: immutablePin(choices.egress), egress_is_default: true, business_udp: choices.business_udp }
}
export function routeInput(route: RouteWire): RouteInput {
  if (!route.hops?.length) throw new APIError({ code: 'ROUTE_DETAIL_REQUIRED' })
  return { name: route.name, hops: route.hops.map(D.hop), egress: immutablePin(route.egress), egress_is_default: route.egress_is_default, business_udp: route.business_udp }
}
export function fingerprint(value: RouteInput) { return JSON.stringify({ name: value.name, hops: value.hops.map(D.hop), egress: D.pin(value.egress), egress_is_default: value.egress_is_default, business_udp: value.business_udp }) }
export function createB10(services: LiveServices) {
  const { api, read } = services
  const write = <T>(capability: 'routes' | 'egress', path: string, body: Record<string,unknown>, decode: D.Decode<T>, revision: number, method: 'POST' | 'PATCH' | 'DELETE' = 'POST') => {
    requireCapability(services,capability)
    return mutationIntent(api,{ method, path, signal: api.signal, body: { ...body, ...newMutation(revision) }, decode })
  }
  return Object.freeze({
    read,
    quickAvailable: () => quickSetupAvailable && services.capabilities.nodeSetup && services.capabilities.dualReality,
    saveRoute: (input: RouteInput, previous?: PinWire) => write('routes', previous ? resourcePath('routes',previous.id) : '/api/v1/routes', JSON.parse(fingerprint(input)), D.route, previous?.revision ?? 0, previous ? 'PATCH' : 'POST'),
    review: (pin: PinWire, signal: AbortSignal) => { requireCapability(services,'routes'); return api.request({ method: 'POST', path: resourcePath('routes',pin.id,'validate'), body: { ...newMutation(pin.revision), pin: immutablePin(pin) }, decode: D.routeReview, signal }) },
    publish: (pin: PinWire, deadline: string) => write('routes',resourcePath('routes',pin.id,'publish'),{ pin: immutablePin(pin), deadline },D.taskAccepted,pin.revision),
    saveTarget: (name: string, target: EgressTargetWire, previous?: PinWire) => write('egress',previous ? resourcePath('egress-targets',previous.id) : '/api/v1/egress-targets',{ name, target: { ...D.target(target), authenticated: false } },D.pinAccepted,previous?.revision ?? 0,previous ? 'PATCH' : 'POST'),
    defaultPolicy: (nodeID: string, dns: PinWire) => write('egress','/api/v1/egress-policies/default',{ node_id: D.id(nodeID), dns: immutablePin(dns) },D.pinAccepted,0),
    nodeDefault: (name: string, nodeID: string) => write('egress','/api/v1/egress-targets',{ name, target: { node_id: D.id(nodeID), type: 'node_default', interface: '', host: '', dial_ip: '', port: 0, authenticated: false } },D.pinAccepted,0),
    matchPolicy: (name: string, nodeID: string, dns: PinWire, target: PinWire, previous?: PinWire) => write('egress',previous ? resourcePath('egress-policies',previous.id) : '/api/v1/egress-policies',{ name, node_id: D.id(nodeID), dns: immutablePin(dns), targets: [immutablePin(target)], rules: [{ destination: 'MATCH', target: immutablePin(target), no_resolve: false }] },D.pinAccepted,previous?.revision ?? 0,previous ? 'PATCH' : 'POST'),
    observeTarget: (pin: PinWire, signal: AbortSignal) => { requireCapability(services,'egress'); return api.request({ method: 'POST', path: resourcePath('egress-targets',pin.id,'validate'), body: { ...newMutation(pin.revision), pin: immutablePin(pin) }, decode: D.observationAccepted, signal }) },
    // Sensitive explicit action: never an intent or draft. Caller clears both inputs on completion/leave.
    credentials: (pin: PinWire, username: string, password: string, signal: AbortSignal) => { requireCapability(services,'egress'); return api.request({ method: 'POST', path: resourcePath('egress-targets',pin.id,'credentials'), body: { ...newMutation(pin.revision), pin: immutablePin(pin), username, password }, decode: D.pinAccepted, signal }) },
    archive: (resource: ManagedResource, pin: PinWire) => write(resource === 'routes' ? 'routes' : 'egress',resourcePath(resource,pin.id),{},D.archive,pin.revision,'DELETE'),
  })
}
export type B10 = ReturnType<typeof createB10>
