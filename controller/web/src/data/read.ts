import type { ApiClient } from './http'
import type { ListQuery, ID } from './contracts'
import * as D from './decoder'
import { listPath, resourcePath, type Resource } from './paths'
// Cross-feature reads only. No workspace, seeds, response cache, or sensitive download helper.
export function createSharedRead(api: ApiClient) {
  const get = <T>(path: string, decode: D.Decode<T>, signal: AbortSignal) => api.request({ method: 'GET', path, decode, signal })
  return Object.freeze({
    nodes: (q: ListQuery, signal: AbortSignal) => get(listPath('nodes',q),D.page(D.node),signal),
    node: (id: ID, signal: AbortSignal) => get(resourcePath('nodes',id),D.node,signal),
    enrollment: (id: ID, signal: AbortSignal) => get(resourcePath('nodes',id,'enrollment'),D.enrollmentStatus,signal),
    preparation: (id: ID, signal: AbortSignal) => get(resourcePath('nodes',id,'preparation'),D.preparation,signal),
    routes: (q: ListQuery, signal: AbortSignal) => get(listPath('routes',q),D.page(D.route),signal),
    route: (id: ID, signal: AbortSignal) => get(resourcePath('routes',id),D.route,signal),
    routeHistory: (id: ID, q: ListQuery, signal: AbortSignal) => get(listPath('routes',q,undefined,id,'history'),D.page(D.routeVersion),signal),
    profiles: (q: ListQuery, signal: AbortSignal) => get(listPath('rule-profiles',q),D.page(D.catalog),signal),
    profile: (id: ID, signal: AbortSignal) => get(resourcePath('rule-profiles',id),D.catalog,signal),
    domainSets: (q: ListQuery, signal: AbortSignal) => get(listPath('domain-sets',q),D.page(D.catalog),signal),
    domainSet: (id: ID, signal: AbortSignal) => get(resourcePath('domain-sets',id),D.catalog,signal),
    egressTargets: (q: ListQuery, signal: AbortSignal, nodeId?: ID) => get(listPath('egress-targets',q,nodeId),D.page(D.egress),signal),
    egressPolicies: (q: ListQuery, signal: AbortSignal, nodeId?: ID) => get(listPath('egress-policies',q,nodeId),D.page(D.egress),signal),
    egressTarget: (id: ID, signal: AbortSignal) => get(resourcePath('egress-targets',id),D.egress,signal),
    egressPolicy: (id: ID, signal: AbortSignal) => get(resourcePath('egress-policies',id),D.egress,signal),
    subscriptions: (q: ListQuery, signal: AbortSignal) => get(listPath('subscriptions',q),D.page(D.subscriptionManagement),signal),
    subscription: (id: ID, signal: AbortSignal) => get(resourcePath('subscriptions',id),D.subscription,signal),
    tasks: (q: ListQuery, signal: AbortSignal) => get(listPath('tasks',q),D.page(D.task),signal),
    task: (id: ID, signal: AbortSignal) => get(resourcePath('tasks',id),D.task,signal),
    references: (resource: Exclude<Resource,'nodes'|'tasks'|'subscriptions'>, id: ID, q: ListQuery, signal: AbortSignal) => get(listPath(resource,q,undefined,id,'references'),D.page(D.id),signal),
  })
}
export type SharedRead = ReturnType<typeof createSharedRead>
