import type { LiveServices } from '../context'
import { requireCapability } from '../context'
import type { CatalogWire, ClientPreferencesWire, ListQuery, PinWire, SubscriptionWire, TaskWire } from '../contracts'
import { mutationIntent, newMutation, immutablePin } from '../mutation'
import * as D from '../decoder'
import { resourcePath } from '../paths'
import { APIError } from '../errors'

export type CatalogKind = 'rule-profiles' | 'domain-sets'
export interface ProfileInput { id?: string; revision: number; name: string; source: string; sets: readonly PinWire[] }
export interface SetInput { id?: string; revision: number; name: string; domains: string[] }
export interface SubscriptionInput {
  id?: string; revision: number; name: string; expires_at: string; profile: PinWire; routes: readonly PinWire[]; preferences: ClientPreferencesWire
}
export function createB11(services: LiveServices) {
  const { api, read } = services
  function intent<T>(capability: 'catalog' | 'subscriptions' | 'tasks', method: 'POST' | 'PATCH' | 'DELETE', path: string, revision: number, data: Record<string, unknown>, decode: D.Decode<T>) {
    requireCapability(services, capability)
    return mutationIntent(api, { method, path, body: { ...data, ...newMutation(revision) }, signal: api.signal, decode })
  }
  const catalogRead = (kind: CatalogKind, id: string, signal: AbortSignal) => { requireCapability(services,'catalog'); return kind === 'rule-profiles' ? read.profile(id,signal) : read.domainSet(id,signal) }
  return Object.freeze({
    profiles(q: ListQuery, signal: AbortSignal) { requireCapability(services,'catalog'); return read.profiles(q,signal) },
    domainSets(q: ListQuery, signal: AbortSignal) { requireCapability(services,'catalog'); return read.domainSets(q,signal) },
    catalog: catalogRead,
    references(kind: CatalogKind, id: string, q: ListQuery, signal: AbortSignal) { requireCapability(services,'catalog'); return read.references(kind,id,q,signal) },
    profileIntent(input: ProfileInput) {
      return intent('catalog',input.id ? 'PATCH' : 'POST',input.id ? resourcePath('rule-profiles',input.id) : '/api/v1/rule-profiles',input.revision,{ name: input.name, source: input.source, sets: input.sets.map(immutablePin) },D.pinAccepted)
    },
    defaultProfileIntent(name: string, confirmed: boolean) {
      if (!confirmed) throw new APIError({ code: 'CONFIRMATION_REQUIRED' })
      return intent('catalog','POST','/api/v1/rule-profiles',0,{ name, source: 'MATCH,All-Proxies', sets: [] },D.pinAccepted)
    },
    domainSetIntent(input: SetInput) {
      return intent('catalog',input.id ? 'PATCH' : 'POST',input.id ? resourcePath('domain-sets',input.id) : '/api/v1/domain-sets',input.revision,{ name: input.name, domains: input.domains },D.pinAccepted)
    },
    archiveIntent(kind: CatalogKind, item: CatalogWire) { return intent('catalog','DELETE',resourcePath(kind,item.pin.id),item.pin.revision,{},D.archive) },
    subscriptions(q: ListQuery, signal: AbortSignal) { requireCapability(services,'subscriptions'); return read.subscriptions(q,signal) },
    subscription(id: string, signal: AbortSignal) { requireCapability(services,'subscriptions'); return read.subscription(id,signal) },
    routes(q: ListQuery, signal: AbortSignal) { requireCapability(services,'routes'); return read.routes(q,signal) },
    route(id: string, signal: AbortSignal) { requireCapability(services,'routes'); return read.route(id,signal) },
    subscriptionIntent(input: SubscriptionInput) {
      return intent('subscriptions',input.id ? 'PATCH' : 'POST',input.id ? resourcePath('subscriptions',input.id) : '/api/v1/subscriptions',input.revision,{
        name: input.name, expires_at: D.timestamp(input.expires_at), profile: immutablePin(input.profile), routes: input.routes.map(immutablePin), preferences: input.preferences,
      },D.subscription)
    },
    profileAdoptionIntent(sub: SubscriptionWire, profile: PinWire) { return intent('subscriptions','POST',resourcePath('subscriptions',sub.id,'rule-profile'),sub.revision,{ profile: immutablePin(profile) },D.subscriptionManagement) },
    routeAdoptionIntent(sub: SubscriptionWire, route: PinWire) { return intent('subscriptions','POST',resourcePath('subscriptions',sub.id,'route-adoptions'),sub.revision,{ route: immutablePin(route) },D.subscription) },
    renewIntent(sub: SubscriptionWire, expiresAt: string) { return intent('subscriptions','POST',resourcePath('subscriptions',sub.id,'renew'),sub.revision,{ expires_at: D.timestamp(expiresAt) },D.subscriptionManagement) },
    resetTokenIntent(sub: SubscriptionWire) { return intent('subscriptions','POST',resourcePath('subscriptions',sub.id,'reset-token'),sub.revision,{},D.subscriptionManagement) },
    deleteIntent(sub: SubscriptionWire) { return intent('subscriptions','DELETE',resourcePath('subscriptions',sub.id),sub.revision,{},D.subscriptionManagement) },
    preview(sub: SubscriptionWire, signal: AbortSignal) {
      requireCapability(services,'subscriptions')
      return api.request({ method: 'POST',path: resourcePath('subscriptions',sub.id,'preview'),body: newMutation(sub.revision),signal,decode: D.subscriptionPreview })
    },
    async copyLink(id: string, trustedManagementOrigin: string, signal: AbortSignal) {
      requireCapability(services,'subscriptions')
      // This deployment contract requires cfg.PublicOrigin == the HTTPS management origin.
      // Origin is an explicit trusted input from window.location.origin, never the returned link.
      const decode = D.downloadLink(trustedManagementOrigin)
      return api.request({ method: 'POST',path: resourcePath('subscriptions',id,'download-link'),signal,decode })
    },
    tasks(q: ListQuery, signal: AbortSignal) { requireCapability(services,'tasks'); return read.tasks(q,signal) },
    task(id: string, signal: AbortSignal) { requireCapability(services,'tasks'); return read.task(id,signal) },
    taskActionIntent(task: TaskWire, action: 'retry' | 'cancel') {
      if (!taskActionAllowed(task,action)) throw new APIError({ code: 'TASK_ACTION_UNAVAILABLE' },501)
      return intent('tasks','POST',resourcePath('tasks',task.id,action),task.revision,{},D.taskAccepted)
    },
    overview(q: ListQuery, signal: AbortSignal) {
      requireCapability(services,'nodes'); requireCapability(services,'routes'); requireCapability(services,'subscriptions'); requireCapability(services,'tasks')
      return Promise.all([read.nodes(q,signal),read.routes(q,signal),read.subscriptions(q,signal),read.tasks(q,signal)])
    },
  })
}
export type B11 = ReturnType<typeof createB11>
export type Intent<T> = { execute(signal: AbortSignal): Promise<T> }
export function taskActionAllowed(task: TaskWire, action: 'retry' | 'cancel', now = Date.now()) {
  // B04 templates/armed/restrictions are server-only. Eligible is permission to attempt,
  // never a promise of acceptance; 409/501 remain authoritative.
  if (!task.nodes.length || !['publish','rollback'].includes(task.kind)) return false
  return action === 'cancel' ? ['queued','running'].includes(task.state) && Date.parse(task.deadline) > now : ['failed','timed_out','cancelled'].includes(task.state)
}
