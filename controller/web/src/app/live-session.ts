import { shallowRef } from 'vue'
import type { AppContext } from '../data/context'
import { APIError } from '../data/errors'
export const sessionError = shallowRef<APIError>()
export async function restoreLiveSession(context: AppContext, force = false) {
  if (context.mode !== 'live' || !context.session) return
  if (force || context.session.state.value.state === 'unknown' || !context.instanceID && context.session.state.value.state === 'authenticated') sessionError.value = undefined
  try {
    if (force || context.session.state.value.state === 'unknown') await context.session.restore(context.lifecycleSignal)
    if (context.session.state.value.state === 'authenticated' && (force || !context.instanceID)) await context.refreshCapabilities?.(context.signal)
  } catch (error) {
    if (!context.lifecycleSignal.aborted) sessionError.value = error instanceof APIError ? error : new APIError({ code: 'LIVE_NOT_READY' })
  }
}
