import * as d from './decoder'
import { invalid } from './errors'
import type { ApiClient } from './http'
import { mutationIntent, newMutation } from './mutation'
import { resourcePath } from './paths'

export interface QuotaPolicy {
  interface: string
  direction: 'both' | 'rx' | 'tx'
  limit_bytes: string
  warn_percent: number
  reset_day: number
  utc_offset: number
}
export interface QuotaUsage {
  starts_at: string
  resets_at: string
  as_of: string
  last_observed_at?: string
  baseline_at?: string
  baseline_bytes?: string
  sample_count: number
  expected_samples: number
  status: 'unknown' | 'normal' | 'warning' | 'exhausted'
  used_bytes: string | null
  remaining_bytes: string | null
}
export interface NodeQuota {
  node_id: string
  revision: number
  interfaces: string[]
  policy: QuotaPolicy | null
  usage: QuotaUsage | null
}

const bytes = d.pattern(/^(0|[1-9][0-9]{0,39})$/)
const iface = d.pattern(/^(?!\.{1,2}$)[a-zA-Z0-9_.-]{1,15}$/)
const policy = d.object<QuotaPolicy>({
  interface: iface, direction: d.enumOf(['both', 'rx', 'tx']), limit_bytes: bytes,
  warn_percent: d.integer(1, 99), reset_day: d.integer(1, 31), utc_offset: d.integer(-12, 14),
})
const usage = d.object<QuotaUsage>({
  starts_at: d.timestamp, resets_at: d.timestamp, as_of: d.timestamp,
  last_observed_at: d.optional(d.timestamp), baseline_at: d.optional(d.timestamp), baseline_bytes: d.optional(bytes),
  sample_count: d.integer(0), expected_samples: d.integer(0), status: d.enumOf(['unknown', 'normal', 'warning', 'exhausted']),
  used_bytes: d.nullable(bytes), remaining_bytes: d.nullable(bytes),
})
const decode = d.object<NodeQuota>({
  node_id: d.id, revision: d.revision, interfaces: d.array(iface, 128), policy: d.nullable(policy), usage: d.nullable(usage),
})
function checked(value: unknown, nodeId: string): NodeQuota {
  const row = decode(value)
  const { policy: p, usage: u } = row
  if (row.node_id !== nodeId || !!p !== !!u || p?.limit_bytes === '0') return invalid()
  if (p && u) {
    const unknown = u.status === 'unknown'
    if (Date.parse(u.starts_at) > Date.parse(u.as_of) || Date.parse(u.as_of) >= Date.parse(u.resets_at) ||
        u.sample_count > u.expected_samples || !!u.baseline_at !== (u.baseline_bytes !== undefined) ||
        unknown !== (u.sample_count === 0 && !u.baseline_at) ||
        unknown !== (u.used_bytes === null) || unknown !== (u.remaining_bytes === null)) return invalid()
    if (u.used_bytes !== null) {
      const remaining = BigInt(p.limit_bytes) - BigInt(u.used_bytes)
      if ((remaining > 0n ? remaining : 0n).toString() !== u.remaining_bytes) return invalid()
    }
  }
  return row
}

export function readQuotas(api: ApiClient, ids: string[], signal: AbortSignal) {
  const params = new URLSearchParams()
  for (const id of ids) params.append('node_id', id)
  return api.request({
    method: 'GET', path: '/api/v1/traffic/quotas?' + params, signal, statuses: [200],
    decode: value => {
      if (!d.record(value) || !Array.isArray(value.items) || value.items.length !== ids.length) return invalid()
      return value.items.map((v, i) => checked(v, ids[i]!))
    },
  })
}

export function quotaIntent(api: ApiClient, current: NodeQuota, next: QuotaPolicy | null, setUsedBytes?: string) {
  return mutationIntent(api, {
    method: 'PUT', path: resourcePath('nodes', current.node_id, 'traffic-quota'), signal: api.signal, statuses: [200],
    body: { ...newMutation(current.revision), ...(next ? { policy: policy(next), set_used_bytes: setUsedBytes } : { disable: true }) },
    decode: value => {
      const row = checked(value, current.node_id)
      return row.revision > current.revision ? row : invalid()
    },
  })
}

export const quotaUnits = { GB: 10n ** 9n, TB: 10n ** 12n, GiB: 2n ** 30n, TiB: 2n ** 40n, B: 1n }
export type QuotaUnit = keyof typeof quotaUnits

// Parse the operator's decimal input without a lossy Number round-trip.
export function quotaBytes(text: string, unit: QuotaUnit): string | undefined {
  if (!/^\d{1,19}(?:\.\d{1,6})?$/.test(text) || unit === 'B' && text.includes('.')) return
  const [whole, fraction = ''] = text.split('.')
  const scaled = BigInt(whole + fraction.padEnd(6, '0')) * quotaUnits[unit]
  const value = (scaled + 500000n) / 1000000n
  if (value <= 9223372036854775807n) return value.toString()
}

export function quotaAmount(bytes: string) {
  const value = BigInt(bytes)
  for (const unit of ['TB', 'TiB', 'GB', 'GiB'] as const) {
    if (value < quotaUnits[unit] && (unit === 'TB' || unit === 'TiB')) continue
    const amount = (Number(value) / Number(quotaUnits[unit])).toFixed(6).replace(/\.?0+$/, '')
    if (quotaBytes(amount, unit) === bytes) return { amount, unit }
  }
  return { amount: bytes, unit: 'B' as const }
}

export function quotaPercent(used: string, limit: string) {
  return Number(BigInt(used) * 1000n / BigInt(limit)) / 10
}
