import { computed, onBeforeUnmount, shallowRef, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useAppContext } from '../../app/context'
import { useRequestScope } from '../../composables/useRequestScope'
import { createCursorPages } from '../operations'
import { createB11, type Intent } from './index'
import { APIError } from '../errors'
import type { Page } from '../contracts'

export function useB11() {
  const context = useAppContext(), scope = useRequestScope(), { t, locale } = useI18n()
  if (context.mode !== 'live' || !context.api || !context.read || !context.session) throw new APIError({ code: 'LIVE_NOT_READY' })
  const b = createB11({ api: context.api, read: context.read, session: context.session, get capabilities() { return context.capabilities } })
  const error = shallowRef<APIError>(), busy = shallowRef(false), notice = shallowRef('')
  const date = (value: string) => new Intl.DateTimeFormat(locale.value,{ dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value))
  const l = (key: string) => t(`features.subscriptions.live.${key}`)
  async function run<T>(action: (signal: AbortSignal) => Promise<T>): Promise<T | undefined> {
    if (busy.value || scope.signal.aborted) return
    error.value = undefined; notice.value = ''; busy.value = true
    try { return await scope.run(action) }
    catch (e) { if (!scope.signal.aborted) error.value = e instanceof APIError ? e : new APIError({ code: 'REQUEST_FAILED' }); return undefined }
    finally { busy.value = false }
  }
  return { b, context, scope, error, busy, notice, l, date, run }
}
export type UI = ReturnType<typeof useB11>
export function useIntent(ui: UI) {
  let current: Intent<unknown> | undefined, commit: ((value: unknown) => void) | undefined
  const replayable = shallowRef(false), pending = shallowRef(false)
  const clear = () => { current = undefined; commit = undefined; replayable.value = false; pending.value = false }
  ui.scope.signal.addEventListener('abort',clear,{ once: true })
  onBeforeUnmount(clear)
  async function execute() {
    if (!current || ui.busy.value) return
    const request = current, callback = commit
    const result = await ui.run(signal => request.execute(signal))
    if (ui.scope.signal.aborted) return
    replayable.value = ui.error.value?.failure === 'unknown_outcome' || ui.error.value?.failure === 'cancelled' || ui.error.value?.problem.code === 'INVALID_API_RESPONSE'
    if (result !== undefined) { clear(); callback?.(result) }
    else if (!replayable.value) clear()
  }
  return {
    replayable, pending,
    async submit<T>(make: () => Intent<T>, onSuccess: (result: T) => void) {
      if (pending.value || ui.busy.value) return
      try { current = make(); commit = value => onSuccess(value as T); pending.value = true; await execute() }
      catch (e) { ui.error.value = e instanceof APIError ? e : new APIError({ code: 'INVALID_ARGUMENT' }); clear() }
    }, replay: execute,
  }
}
export function useCursor<T>(ui: UI, query: (cursor: string | undefined, signal: AbortSignal) => Promise<Page<T>>) {
  const pages = createCursorPages(), data = shallowRef<Page<T>>(), number = shallowRef(1), previous = shallowRef(false)
  async function load() { const value = await ui.run(signal => query(pages.cursor,signal)); if (value) { data.value = value; number.value = pages.page; previous.value = pages.hasPrevious } }
  return { data, number, previous, load, async next() { if (data.value && pages.next(data.value)) await load() }, async back() { if (pages.previous()) await load() }, async refresh() { pages.reset(); await load() } }
}
export function useMemoryForm(snapshot: () => unknown, message: () => string) {
  let saved = JSON.stringify(snapshot())
  const version = shallowRef(0), dirty = computed(() => { version.value; return JSON.stringify(snapshot()) !== saved })
  const beforeUnload = (event: BeforeUnloadEvent) => { if (dirty.value) { event.preventDefault(); event.returnValue = '' } }
  window.addEventListener('beforeunload',beforeUnload)
  onBeforeUnmount(() => window.removeEventListener('beforeunload',beforeUnload))
  const canLeave = () => !dirty.value || window.confirm(message())
  onBeforeRouteLeave(canLeave)
  onBeforeRouteUpdate((to,from) => JSON.stringify(to.params) === JSON.stringify(from.params) || canLeave())
  return { dirty, markSaved() { saved = JSON.stringify(snapshot()); version.value++ } }
}
export function requireReview(snapshot: () => unknown) {
  const reviewed = shallowRef(''), value = computed(() => JSON.stringify(snapshot()))
  watch(value,() => { reviewed.value = '' },{ flush: 'sync' })
  return { valid: computed(() => reviewed.value !== '' && reviewed.value === value.value), confirm() { reviewed.value = value.value }, invalidate() { reviewed.value = '' } }
}
