import type { Mutation, PinWire } from './contracts'
import type { ApiClient, Method, Request } from './http'
import { pin as decodePin } from './decoder'
import { APIError, argument } from './errors'
export function validateMutation(value: Mutation, kind: 'create' | 'edit') {
  if (!Number.isSafeInteger(value.expected_revision) || (kind === 'create' ? value.expected_revision !== 0 : value.expected_revision <= 0 || value.expected_revision >= Number.MAX_SAFE_INTEGER) || !/^[\x21-\x7e]{1,128}$/.test(value.idempotency_key)) return argument()
}
export function newMutation(expectedRevision: number): Readonly<Mutation> {
  const value = { expected_revision: expectedRevision, idempotency_key: crypto.randomUUID() }
  validateMutation(value, expectedRevision === 0 ? 'create' : 'edit')
  return Object.freeze(value)
}
export function immutablePin(value: PinWire): PinWire { return Object.freeze(decodePin(value)) }
function freeze<T>(value: T): Readonly<T> {
  if (value && typeof value === 'object') { for (const v of Object.values(value)) freeze(v); Object.freeze(value) }
  return value
}
// An intent owns exactly one serialized body/key in one session generation. No automatic retry.
// Use only endpoints with documented persistent idempotency; observations are excluded.
export function mutationIntent<T>(api: ApiClient, request: Request<T> & { method: Exclude<Method,'GET'>; body: Mutation & Record<string,unknown> }) {
  validateMutation(request.body, request.body.expected_revision === 0 ? 'create' : 'edit')
  if (/\/(?:observe|validate|preview|download-link|credentials|enrollment)$/.test(request.path) || request.path.includes('/auth/')) return argument()
  let body: typeof request.body
  try { body = JSON.parse(JSON.stringify(request.body)) } catch { return argument() }
  freeze(body)
  const snapshot = Object.freeze({ ...request, body })
  const generation = api.generation
  let executing = false
  return Object.freeze({
    body: body as Readonly<typeof body>,
    toJSON() { return { kind: 'mutation_intent' } },
    async execute(signal: AbortSignal): Promise<T> {
      if (api.generation !== generation) throw new APIError({ code: 'SESSION_CHANGED' })
      if (executing) throw new APIError({ code: 'REQUEST_BUSY' })
      executing = true
      try { return await api.request({ ...snapshot, signal }) } finally { executing = false }
    },
  })
}
