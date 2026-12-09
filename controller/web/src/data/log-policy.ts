import type { LiveServices } from './context'
import { requireCapability } from './context'
import * as d from './decoder'
import { APIError, invalid, argument } from './errors'
import { mutationIntent, newMutation } from './mutation'
import { resourcePath } from './paths'
import { boundedResourceQuery } from './resource-query'

export type BaseLogLevel = 'error' | 'warn' | 'info'
export interface LogPolicy {
  level: BaseLogLevel
  file_bytes: number
  files: number
  total_bytes: number
  retention_seconds: number
}
export interface LogPolicyReport {
  revision: number
  source: 'management' | 'startup_config'
  policy: Omit<LogPolicy, 'level'> & { level: string }
  effective_level: string
  debug_until: string | null
  debug_state: string
  observed_at: string
  logging: { state: string; dropped: string; code?: string }
}
export interface LogSettings {
  contract: 'meshstrata.log-policy.v1'
  revision: number
  configured: boolean
  policy: Omit<LogPolicy, 'level'> & { level: BaseLogLevel | 'debug' }
  debug_until: string | null
  debug_state: string
  controller: { state: string; report: LogPolicyReport | null }
  replayed?: boolean
  operation_revision?: number
}
export interface NodeLogPolicy {
  contract: 'meshstrata.node.log-policy.v1'
  node_id: string
  connection: 'online' | 'offline'
  capability: 'supported' | 'unsupported' | 'offline'
  state: string
  desired_revision: number
  configured: boolean
  actual: LogPolicyReport | null
  error_code?: string
}
const level = d.enumOf(['error', 'warn', 'info'])
const runtimeLevel = d.enumOf(['error', 'warn', 'info', 'debug'])
const state = d.pattern(/^[a-z][a-z_]{0,63}$/)
const limits = {
  file_bytes: d.integer(1, 1073741824), files: d.integer(1, 1024),
  total_bytes: d.integer(1, 1099511627776), retention_seconds: d.integer(1, 315360000),
}
export const decodeLogPolicy = d.object<LogPolicy>({ level, ...limits })
const dropped: d.Decode<string> = value => typeof value === 'string' && /^(?:0|[1-9][0-9]{0,19})$/.test(value) && BigInt(value) <= 18446744073709551615n ? value : invalid()
// The logger emits the lowercased output of slog.Level.String(). The named
// levels are four steps apart, with DEBUG at -4 and ERROR at 8.
const startupLevel: d.Decode<string> = value => {
  if (typeof value !== 'string' || value.length > 32) return invalid()
  if (value === 'error' || /^(debug|info|warn)(\+[1-3])?$/.test(value)) return value
  const offset = /^(debug-|error\+)([1-9][0-9]{0,18})$/.exec(value)
  if (!offset) return invalid()
  const maximum = offset[1] === 'debug-' ? (1n << 63n) - 4n : (1n << 63n) - 1n - 8n
  return BigInt(offset[2]) <= maximum ? value : invalid()
}
function reportFields(level: d.Decode<string>) {
  return d.object<LogPolicyReport>({
    revision: d.integer(0), source: d.enumOf(['management', 'startup_config']),
    policy: d.object({ level, ...limits }), effective_level: level,
    debug_until: d.nullable(d.timestamp), debug_state: state, observed_at: d.timestamp,
    logging: d.object({ state, dropped, code: d.optional(d.pattern(/^[A-Z][A-Z0-9_]{0,63}$/)) }),
  })
}
const startupReport = reportFields(startupLevel)
const managedReport = reportFields(runtimeLevel)
const report: d.Decode<LogPolicyReport> = value =>
  d.record(value) && value.source === 'startup_config' ? startupReport(value) : managedReport(value)
const decodeSettings = d.object<LogSettings>({
  contract: d.enumOf(['meshstrata.log-policy.v1']), revision: d.revision, configured: d.bool,
  policy: d.object({ level: runtimeLevel, ...limits }), debug_until: d.nullable(d.timestamp), debug_state: state,
  controller: d.object({ state, report: d.nullable(report) }),
  replayed: d.optional(d.bool), operation_revision: d.optional(d.integer(0)),
})
export function decodeLogSettings(value: unknown): LogSettings {
  const settings = decodeSettings(value)
  if (settings.configured && settings.policy.level === 'debug') return invalid()
  return settings
}
const decodeNode = d.object<NodeLogPolicy>({
  contract: d.enumOf(['meshstrata.node.log-policy.v1']), node_id: d.id,
  connection: d.enumOf(['online', 'offline']), capability: d.enumOf(['supported', 'unsupported', 'offline']),
  state, desired_revision: d.revision, configured: d.bool, actual: d.nullable(report),
  error_code: d.optional(d.pattern(/^[A-Z][A-Z0-9_]{0,63}$/)),
})
export function validDebugDuration(value: number) { return Number.isInteger(value) && value >= 1 && value <= 3600 }
export function createLogPolicy(services: LiveServices) {
  function check() { requireCapability(services, 'nodes') }
  function write(method: 'PUT' | 'POST' | 'DELETE', path: string, revision: number, extra = {}) {
    check()
    const intent = mutationIntent(services.api, {
      method, path, signal: services.api.signal, body: { ...newMutation(revision), ...extra },
      decode: decodeLogSettings,
    })
    return {
      async execute(signal: AbortSignal) {
        try { return await boundedResourceQuery(s => intent.execute(s), signal, 12000) }
        catch (error) {
          if (error instanceof APIError && error.problem.code === 'STATUS_QUERY_TIMEOUT') throw new APIError({ code: 'OUTCOME_UNKNOWN' })
          throw error
        }
      },
    }
  }
  function nodeResult(value: unknown, id: string) { const view = decodeNode(value); return view.node_id === id ? view : invalid() }
  return {
    read(signal: AbortSignal) {
      check()
      return services.api.request({ method: 'GET', path: '/api/v1/settings/logs', signal, decode: decodeLogSettings })
    },
    save(revision: number, policy: LogPolicy) { return write('PUT', '/api/v1/settings/logs', revision, { policy: decodeLogPolicy(policy) }) },
    startDebug(revision: number, duration: number) {
      if (!validDebugDuration(duration)) return argument()
      return write('POST', '/api/v1/settings/logs/debug', revision, { duration_seconds: duration })
    },
    stopDebug(revision: number) { return write('DELETE', '/api/v1/settings/logs/debug', revision) },
    node(id: string, signal: AbortSignal) {
      check()
      return services.api.request({ method: 'GET', path: resourcePath('nodes', id, 'logs/policy'), signal, decode: value => nodeResult(value, id) })
    },
    refreshNode(id: string, signal: AbortSignal) {
      check()
      return services.api.request({ method: 'POST', path: resourcePath('nodes', id, 'logs/policy/refresh'), signal,
        body: { request_id: 'logq_' + crypto.randomUUID().replaceAll('-', '') }, decode: value => nodeResult(value, id) })
    },
  }
}
