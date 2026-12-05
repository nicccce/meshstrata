// Presentation values preserve uint64 byte counters as decimal strings. The
// HTTP adapter is bound separately to the backend's published resource contract.
export type ResourceAvailability = 'available' | 'partial' | 'unavailable'
export interface ResourceMetric { state: ResourceAvailability; reason?: string }
export interface ResourceSnapshot extends ResourceMetric {
  contract: 'meshstrata.resources.v1'
  started_at: string; finished_at: string
  interval: { started_at: string; ended_at: string; elapsed_ms: number }
  scope: { cpu: string; memory: string; disk: string; network: string }
  cpu: ResourceMetric & { usage_percent: number | null; logical_cpus: number | null }
  memory: ResourceMetric & { measured_at: string; total_bytes: string | null; available_bytes: string | null; used_bytes: string | null; used_percent: number | null }
  disk: ResourceMetric & { measured_at: string; total_bytes: string | null; available_bytes: string | null; used_bytes: string | null; used_percent: number | null }
  network: ResourceMetric & { interfaces: (ResourceMetric & { name: string; index: number; rx_bytes_per_second: number | null; tx_bytes_per_second: number | null })[] }
}
export function resourceBytes(value: string | null,locale: string): string | undefined {
  return value === null ? undefined : BigInt(value).toLocaleString(locale)+' B'
}
export function resourceNumber(value: number | null,locale: string,unit: string): string | undefined {
  return value === null ? undefined : new Intl.NumberFormat(locale,{maximumSignificantDigits:6}).format(value)+unit
}
