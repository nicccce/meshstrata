import type { LiveServices } from './context'
import type { PreparedRealityHop, SetupStatusWire } from './quick-setup'
import { createQuickSetup } from './quick-setup'
import { samePin } from './task-references'
import { createNodeSetup } from './node-setup'
import { pollUntil } from './operations'
import { APIError } from './errors'
export function readyPublicHop(status: SetupStatusWire, nodeId: string, now = Date.now()) {
  const prepared = status.prepared
  const observation = prepared?.preparation.observation
  const expiresAt = Date.parse(observation?.expires_at ?? '')
  if (status.node_id !== nodeId || status.state !== 'ready' || !prepared || !observation?.current || !(expiresAt > now)) throw new APIError({ code: status.issue?.code ?? 'PREPARATION_NOT_READY' })
  return { allowedNext: prepared.allowed_next_nodes, hop: prepared.hop, preparation: prepared.preparation, expiresAt }
}
export function samePreparedHop(a: PreparedRealityHop, b: PreparedRealityHop) {
  return a.node_id === b.node_id && a.node_revision === b.node_revision && samePin(a.node_config,b.node_config) && samePin(a.dns,b.dns) && samePin(a.socket,b.socket) && a.dial_ip === b.dial_ip && JSON.stringify(a.endpoint) === JSON.stringify(b.endpoint)
}
export function createPreparedRoute(services: LiveServices) {
  const setup = createQuickSetup(services)
  return {
    installed: setup.status,
    async read(nodeId: string, signal: AbortSignal) {
      const capability = await setup.discover(signal)
      if (!capability.api.nodes || !capability.api.preparation) throw new APIError({ code: 'CAPABILITY_UNAVAILABLE' },501)
      const [node,initial] = await Promise.all([services.read.node(nodeId,signal),setup.status(nodeId,signal)])
      if (initial.state === 'unplanned' || initial.state === 'stale') {
        let preparation = await services.read.preparation(nodeId, signal)
        if (!preparation.observation?.current && node.control === 'online' && preparation.revision === node.revision) {
          try { await createNodeSetup(services).observe(node,signal) }
          catch (err) {
            if (!(err instanceof APIError && err.status === 409 && err.problem.code === 'OBSERVATION_BUSY')) throw err
          }
          preparation = await pollUntil({ signal, budgetMs: 30000, maxAttempts: 20, intervalMs: 1500,
            query: s => services.read.preparation(nodeId, s),
            done: p => !!p.observation?.current || p.revision !== node.revision,
          })
        }
        const observation = preparation.observation
        const expiresAt = Date.parse(observation?.expires_at ?? '')
        if (node.mode !== 'direct' || node.id !== nodeId || preparation.node_id !== nodeId ||
            preparation.revision !== node.revision || !observation?.current || observation.revision !== node.revision ||
            !(expiresAt > Date.now()) || !preparation.sockets.length) throw new APIError({ code: 'PREPARATION_NOT_READY' })
        return { preparation, name: node.name, address: node.address ?? '', expiresAt, hop: undefined }
      }
      let status = initial
      // A stale inventory can be refreshed without changing the approved installation.
      if (initial.state === 'observing' && initial.plan && initial.candidate && node.control === 'online' && node.revision === initial.node_revision) {
        const plan = initial.plan
        try { await createNodeSetup(services).observe(node,signal) }
        catch (err) {
          if (!(err instanceof APIError && err.status === 409 && err.problem.code === 'OBSERVATION_BUSY')) throw err
        }
        status = await pollUntil({ signal, budgetMs: 30000, maxAttempts: 20, intervalMs: 1500,
          query: async s => {
            const current = await setup.status(nodeId,s)
            if (!current.plan || !samePin(current.plan,plan) || current.node_revision !== node.revision) throw new APIError({ code: 'PREPARATION_STALE' })
            return current
          },
          done: current => current.state !== 'observing',
        })
      }
      const value = readyPublicHop(status,nodeId)
      if (node.mode !== 'direct' || node.revision !== value.hop.node_revision) throw new APIError({ code: 'PREPARATION_STALE' })
      return { ...value, name: node.name }
    },
  }
}
