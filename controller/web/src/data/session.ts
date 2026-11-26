import { readonly, shallowRef } from 'vue'
import type { ApiClient } from './http'
import { session as decodeSession } from './decoder'
import { APIError } from './errors'
export interface SessionView { username: string; expiresAt: string }
export type SessionState = { state: 'unknown' | 'anonymous' } | { state: 'authenticated'; user: SessionView }
export function createSession(api: ApiClient) {
  const state = shallowRef<SessionState>({ state: 'unknown' })
  let csrf: string | undefined, expiry: ReturnType<typeof setTimeout> | undefined
  let restoring: Promise<SessionView | null> | undefined
  const clear = () => { csrf = undefined; if (expiry !== undefined) clearTimeout(expiry); expiry = undefined; state.value = { state: 'anonymous' }; restoring = undefined; api.invalidate() }
  function csrfToken() {
    if (state.value.state === 'authenticated' && Date.parse(state.value.user.expiresAt) <= Date.now()) clear()
    return csrf
  }
  function unauthorized(generation: number) { if (generation === api.generation) clear() }
  async function restore(signal: AbortSignal): Promise<SessionView | null> {
    if (restoring) return restoring
    const generation = api.generation
    const current = () => { if (api.generation !== generation || signal.aborted) throw new APIError({ code: 'STALE_RESPONSE' }) }
    const work = (async () => {
      try {
        const wire = await api.request({ method: 'GET', path: '/api/v1/auth/session', signal, decode: decodeSession })
        current()
        const remaining = Date.parse(wire.expires_at) - Date.now()
        if (remaining <= 0) { clear(); return null }
        csrf = wire.csrf_token
        const user = { username: wire.username, expiresAt: wire.expires_at }
        state.value = { state: 'authenticated', user }
        if (expiry !== undefined) clearTimeout(expiry)
        expiry = setTimeout(() => { if (api.generation === generation) clear() }, Math.min(remaining, 86400000))
        return user
      } catch (e) { if (e instanceof APIError && e.status === 401) return null; throw e }
    })()
    restoring = work
    try { return await work } finally { if (restoring === work) restoring = undefined }
  }
  async function login(username: string, password: string, signal: AbortSignal) {
    clear()
    const generation = api.generation
    await api.request({ method: 'POST', path: '/api/v1/auth/login', body: { username, password }, signal, response: 'empty' })
    if (api.generation !== generation || signal.aborted) throw new APIError({ code: 'STALE_RESPONSE' })
    return restore(signal)
  }
  async function logout(signal: AbortSignal) {
    const generation = api.generation
    try { await api.request({ method: 'POST', path: '/api/v1/auth/logout', signal, response: 'empty' }) } finally { if (api.generation === generation) clear() }
  }
  async function changePassword(currentPassword: string, newPassword: string, signal: AbortSignal) {
    const generation = api.generation
    try {
      await api.request({ method: 'POST', path: '/api/v1/auth/password', body: { current_password: currentPassword, new_password: newPassword }, signal, response: 'empty' })
    } catch (e) {
      if (e instanceof APIError && e.failure === 'unknown_outcome' && api.generation === generation) clear()
      throw e
    }
    if (api.generation !== generation || signal.aborted) throw new APIError({ code: 'STALE_RESPONSE' })
    clear() // Server revokes all sessions on confirmed success. Unknown outcome stays explicit.
  }
  return { state: readonly(state), restore, login, logout, changePassword, clear, csrfToken, unauthorized }
}
export type SessionService = ReturnType<typeof createSession>
