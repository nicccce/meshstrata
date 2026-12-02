import { shallowRef } from 'vue'
import type { Capabilities, CapabilitiesWire } from './contracts'
import { createHTTP, type ApiClient } from './http'
import { createSession, type SessionService } from './session'
import { createSharedRead, type SharedRead } from './read'
import { createLiveData } from './live'
import { createLiveDraftStore, type DraftStore, type StorageLike } from './drafts'
import { createTaskReferences } from './task-references'
import { capabilities as decodeCapabilities } from './decoder'
import { APIError } from './errors'
const unavailable: Capabilities = Object.freeze({ auth: false, nodes: false, tasks: false, preparation: false, routes: false, catalog: false, egress: false, subscriptions: false, nodeSetup: false, dualReality: false, cleanupStatus: false, boundedLogs: false })
export interface LiveServices {
  readonly api: ApiClient; readonly read: SharedRead; readonly session: SessionService
  readonly capabilities: Readonly<Capabilities>
}
export interface AppContext {
  readonly mode: 'demo' | 'live'; readonly api: ApiClient | null; readonly read: SharedRead | null
  readonly session: SessionService | null; readonly capabilities: Readonly<Capabilities>
  readonly signal: AbortSignal; readonly lifecycleSignal: AbortSignal; readonly drafts: DraftStore | null
  readonly references: ReturnType<typeof createTaskReferences>
  readonly instanceID: string | null
  refreshCapabilities?(signal: AbortSignal): Promise<Readonly<Capabilities>>
  dispose(): void
}
export function createDemoContext(drafts: DraftStore | null = null): AppContext {
  const lifetime = new AbortController()
  return Object.freeze({ mode: 'demo', api: null, read: null, session: null, capabilities: unavailable, signal: lifetime.signal, lifecycleSignal: lifetime.signal, drafts, references: createTaskReferences(), instanceID: null, dispose() { lifetime.abort() } })
}
export function createLiveContext(options: { fetcher?: typeof fetch; storage?: StorageLike } = {}) {
  let session!: SessionService
  const lifetime = new AbortController()
  const api = createHTTP({ signal: lifetime.signal, fetcher: options.fetcher, csrf: () => session.csrfToken(), onUnauthorized: generation => session.unauthorized(generation) })
  session = createSession(api)
  const read = createSharedRead(api), data = createLiveData(api), references = createTaskReferences()
  const flags = shallowRef<Readonly<Capabilities>>(unavailable), instance = shallowRef<string | null>(null)
  let projection: CapabilitiesWire | undefined
  function clearProjection() { flags.value = unavailable; projection = undefined; instance.value = null; references.clear() }
  // Session generation changes invalidate all capability/data associations. No persistent DTO cache.
  api.signal.addEventListener('abort', clearProjection, { once: true })
  async function refreshCapabilities(signal: AbortSignal) {
    const wire = await api.request({ method: 'GET', path: '/api/v1/capabilities', signal, decode: decodeCapabilities })
    projection = wire; instance.value = wire.instance_id
    flags.value = Object.freeze({ ...wire.api, nodeSetup: false, dualReality: false, cleanupStatus: false, boundedLogs: false })
    api.signal.addEventListener('abort',clearProjection,{ once: true })
    return flags.value
  }
  const context: AppContext & { readonly data: typeof data; refreshCapabilities: typeof refreshCapabilities; services(): LiveServices } = {
    mode: 'live', api, read, session, data, references, refreshCapabilities,
    get capabilities() { return flags.value }, get instanceID() { return instance.value },
    get signal() { return AbortSignal.any([lifetime.signal,api.signal]) },
    lifecycleSignal: lifetime.signal,
    get drafts() {
      const user = session.state.value
      return projection && user.state === 'authenticated' && options.storage ? createLiveDraftStore({ mode: 'live', instance: projection.instance_id, subject: user.user.username },options.storage,context.signal) : null
    },
    services() { if (session.state.value.state !== 'authenticated' || !projection) throw new APIError({ code: 'LIVE_NOT_READY' }); return { api, read, session, get capabilities() { return flags.value } } },
    dispose() { lifetime.abort(); session.clear(); clearProjection() },
  }
  return Object.freeze(context)
}
export function requireCapability(services: LiveServices, capability: keyof Capabilities) {
  if (!services.capabilities[capability]) throw new APIError({ code: 'CAPABILITY_UNAVAILABLE' },501)
}
