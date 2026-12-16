import type { LiveServices } from './context'
import type { NodeSummary } from './contracts'
import * as d from './decoder'
import { APIError, argument, invalid } from './errors'
import { newMutation } from './mutation'
import { resourcePath } from './paths'
export interface EnrollmentMaterial {
  node_id: string; revision: number; token: string; expires_at: string
  controller_url: string; ca_pem: string; ca_fingerprint: string
}
export const decodeEnrollmentMaterial = d.object<EnrollmentMaterial>({ node_id: d.id, revision: d.revision, token: d.pattern(/^[A-Za-z0-9_-]{43}$/), expires_at: d.timestamp, controller_url: v => { const s = d.string(v); try { const u = new URL(s); if (u.protocol === 'https:' && !u.username && !u.password && !u.search && !u.hash) return s } catch {} return invalid() }, ca_pem: d.string, ca_fingerprint: d.digest })
// Only a one-use navigation handoff in the current authenticated generation.
// Secrets never enter drafts, routes, serialized intents, storage, or diagnostics.
const handoffs = new WeakMap<object,EnrollmentMaterial>()
export function leaveEnrollment(services: LiveServices, value: EnrollmentMaterial) { handoffs.set(services.api,value); services.api.signal.addEventListener('abort',() => handoffs.delete(services.api),{ once: true }) }
export function takeEnrollment(services: LiveServices, nodeId: string) {
  const value = handoffs.get(services.api); handoffs.delete(services.api)
  return value?.node_id === nodeId && Date.parse(value.expires_at) > Date.now() ? value : undefined
}
export function createNodeSetup(services: LiveServices) {
  return {
    defaults(signal: AbortSignal) {
      return services.api.request({ method: 'GET', path: '/api/v1/settings/node-setup', signal,
        decode: d.object({
          canaries: d.array(d.object({ host: d.string, port: d.integer(1,65535) }),8),
          api_endpoint: d.optional(d.string), builtin: d.optional(d.bool),
          reality: d.optional(d.object({ destination: d.string, server_name: d.string })),
        }) })
    },
    resolve(name: string, signal: AbortSignal) {
      return services.api.request({ method: 'POST', path: '/api/v1/settings/node-setup/resolve', signal,
        body: { name }, decode: d.object({ addresses: d.array(d.string,8) }) })
    },
    create(name: string, control: string, proxy: string, mutation: ReturnType<typeof newMutation>, signal: AbortSignal) {
      if (!name.trim() || name.length > 128 || !control || !proxy) return argument()
      return services.api.request({ method: 'POST', path: '/api/v1/nodes', signal, body: { ...mutation, name, connection_mode: 'direct', role: 'node', control_address: control, proxy_address: proxy }, decode: decodeEnrollmentMaterial })
    },
    issue(node: NodeSummary, mutation: ReturnType<typeof newMutation>, signal: AbortSignal) {
      return services.api.request({ method: 'POST', path: resourcePath('nodes',node.id,'enrollment'), signal, body: mutation, decode: value => { const m = decodeEnrollmentMaterial(value); if (m.node_id !== node.id) throw new APIError({ code: 'INVALID_API_RESPONSE' }); return m } })
    },
    ticket(node: NodeSummary, plan: import('./contracts').PinWire, apiEndpoint: string, signal: AbortSignal) {
      return services.api.request({ method: 'POST', path: resourcePath('nodes',node.id,'install-ticket'), signal,
        body: { plan, api_endpoint: apiEndpoint }, decode: d.object({ ticket: d.digest, sha256: d.digest, expires_at: d.timestamp }) })
    },
    observe(node: NodeSummary, signal: AbortSignal) { return services.api.request({ method: 'POST', path: resourcePath('nodes',node.id,'observe'), signal, body: newMutation(node.revision), decode: d.observationAccepted }) },
  }
}
