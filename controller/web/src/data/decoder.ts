import type * as C from './contracts'
import { invalid } from './errors'
export type Decode<T> = (value: unknown) => T
export const record = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v)
export const string: Decode<string> = v => typeof v === 'string' && v.length <= 262144 ? v : invalid()
export const bool: Decode<boolean> = v => typeof v === 'boolean' ? v : invalid()
export const integer = (min: number, max = Number.MAX_SAFE_INTEGER): Decode<number> => v => typeof v === 'number' && Number.isSafeInteger(v) && v >= min && v <= max ? v : invalid()
export const revision = integer(1)
export const enumOf = <const T extends readonly string[]>(values: T): Decode<T[number]> => v => typeof v === 'string' && values.includes(v) ? v as T[number] : invalid()
export const pattern = (regex: RegExp): Decode<string> => v => typeof v === 'string' && regex.test(v) ? v : invalid()
export const id = pattern(/^[a-z][a-z0-9_]{0,23}_[0-9a-f]{32}$/)
export const digest = pattern(/^[0-9a-f]{64}$/)
export const timestamp: Decode<string> = v => typeof v === 'string' && /^\d{4}-\d\d-\d\dT/.test(v) && Number.isFinite(Date.parse(v)) ? v : invalid()
export const nullable = <T>(decode: Decode<T>): Decode<T | null> => v => v === null ? null : decode(v)
export const optional = <T>(decode: Decode<T>): Decode<T | undefined> => v => v === undefined ? undefined : decode(v)
export const array = <T>(decode: Decode<T>, max = 4096): Decode<T[]> => v => Array.isArray(v) && v.length <= max ? v.map(decode) : invalid()
// Constructs a new object from known fields. Extra server fields never enter page state.
export function object<T>(fields: { [K in keyof T]-?: Decode<T[K]> }): Decode<T> {
  return v => {
    if (!record(v)) return invalid()
    const out: Record<string, unknown> = {}
    for (const [key, decode] of Object.entries(fields) as [string, Decode<unknown>][]) {
      const field = decode(v[key]); if (field !== undefined) out[key] = field
    }
    return out as T
  }
}
export const pin: Decode<C.PinWire> = v => Object.freeze(object<C.PinWire>({ id, revision, digest })(v))
export const verification = enumOf(['not_checked', 'verified', 'failed', 'incomplete'])
export const protocol = enumOf(['ss2022', 'trojan', 'vless', 'hysteria2', 'tuic', 'anytls'])
const code = pattern(/^[A-Z][A-Z0-9_]{0,63}$/)
// Only schema member names / numeric indexes. Arbitrary values and params are never exposed.
const fieldNames = new Set('name source sets domains node_id next_node node_config dns pin revision digest hops endpoint host port protocol cipher server_name reality_public_key short_id tls_leaf_sha256 dial_ip egress egress_is_default business_udp target targets rules destination no_resolve interface authenticated preferences mode ipv6 all_routes_group group_by_exit auto_select direct selections selected_entry_id bootstrap proxy_servers business routes profile expires_at expected_revision idempotency_key deadline sockets spec address requested_port transport certificate private_key reality_key reality_destination server_names short_ids pool_first pool_last'.split(' '))
const pointer: Decode<string> = v => typeof v === 'string' && v.length <= 512 && (v === '' || (v.startsWith('/') && v.slice(1).split('/').every(p => fieldNames.has(p) || /^\d{1,5}$/.test(p)))) ? v : ''
export const problem: Decode<C.Problem> = object({ code, current_revision: optional(revision), fields: optional(array(object({ path: pointer, code }), 128)) })
export const businessIssue: Decode<C.BusinessIssueWire> = object({ path: pointer, line: integer(0), column: integer(0), code })
export const page = <T>(decode: Decode<T>): Decode<C.Page<T>> => object({ items: array(decode, 200), next_cursor: nullable(pattern(/^[A-Za-z0-9_=-]{1,512}$/)) })
export const nodeWire: Decode<C.NodeWire> = object({ id, name: string, revision, updated_at: timestamp, connection_mode: enumOf(['direct', 'reverse_tunnel']), role: enumOf(['node', 'both']), control_address: string, proxy_address: nullable(string), control: enumOf(['unknown', 'online', 'offline']), tunnel: enumOf(['unknown', 'online', 'offline']), verification, target_dns_revision: revision, last_confirmed_at: nullable(timestamp) })
export const node: Decode<C.NodeSummary> = v => {
  const n = nodeWire(v)
  return { id: n.id, name: n.name, revision: n.revision, updatedAt: n.updated_at, mode: n.connection_mode === 'reverse_tunnel' ? 'reverse' : 'direct', role: n.role, controlAddress: n.control_address, address: n.proxy_address ?? undefined, control: n.control, tunnel: n.tunnel, verification: n.verification, targetDnsRevision: n.target_dns_revision, lastConfirmedAt: n.last_confirmed_at ?? undefined }
}
const nodeResult: Decode<C.NodeResultWire> = v => {
  const n = object<C.NodeResultWire>({ node_id: id, target_revision: revision, target_digest: digest, applied: bool, verification, rollback: enumOf(['none', 'pending', 'confirmed', 'failed']), cleanup: enumOf(['none', 'pending', 'confirmed']), confirmed_at: nullable(timestamp), issue: optional(problem) })(v)
  if (n.verification === 'verified' && (!n.applied || n.confirmed_at === null || n.issue !== undefined)) return invalid()
  return n
}
export const task: Decode<C.TaskWire> = object({ id, revision, kind: enumOf(['publish','rollback','revoke','cleanup','query_status','test_protocol','measure','check_egress','query_usage','read_logs']), subject: object({ id, revision }), state: enumOf(['queued','running','succeeded','failed','cancelled','timed_out']), deadline: timestamp, created_at: timestamp, nodes: array(nodeResult) })
export const endpoint: Decode<C.ProxyEndpointWire> = object({ host: string, port: integer(0, 65535), protocol, cipher: string, server_name: string, reality_public_key: string, short_id: string, tls_leaf_sha256: optional(digest) })
export const hop: Decode<C.HopWire> = object({ node_id: id, node_config: pin, dns: pin, endpoint, dial_ip: string })
export const route: Decode<C.RouteWire> = object({ pin, name: string, hops: optional(array(hop, 32)), egress: pin, egress_is_default: bool, business_udp: bool, published_business_udp: optional(bool), published: nullable(pin) })
export const routeVersion: Decode<C.RouteVersionWire> = object({ draft: pin, published: nullable(pin), state: string, task_id: nullable(id) })
export const catalog: Decode<C.CatalogWire> = object({ pin, name: string, source: optional(string), sets: optional(array(pin, 32)), domains: optional(array(string, 10000)) })
export const target: Decode<C.EgressTargetWire> = object({ node_id: id, type: enumOf(['node_default','interface','http','socks5']), interface: string, host: string, dial_ip: string, port: integer(0,65535), authenticated: bool })
export const egress: Decode<C.EgressWire> = object({ pin, name: string, node_id: id, target: optional(target), dns: optional(pin), targets: optional(array(pin)), rules: optional(array(object({ destination: string, target: nullable(pin), no_resolve: bool }))), verification, observation: optional(object({ scope: enumOf(['tcp_canary']), business_udp: enumOf(['not_checked']), node_revision: revision, dns: pin, target: pin, interface: string, source_ip: string, observed_at: timestamp, expires_at: timestamp, current: bool })) })
const strings = array(string)
export const preferences: Decode<C.ClientPreferencesWire> = object({ mode: enumOf(['', 'tun','system_proxy']), ipv6: bool, business_udp: bool, all_routes_group: bool, group_by_exit: bool, auto_select: optional(bool), selections: array(object({ name: string, selected_entry_id: id })), dns: object({ bootstrap: strings, proxy_servers: strings, business: strings, direct: optional(strings) }) })
const entry: Decode<C.SubscriptionEntryWire> = object({ id, identity_id: id, generation: revision, route: pin, business_udp: optional(bool), name: string, host: optional(string), port: optional(integer(1,65535)), protocol: optional(protocol), expires_at: timestamp, revoked_at: nullable(timestamp), sync: string, cleanup: string })
const managementFields = { id, name: string, revision, updated_at: timestamp, expires_at: timestamp, revoked_at: nullable(timestamp), profile: pin, entries: array(entry), sync: string }
export const subscriptionManagement: Decode<C.SubscriptionManagementWire> = object(managementFields)
export const subscription: Decode<C.SubscriptionWire> = object({ ...managementFields, preferences, desired_revision: revision, confirmed_revision: nullable(revision), operations: array(object({ entry_id: id, generation: revision, state: string, cleanup: string, task_id: nullable(id), cleanup_task_id: nullable(id) }),1024), route_adoption: optional(nullable(object({ state: enumOf(['pending','confirmed','failed']), revision, from_revision: revision, route: pin, task_id: nullable(id), confirmed_available: bool }))) })
export const material: Decode<C.MaterialRefWire> = object({ id, purpose: enumOf(['tls_certificate','tls_private_key','reality_private_key']) })
export const dns: Decode<C.PreparationWire['dns']> = object({ pin, bootstrap: strings, resolvers: strings, ipv6: bool })
const socketFields = object<C.PinnedSocketWire>({ protocol, pin, pool_first: integer(0,65535), pool_last: integer(0,65535), spec: object({ tls_leaf_sha256: optional(digest), address: string, requested_port: integer(0,65535), transport: enumOf(['tcp','udp','tcp_udp']), certificate: nullable(material), private_key: nullable(material), reality_key: nullable(material), reality_destination: string, server_names: strings, short_ids: strings }) })
export const socket: Decode<C.PinnedSocketWire> = value => {
  const s = socketFields(value)
  // A fixed listener can omit the allocation pool by reporting 0–0.
  if (s.pool_last < s.pool_first || (!s.pool_first && (s.pool_last || !s.spec.requested_port))) return invalid()
  return s
}
export const preparation: Decode<C.PreparationWire> = object({ node_id: id, revision, prepared_revision: revision, dns, sockets: array(socket), dependencies: array(id,201), observation: nullable(object({ revision, observed_at: timestamp, expires_at: timestamp, current: bool, capabilities: array(object({ available: bool, protocol, business_udp: verification })) })) })
export const session: Decode<C.AuthSessionWire> = object({ username: pattern(/^[a-zA-Z0-9_.-]{1,64}$/), expires_at: timestamp, csrf_token: pattern(/^[A-Za-z0-9_-]{43}$/) })
export const taskAccepted: Decode<C.TaskAcceptedWire> = object({ task_id: id })
export const observationAccepted: Decode<C.ObservationAcceptedWire> = object({ request_id: id, state: enumOf(['pending']), expires_at: timestamp })
export const pinAccepted: Decode<{ pin: C.PinWire }> = object({ pin })
export const capabilities: Decode<C.CapabilitiesWire> = object({ contract: enumOf(['meshstrata.frontend.v1']), instance_id: pattern(/^[A-Za-z0-9_-]{1,128}$/), api: object({ auth: bool, nodes: bool, tasks: bool, preparation: bool, routes: bool, catalog: bool, egress: bool, subscriptions: bool }), journeys: object({ node_setup: enumOf(['unavailable']), dual_reality: enumOf(['unavailable']), cleanup_status: enumOf(['unavailable']), bounded_logs: enumOf(['unavailable']) }) })
export const enrollmentStatus: Decode<C.EnrollmentStatusWire> = object({ node_id: id, state: string, expires_at: nullable(timestamp), relay_node_id: nullable(id) })
export const routeReview: Decode<C.RouteReviewWire> = object({ pin, nodes: array(id,8), blocking: array(businessIssue), warnings: array(businessIssue) })
export const subscriptionPreview: Decode<C.SubscriptionPreviewWire> = object({
  client_groups: optional(array(object({ name:string, type:string, proxies:strings, default_selected:optional(string) }))),
  proxy_labels: array(object({ name: string, display_name: string, entry_id: id })),
  groups: array(object({ name: string, selected_entry_id: id })),
  rules: optional(array(string, 8193)), issues: array(businessIssue, 8400),
})
export const archive: Decode<C.ArchiveWire> = object({ id, archived: v => v === true ? true : invalid(), cleanup: enumOf(['pending','not_required']) })
// Explicit sensitive Copy URL response only. Trusted public origin is deployment input,
// never taken from this response. Caller clears the result after copy/leave.
export function downloadLink(publicOrigin: string): Decode<C.SubscriptionDownloadLink> {
  let trusted: URL
  try { trusted = new URL(publicOrigin) } catch { return invalid() }
  if (trusted.protocol !== 'https:' || trusted.origin !== publicOrigin || trusted.username || trusted.password) return invalid()
  return value => {
    if (!record(value) || typeof value.download_url !== 'string') return invalid()
    let link: URL
    try { link = new URL(value.download_url) } catch { return invalid() }
    if (link.origin !== trusted.origin || link.username || link.password || link.search || link.hash || !/^\/subscriptions\/v1\/config\/[A-Za-z0-9_-]{43}$/.test(link.pathname)) return invalid()
    return { download_url: link.href }
  }
}
