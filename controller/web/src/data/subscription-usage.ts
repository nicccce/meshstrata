import type { LiveServices } from './context'
import type { SubscriptionWire, PinWire } from './contracts'
import { requireCapability } from './context'
import * as d from './decoder'
import { APIError, invalid } from './errors'
import { resourcePath } from './paths'

export interface ActiveUsageNumbers {
  active_connections: string | null
  active_uploaded_bytes: string | null
  active_downloaded_bytes: string | null
  active_total_bytes: string | null
}
export interface UsageEntry extends ActiveUsageNumbers {
  node_id: string
  entry_id: string
  identity_id: string
  generation: number
  route: PinWire
  state: 'available' | 'unavailable'
  reason?: string
  sample_started_at: string | null
  sample_finished_at: string | null
}
export interface SubscriptionUsage {
  contract: 'meshstrata.subscription.usage.v1'
  request_id: string
  subscription_id: string
  subscription_revision: number
  desired_revision: number
  semantics: 'active_connection_snapshot'
  state: 'available' | 'partial' | 'unavailable'
  coverage: 'complete' | 'partial' | 'none'
  started_at: string
  finished_at: string
  entries: UsageEntry[]
  totals: ActiveUsageNumbers | null
  history: { uploaded_bytes: null; downloaded_bytes: null; connections_established: null }
  history_reason: 'kernel_active_snapshot_only'
}
const nullOnly: d.Decode<null> = value => value === null ? null : invalid()
export const usageUint64: d.Decode<string | null> = value => {
  if (value === null) return null
  return typeof value === 'string' && /^(?:0|[1-9][0-9]{0,19})$/.test(value) &&
    BigInt(value) <= 18446744073709551615n ? value : invalid()
}
const numbers = {
  active_connections: usageUint64,
  active_uploaded_bytes: usageUint64,
  active_downloaded_bytes: usageUint64,
  active_total_bytes: usageUint64,
}
const requestID = d.pattern(/^usageq_[0-9a-f]{32}$/)
const decode = d.object<SubscriptionUsage>({
  contract: d.enumOf(['meshstrata.subscription.usage.v1']),
  request_id: requestID,
  subscription_id: d.id,
  subscription_revision: d.revision,
  desired_revision: d.revision,
  semantics: d.enumOf(['active_connection_snapshot']),
  state: d.enumOf(['available', 'partial', 'unavailable']),
  coverage: d.enumOf(['complete', 'partial', 'none']),
  started_at: d.timestamp,
  finished_at: d.timestamp,
  entries: d.array(d.object<UsageEntry>({
    ...numbers,
    node_id: d.id,
    entry_id: d.id,
    identity_id: d.id,
    generation: d.revision,
    route: d.pin,
    state: d.enumOf(['available', 'unavailable']),
    reason: d.optional(d.pattern(/^[A-Za-z_][A-Za-z0-9_]{0,63}$/)),
    sample_started_at: d.nullable(d.timestamp),
    sample_finished_at: d.nullable(d.timestamp),
  }), 64),
  totals: d.nullable(d.object<ActiveUsageNumbers>(numbers)),
  history: d.object({ uploaded_bytes: nullOnly, downloaded_bytes: nullOnly, connections_established: nullOnly }),
  history_reason: d.enumOf(['kernel_active_snapshot_only']),
})
export const usageReasons = new Set([
  'offline', 'unsupported', 'busy', 'timed_out', 'binding_unverified', 'runtime_unavailable',
  'snapshot_unavailable', 'unattributed_connections', 'entry_inactive', 'subscription_inactive',
  'capacity', 'counter_overflow',
])
const fields = Object.keys(numbers) as (keyof ActiveUsageNumbers)[]
const samePin = (a: PinWire, b: PinWire) => a.id === b.id && a.revision === b.revision && a.digest === b.digest
function completeNumbers(value: ActiveUsageNumbers) {
  return fields.every(field => value[field] !== null) &&
    BigInt(value.active_uploaded_bytes!) + BigInt(value.active_downloaded_bytes!) === BigInt(value.active_total_bytes!)
}
export function decodeSubscriptionUsage(raw: unknown, subscription: SubscriptionWire, id: string): SubscriptionUsage {
  const value = decode(raw)
  if (value.subscription_id !== subscription.id || value.request_id !== id) return invalid()
  if (value.subscription_revision !== subscription.revision || value.desired_revision !== subscription.desired_revision) {
    throw new APIError({ code: 'USAGE_QUERY_STALE' }, 409)
  }
  const seen = new Set<string>()
  let unknown = false
  for (const entry of value.entries) {
    const original = subscription.entries.find(row => row.id === entry.entry_id)
    if (!original || original.identity_id !== entry.identity_id || original.generation !== entry.generation ||
        !samePin(original.route, entry.route) || seen.has(entry.entry_id)) return invalid()
    seen.add(entry.entry_id)
    if (entry.reason && !usageReasons.has(entry.reason)) {
      unknown = true
      entry.state = 'unavailable'
      for (const field of fields) entry[field] = null
      continue
    }
    if (entry.state === 'available') {
      if (!completeNumbers(entry) || !entry.sample_started_at || !entry.sample_finished_at || entry.reason) return invalid()
    } else if (fields.some(field => entry[field] !== null) || !entry.reason) return invalid()
  }
  if (unknown) {
    value.state = value.entries.some(entry => entry.state === 'available') ? 'partial' : 'unavailable'
    value.coverage = value.state === 'partial' ? 'partial' : 'none'
    value.totals = null
    return value
  }
  if (value.coverage === 'complete') {
    if (value.state !== 'available' || value.entries.length !== subscription.entries.length ||
        value.entries.some(entry => entry.state !== 'available') || !value.totals || !completeNumbers(value.totals)) return invalid()
    for (const field of fields) {
      const total = value.entries.reduce((sum, entry) => sum + BigInt(entry[field]!), 0n)
      if (total !== BigInt(value.totals[field]!)) return invalid()
    }
  } else if (value.totals !== null || value.state === 'available' ||
      (value.coverage === 'none' && value.entries.some(entry => entry.state === 'available'))) return invalid()
  return value
}
export function newUsageRequestID() { return 'usageq_' + crypto.randomUUID().replaceAll('-', '') }
export function createSubscriptionUsage(services: LiveServices) {
  return {
    query(subscription: SubscriptionWire, id: string, signal: AbortSignal) {
      requireCapability(services, 'subscriptions')
      requestID(id)
      return services.api.request({
        method: 'POST', path: resourcePath('subscriptions', subscription.id, 'usage/query'),
        body: { request_id: id }, signal, statuses: [200],
        decode: value => decodeSubscriptionUsage(value, subscription, id),
      })
    },
  }
}
