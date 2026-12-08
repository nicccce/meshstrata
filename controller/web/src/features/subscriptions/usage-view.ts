// Internal display values; the HTTP adapter maps the agreed usage DTO here.
export type UsageAvailability = 'available' | 'partial' | 'unavailable'
export interface UsageNumbers {
  connections: string | null
  uploaded: string | null
  downloaded: string | null
  total: string | null
}
export interface UsageDisplayEntry extends UsageNumbers {
  entryId: string
  identityId: string
  generation: number
  routeId: string
  routeRevision: number
  nodeId: string
  state: UsageAvailability
  reason: string
  startedAt: string | null
  finishedAt: string | null
}
export interface UsageDisplay {
  subscriptionId: string
  subscriptionRevision: number
  queryId: string
  requestedAt: string
  finishedAt: string | null
  state: UsageAvailability
  complete: boolean
  covered: number
  requested: number
  entries: UsageDisplayEntry[]
  totals: UsageNumbers
}
