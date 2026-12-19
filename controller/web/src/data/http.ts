import type { Decode } from './decoder'
import { downloadLink, record, problem, businessIssue, array } from './decoder'
import { APIError, argument, invalid, cancelled } from './errors'
export type Method = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
interface RequestBase { method: Method; path: string; signal: AbortSignal; body?: unknown }
export type Request<T> = RequestBase & ({ response?: 'json'; decode: Decode<T>; statuses?: readonly number[] } | { response: 'empty'; decode?: never; statuses?: readonly number[] })
export interface ApiClient {
  readonly generation: number
  readonly signal: AbortSignal
  request<T = void>(request: Request<T>): Promise<T>
  invalidate(): void
}
export interface HTTPOptions {
  fetcher?: typeof fetch
  signal?: AbortSignal
  csrf?: () => string | undefined
  onUnauthorized?: (generation: number) => void
}
const resources = 'nodes|tasks|routes|rule-profiles|domain-sets|egress-targets|egress-policies|subscriptions'
const identity = '[a-z][a-z0-9_]{0,23}_[0-9a-f]{32}'
const adminPath = new RegExp(`^/api/v1/(?:(?:system|capabilities|settings/location|nodes/location-batch)|auth/(?:login|session|logout|password)|(?:${resources})(?:/${identity}(?:/(?:resources(?:/query|/queries/resq_[0-9a-f]{32})?|location|metadata|setup-plan|setup-apply|setup|enrollment|remove|certificates/revoke|preparation|observe|drain-legacy|switch-v2|cancel|retry|rollback|history|validate|publish|references|copy|credentials|preview|renew|reset-token|rule-profile|download-link))?)?)$`)
export function controlledPath(path: string, method: Method): string {
  if (typeof path !== 'string' || path.length > 2048 || /[\\#\x00-\x20]/.test(path)) return argument()
  const [base, query, extra] = path.split('?')
  if (base === '/api/v1/scripts') return method === 'GET' && query === undefined ? path : argument()
  if (/^\/api\/v1\/scripts\/script_[0-9a-f]{32}(?:\/(?:run|cancel))?$/.test(base!)) {
    const methods = /\/(?:run|cancel)$/.test(base!) ? ['POST'] : ['GET', 'PUT', 'DELETE']
    return methods.includes(method) && query === undefined ? path : argument()
  }
  if (base === '/api/v1/traffic/quotas') {
    if (method !== 'GET' || extra !== undefined || !query) return argument()
    const params = new URLSearchParams(query)
    const ids = params.getAll('node_id')
    if (ids.length < 1 || ids.length > 25 || params.size !== ids.length || new Set(ids).size !== ids.length ||
        !ids.every(id => /^node_[a-f0-9]{32}$/.test(id))) return argument()
    return path
  }
  if (/^\/api\/v1\/nodes\/node_[a-f0-9]{32}\/traffic-quota$/.test(base!)) {
    return method === 'PUT' && query === undefined ? path : argument()
  }
  if (base === '/api/v1/egress-policies/default') return method === 'POST' && query === undefined ? path : argument()
  if (base === '/api/v1/traffic/history') {
    if (method !== 'GET' || extra !== undefined || !query) return argument()
    const params = new URLSearchParams(query)
    const keys = [...params.keys()]
    const hours = params.get('hours'), period = params.get('period')
    const validPeriod = period === null ? hours === '1' || hours === '24' : hours === null && (period === 'month' || period === 'lifetime')
    if (keys.length < 3 || keys.length > 5 || new Set(keys).size !== keys.length || !keys.every(key => ['kind', 'hours', 'period', 'sort', 'offset', 'end_slot'].includes(key)) ||
        !['node', 'subscription', 'route'].includes(params.get('kind') ?? '') ||
        !validPeriod ||
        !['total_desc', 'total_asc'].includes(params.get('sort') ?? '') ||
        (params.has('offset') && !/^(0|[1-9][0-9]{0,8})$/.test(params.get('offset')!)) ||
        (params.has('end_slot') && !/^(0|[1-9][0-9]{0,12})$/.test(params.get('end_slot')!))) return argument()
    return path
  }
  if (base === '/api/v1/settings/node-setup') return method === 'GET' && query === undefined ? path : argument()
  if (base === '/api/v1/settings/node-setup/resolve') return method === 'POST' && query === undefined ? path : argument()
  if (base === '/api/v1/settings/logs' || base === '/api/v1/settings/logs/debug') {
    const allowed = base.endsWith('/debug') ? ['POST', 'DELETE'] : ['GET', 'PUT']
    return allowed.includes(method) && query === undefined && extra === undefined ? path : argument()
  }
  if (new RegExp(`^/api/v1/nodes/${identity}/logs/policy(?:/refresh)?$`).test(base!)) {
    const expected = base.endsWith('/refresh') ? 'POST' : 'GET'
    return method === expected && query === undefined && extra === undefined ? path : argument()
  }
  if (new RegExp(`^/api/v1/nodes/${identity}/install-ticket$`).test(base!)) {
    return method === 'POST' && query === undefined ? path : argument()
  }
  if (new RegExp(`^/api/v1/nodes/${identity}/logs/tail$`).test(base!)) {
    return method === 'POST' && query === undefined ? path : argument()
  }
  if (new RegExp(`^/api/v1/subscriptions/${identity}/usage/query$`).test(base!)) {
    return method === 'POST' && query === undefined && extra === undefined ? path : argument()
  }
  if (new RegExp(`^/api/v1/subscriptions/${identity}/route-adoptions$`).test(base!)) {
    return method === 'POST' && query === undefined && extra === undefined ? path : argument()
  }
  if (!adminPath.test(base!) || extra !== undefined) return argument()
  if (query !== undefined) {
    if (method !== 'GET' || !query) return argument()
    const params = new URLSearchParams(query); const seen = new Set<string>()
    if (base === '/api/v1/capabilities') {
      if (query !== 'contract=meshstrata.frontend.v2') return argument()
      return path
    }
    for (const [key, value] of params) {
      if (seen.has(key)) return argument(); seen.add(key)
      if (key === 'limit' ? !/^(?:[1-9]\d?|1\d\d|200)$/.test(value) : key === 'cursor' ? !/^[A-Za-z0-9_=-]{1,512}$/.test(value) : key === 'request_id' ? !(base.endsWith('/resources') && /^resq_[0-9a-f]{32}$/.test(value)) : key === 'node_id' ? !new RegExp(`^${identity}$`).test(value) : true) return argument()
    }
  }
  return path
}
function retryAfter(value: string | null): number | undefined {
  if (!value) return
  const ms = /^\d{1,8}$/.test(value) ? Number(value) * 1000 : Date.parse(value) - Date.now()
  return Number.isFinite(ms) ? Math.min(86400000, Math.max(0, ms)) : undefined
}
// Sole administrative fetch boundary. Inert until explicitly called; no retries or logging.
export function createHTTP(options: HTTPOptions = {}): ApiClient {
  let epoch = 0, lifetime = new AbortController()
  const fetcher = options.fetcher ?? ((...args) => fetch(...args))
  const client: ApiClient = {
    get generation() { return epoch }, get signal() { return options.signal ? AbortSignal.any([lifetime.signal,options.signal]) : lifetime.signal },
    invalidate() { epoch++; lifetime.abort(); lifetime = new AbortController() },
    async request<T>(input: Request<T>): Promise<T> {
      const path = controlledPath(input.path, input.method)
      if (!['GET','POST','PUT','PATCH','DELETE'].includes(input.method) || input.method === 'GET' && input.body !== undefined) return argument()
      const current = epoch, epochSignal = lifetime.signal
      const signal = AbortSignal.any([input.signal, epochSignal, ...(options.signal ? [options.signal] : [])])
      if (signal.aborted) throw cancelled()
      const write = input.method !== 'GET', login = path === '/api/v1/auth/login' && input.method === 'POST'
      const headers: Record<string,string> = { Accept: 'application/json' }
      if (write && !login) {
        const csrf = options.csrf?.()
        if (!csrf) throw new APIError({ code: 'UNAUTHENTICATED' },401)
        headers['X-CSRF-Token'] = csrf
      }
      let body: string | undefined
      if (input.body !== undefined) {
        try { body = JSON.stringify(input.body) } catch { return argument() }
        if (!body || body.length > 262144) return argument()
        headers['Content-Type'] = 'application/json'
      }
      const fresh = () => { if (current !== epoch) throw new APIError({ code: 'STALE_RESPONSE' }); if (signal.aborted) throw cancelled() }
      let response: Response
      try {
        response = await fetcher(path, { method: input.method, signal, credentials: 'same-origin', cache: 'no-store', redirect: 'error', referrerPolicy: 'no-referrer', headers, ...(body === undefined ? {} : { body }) })
      } catch {
        fresh()
        throw new APIError({ code: write ? 'OUTCOME_UNKNOWN' : 'NETWORK_UNAVAILABLE' })
      }
      fresh()
      if (response.redirected || response.type === 'opaqueredirect') return invalid()
      if (response.status === 401) options.onUnauthorized?.(current)
      // 401 invalidates sibling requests, but this request retains its precise auth error.
      if (response.status === 401) throw new APIError({ code: 'UNAUTHENTICATED' },401)
      let value: unknown
      if (response.status !== 204) {
        try {
          if (response.headers.get('content-type')?.split(';')[0]?.trim() !== 'application/json') return invalid()
          const raw = await response.text()
          if (raw.length > 2 * 1024 * 1024) return invalid()
          value = JSON.parse(raw)
        } catch (e) {
          fresh()
          if (e instanceof APIError) throw e
          throw new APIError({ code: write && response.ok ? 'OUTCOME_UNKNOWN' : 'INVALID_API_RESPONSE' },response.status)
        }
      }
      fresh()
      if (!response.ok) {
        let safe = { code: 'INVALID_API_RESPONSE' }, issues: ReturnType<typeof businessIssue>[] = []
        try { if (record(value)) { safe = problem(value.error); if (value.issues !== undefined) issues = array(businessIssue,128)(value.issues) } } catch { /* no raw error escapes */ }
        throw new APIError(safe,response.status,issues,retryAfter(response.headers.get('Retry-After')))
      }
      const allowed = input.statuses ?? (input.response === 'empty' ? [204] : [200,202])
      if (!allowed.includes(response.status)) return invalid()
      if (input.response === 'empty') {
        if (response.status !== 204) return invalid()
        return undefined as T
      }
      if (response.status === 204) return invalid()
      try { return input.decode(value) } catch { return invalid() }
    },
  }
  return client
}

// Fetch the exact client-facing configuration, without the administrator cookie.
export async function subscriptionFile(origin: string, link: unknown, signal: AbortSignal) {
  const { download_url } = downloadLink(origin)(link)
  const response = await fetch(download_url, { signal, mode: 'same-origin', credentials: 'omit', cache: 'no-store', referrerPolicy: 'no-referrer', redirect: 'error' })
  if (!response.ok || response.redirected || response.headers.get('content-type')?.split(';')[0] !== 'application/yaml') throw new APIError({ code: 'CONFIG_UNAVAILABLE' },response.status)
  const file = await response.blob()
  if (!file.size || signal.aborted) return invalid()
  return file
}
