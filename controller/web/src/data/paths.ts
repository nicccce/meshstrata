import type { ListQuery } from './contracts'
import { argument } from './errors'
export type Resource = 'nodes' | 'tasks' | 'routes' | 'rule-profiles' | 'domain-sets' | 'egress-targets' | 'egress-policies' | 'subscriptions'
export function resourcePath(resource: Resource, id: string, action?: string) {
  if (!/^[a-z][a-z0-9_]{0,23}_[0-9a-f]{32}$/.test(id)) return argument()
  return `/api/v1/${resource}/${id}${action ? `/${action}` : ''}`
}
export function listPath(resource: Resource, query: ListQuery, nodeId?: string, id?: string, action?: 'history' | 'references') {
  const limit = query.limit ?? 50
  if (!Number.isInteger(limit) || limit < 1 || limit > 200 || (query.cursor !== undefined && !/^[A-Za-z0-9_=-]{1,512}$/.test(query.cursor))) return argument()
  const params = new URLSearchParams({ limit: String(limit) })
  if (query.cursor !== undefined) params.set('cursor',query.cursor)
  if (nodeId !== undefined) { resourcePath('nodes',nodeId); params.set('node_id',nodeId) }
  return `${id ? resourcePath(resource,id,action) : `/api/v1/${resource}`}?${params}`
}
