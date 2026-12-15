import type { ApiClient } from './http'
import { array, enumOf, id, integer, nullable, object, optional, pattern, string, timestamp } from './decoder'
import { invalid } from './errors'

export type TrafficKind = 'node' | 'subscription' | 'route'
export type TrafficPeriod = '1' | '24' | 'month' | 'lifetime'
export type TrafficSort = 'total_desc' | 'total_asc'
export interface TrafficRow {
  id: string
  name: string
  interface?: string
  received_bytes: string
  transmitted_bytes: string
  total_bytes: string
  sample_count: number
  coverage: 'complete' | 'partial' | 'none'
  recorded_since?: string
}
export interface TrafficHistory {
  kind: TrafficKind
  started_at: string
  ended_at: string
  end_slot: number
  next_offset: number | null
  items: TrafficRow[]
}

const bytes = pattern(/^(0|[1-9][0-9]{0,39})$/)
const row = object<TrafficRow>({
  id, name: string, interface: optional(string), received_bytes: bytes,
  transmitted_bytes: bytes, total_bytes: bytes, sample_count: integer(0),
  coverage: enumOf(['complete', 'partial', 'none']), recorded_since: optional(timestamp),
})
const history = object<TrafficHistory>({
  kind: enumOf(['node', 'subscription', 'route']), started_at: timestamp,
  ended_at: timestamp, end_slot: integer(0, 9999999999999), next_offset: nullable(integer(0, 999999999)), items: array(row, 50),
})

export async function readTrafficHistory(api: ApiClient, kind: TrafficKind, period: TrafficPeriod, sort: TrafficSort, offset: number, endSlot: number | undefined, signal: AbortSignal): Promise<TrafficHistory> {
  const longPeriod = period === 'month' || period === 'lifetime'
  const query = new URLSearchParams({ kind })
  query.set(longPeriod ? 'period' : 'hours', period)
  query.set('sort', sort)
  if (offset) query.set('offset', String(offset))
  if (endSlot !== undefined) query.set('end_slot', String(endSlot))
  return api.request({
    method: 'GET', path: '/api/v1/traffic/history?' + query.toString(), signal, statuses: [200],
    decode: value => {
      const result = history(value)
      const start = Date.parse(result.started_at), end = Date.parse(result.ended_at)
      if (result.kind !== kind || start > end || start === end && (!longPeriod || result.items.some(item => item.sample_count > 0)) ||
          endSlot !== undefined && result.end_slot !== endSlot ||
          result.next_offset !== null && result.next_offset <= offset) return invalid()
      const seen = new Set<string>()
      for (const item of result.items) {
        const identity = item.id + '\0' + (item.interface ?? '')
        if (seen.has(identity) || BigInt(item.received_bytes) + BigInt(item.transmitted_bytes) !== BigInt(item.total_bytes)) return invalid()
        if (kind !== 'node' && item.interface) return invalid()
        if (item.recorded_since !== undefined) {
          const recorded = Date.parse(item.recorded_since)
          if (recorded < start || recorded >= end || item.sample_count === 0) return invalid()
        }
        seen.add(identity)
      }
      return result
    },
  })
}
