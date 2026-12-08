// Synthetic usage-contract values; not evidence of a running Agent or kernel.
export const uid = (prefix, number = 1) => prefix + '_' + String(number).padStart(32, '0')
const pin = (prefix, number = 1) => ({ id: uid(prefix, number), revision: 1, digest: String(number).repeat(64).slice(0, 64) })
export function usageSubscription(number = 1) {
  return {
    id: uid('subscription', number), name: 'Usage subscription ' + number, revision: 3,
    updated_at: '2026-12-08T01:00:00Z', expires_at: '2099-12-08T01:00:00Z', revoked_at: null,
    profile: pin('profile'), sync: 'confirmed', desired_revision: 3, confirmed_revision: 3,
    preferences: { mode: 'tun', ipv6: false, business_udp: false, all_routes_group: true, group_by_exit: true, selections: [], dns: { bootstrap: [], proxy_servers: [], business: [] } },
    entries: [1, 2].map(index => ({ id: uid('entry', number * 10 + index), identity_id: uid('identity', number * 10 + index), generation: 1, route: pin('route'), name: 'Entry ' + index, protocol: 'ss2022', host: '127.0.0.1', port: 23000 + index, expires_at: '2099-12-08T01:00:00Z', revoked_at: null, sync: 'confirmed', cleanup: 'none' })),
    operations: [],
  }
}
export function usageResult(subscription, requestID, mode = 'active') {
  const zero = mode === 'zero', missing = ['partial', 'offline', 'unsupported', 'unknown'].includes(mode)
  const numbers = value => ({ active_connections: value === null ? null : zero ? '0' : '1', active_uploaded_bytes: value, active_downloaded_bytes: zero ? '0' : value === null ? null : '0', active_total_bytes: value })
  const entries = subscription.entries.map((entry, index) => {
    const absent = missing && (index === 1 || mode !== 'partial')
    return {
      node_id: uid('node', index + 1), entry_id: entry.id, identity_id: entry.identity_id, generation: entry.generation, route: { ...entry.route },
      state: absent ? 'unavailable' : 'available', ...(absent ? { reason: mode === 'unknown' ? 'future_reason' : mode === 'partial' || mode === 'offline' ? 'offline' : 'unsupported' } : {}),
      sample_started_at: absent ? null : '2026-12-08T01:00:00.001Z', sample_finished_at: absent ? null : '2026-12-08T01:00:00.009Z',
      ...numbers(absent ? null : zero ? '0' : mode === 'large' && index === 0 ? '18446744073709551615' : mode === 'large' ? '0' : String((index + 1) * 1024)),
    }
  })
  const sum = field => entries.reduce((total, entry) => total + BigInt(entry[field]), 0n).toString()
  return {
    contract: 'meshstrata.subscription.usage.v1', request_id: requestID, subscription_id: subscription.id,
    subscription_revision: subscription.revision, desired_revision: subscription.desired_revision,
    semantics: 'active_connection_snapshot', state: missing ? mode === 'partial' ? 'partial' : 'unavailable' : 'available', coverage: missing ? mode === 'partial' ? 'partial' : 'none' : 'complete',
    started_at: '2026-12-08T01:00:00Z', finished_at: '2026-12-08T01:00:00.010Z', entries,
    totals: missing ? null : { active_connections: sum('active_connections'), active_uploaded_bytes: sum('active_uploaded_bytes'), active_downloaded_bytes: sum('active_downloaded_bytes'), active_total_bytes: sum('active_total_bytes') },
    history: { uploaded_bytes: null, downloaded_bytes: null, connections_established: null }, history_reason: 'kernel_active_snapshot_only',
  }
}
