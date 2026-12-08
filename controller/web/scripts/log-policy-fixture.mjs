// Synthetic policy DTOs. Never counted as a real logger, node or rotation result.
export const policyNodeID = n => 'node_' + String(n).padStart(32, '0')
export const baseLogPolicy = () => ({ level: 'warn', file_bytes: 5242880, files: 4, total_bytes: 20971520, retention_seconds: 604800 })
export function policyReport(revision = 1, policy = baseLogPolicy(), source = 'management') {
  return { revision: source === 'startup_config' ? 0 : revision, source, policy: { ...policy }, effective_level: policy.level, debug_until: null, debug_state: 'stopped', observed_at: '2026-12-08T08:00:01Z', logging: { state: 'ready', dropped: '0' } }
}
export function logSettings(configured = false) {
  const policy = baseLogPolicy()
  return { contract: 'meshstrata.log-policy.v1', revision: 1, configured, policy, debug_until: null, debug_state: 'stopped', controller: { state: 'confirmed', report: policyReport(1, configured ? policy : { ...policy, level: 'info', file_bytes: 1048576 }, configured ? 'management' : 'startup_config') }, replayed: false, operation_revision: 0 }
}
export function nodeLogPolicy(id, settings, mode = 'pending') {
  const supported = !['unsupported', 'offline'].includes(mode)
  return { contract: 'meshstrata.node.log-policy.v1', node_id: id, connection: mode === 'offline' ? 'offline' : 'online', capability: mode === 'offline' ? 'offline' : supported ? 'supported' : 'unsupported', state: mode, desired_revision: settings.revision, configured: settings.configured, actual: mode === 'unsupported' ? null : policyReport(mode === 'confirmed' ? settings.revision : Math.max(0, settings.revision - 1), settings.policy, settings.configured ? 'management' : 'startup_config'), ...(mode === 'unsupported' ? { error_code: 'LOG_POLICY_UNSUPPORTED' } : mode === 'offline' ? { error_code: 'LOG_POLICY_OFFLINE' } : {}) }
}
