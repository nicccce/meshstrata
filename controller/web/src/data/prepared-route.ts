import type { LiveServices } from './context'
import type { PreparedRealityHop, SetupStatusWire } from './quick-setup'
import { createQuickSetup } from './quick-setup'
import { samePin } from './task-references'
import { APIError } from './errors'
export function readyPublicHop(status: SetupStatusWire, nodeId: string, now = Date.now()) {
  const prepared = status.prepared
  if (status.node_id !== nodeId || status.state !== 'ready' || !prepared || !prepared.preparation.observation?.current || Date.parse(prepared.preparation.observation.expires_at) <= now || !status.expires_at || Date.parse(status.expires_at) <= now) throw new APIError({ code: status.issue?.code ?? 'PREPARATION_NOT_READY' })
  return { hop: prepared.hop, preparation: prepared.preparation, expiresAt: Math.min(Date.parse(status.expires_at),Date.parse(prepared.preparation.observation.expires_at)) }
}
export function samePreparedHop(a: PreparedRealityHop, b: PreparedRealityHop) {
  return a.node_id === b.node_id && a.node_revision === b.node_revision && samePin(a.node_config,b.node_config) && samePin(a.dns,b.dns) && samePin(a.socket,b.socket) && a.dial_ip === b.dial_ip && JSON.stringify(a.endpoint) === JSON.stringify(b.endpoint)
}
export function createPreparedRoute(services: LiveServices) {
  const setup = createQuickSetup(services)
  return {
    async read(nodeId: string, signal: AbortSignal) {
      const capability = await setup.discover(signal)
      if (!capability.api.nodes || !capability.api.preparation) throw new APIError({ code: 'CAPABILITY_UNAVAILABLE' },501)
      const [node,status] = await Promise.all([services.read.node(nodeId,signal),setup.status(nodeId,signal)])
      const value = readyPublicHop(status,nodeId)
      if (node.mode !== 'direct' || node.revision !== value.hop.node_revision) throw new APIError({ code: 'PREPARATION_STALE' })
      return value
    },
  }
}
