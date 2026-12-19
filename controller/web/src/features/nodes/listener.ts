import type { PinnedSocketWire } from '../../data/contracts'

export function transportName(transport: PinnedSocketWire['spec']['transport']) {
  return transport === 'tcp_udp' ? 'TCP + UDP' : transport.toUpperCase()
}

export function listenerPorts({ spec, pool_first, pool_last }: PinnedSocketWire) {
  if (spec.requested_port) return String(spec.requested_port)
  return pool_first === pool_last ? String(pool_first) : `${pool_first}–${pool_last}`
}
