import type { ID, PinWire, ProxyEndpointWire, PreparationWire } from './contracts'
import { APIError } from './errors'
// I04-Q1 frozen proposal only. No setup endpoint is registered in I04-P1.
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
  prepared: { preparation: PreparationWire; hop: PreparedRealityHop } | null
}
export interface DualRealityChoices { ingress: PreparedRealityHop; exit: PreparedRealityHop; egress: PinWire; business_udp: false }
export const quickSetupAvailable = false as const
export function requireQuickSetup(): never { throw new APIError({ code: 'NODE_SETUP_NOT_IMPLEMENTED' },501) }
