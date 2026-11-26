import type { Page } from './contracts'
import { APIError, argument, cancelled } from './errors'
export function createCursorPages() {
  const cursors: (string | undefined)[] = [undefined]
  let index = 0
  return {
    get cursor() { return cursors[index] }, get page() { return index + 1 }, get hasPrevious() { return index > 0 },
    next<T>(page: Page<T>) { if (page.next_cursor === null) return false; cursors.splice(index + 1); cursors.push(page.next_cursor); index++; return true },
    previous() { if (!index) return false; index--; return true },
    reset() { cursors.splice(1); index = 0 },
  }
}
export function createRequestScope(parent?: AbortSignal) {
  const controller = new AbortController()
  const signal = parent ? AbortSignal.any([parent,controller.signal]) : controller.signal
  return {
    signal, cancel: () => controller.abort(),
    async run<T>(query: (signal: AbortSignal) => Promise<T>): Promise<T> {
      if (signal.aborted) throw cancelled()
      const result = await query(signal)
      if (signal.aborted) throw cancelled()
      return result
    },
  }
}
function delay(ms: number, signal: AbortSignal) {
  return new Promise<void>((resolve,reject) => {
    if (signal.aborted) { reject(cancelled()); return }
    const abort = () => { clearTimeout(timer); signal.removeEventListener('abort',abort); reject(cancelled()) }
    const timer = setTimeout(() => { signal.removeEventListener('abort',abort); resolve() },ms)
    signal.addEventListener('abort',abort,{ once: true })
  })
}
export interface PollOptions<T> {
  signal: AbortSignal; query: (signal: AbortSignal) => Promise<T>; done: (value: T) => boolean
  budgetMs: number; intervalMs?: number; maxAttempts?: number
  retryObservationAdmission?: boolean
}
// Both waiting and active queries share a single bounded budget; never starts background work.
// Pass api.signal in the parent scope to cancel on logout/session change.
export async function pollUntil<T>(options: PollOptions<T>): Promise<T> {
  const { budgetMs, signal: parent } = options, interval = options.intervalMs ?? 1000, attempts = options.maxAttempts ?? 30
  if (!Number.isFinite(budgetMs) || budgetMs <= 0 || budgetMs > 120000 || !Number.isFinite(interval) || interval < 10 || !Number.isInteger(attempts) || attempts < 1 || attempts > 100) return argument()
  const deadline = new AbortController(), signal = AbortSignal.any([parent,deadline.signal])
  const timer = setTimeout(() => deadline.abort(),budgetMs)
  const started = Date.now()
  try {
    for (let i = 0; i < attempts; i++) {
      if (signal.aborted) throw cancelled()
      try {
        // Enforce cancellation even for an injected transport that ignores AbortSignal.
        let abort!: () => void
        const aborted = new Promise<never>((_resolve,reject) => { abort = () => reject(cancelled()); signal.addEventListener('abort',abort,{ once: true }) })
        let value: T
        try { value = await Promise.race([options.query(signal),aborted]) } finally { signal.removeEventListener('abort',abort) }
        if (signal.aborted) throw cancelled()
        if (options.done(value)) return value
      } catch (e) {
        if (!(options.retryObservationAdmission && e instanceof APIError && e.status === 409 && ['OBSERVATION_BUSY','OBSERVATION_BACKOFF','OBSERVATION_UNAVAILABLE'].includes(e.problem.code))) throw e
      }
      if (i + 1 < attempts) await delay(Math.min(interval,Math.max(1,budgetMs - (Date.now() - started))),signal)
    }
    throw new APIError({ code: 'POLL_EXPIRED' })
  } catch (e) { if (deadline.signal.aborted && !parent.aborted) throw new APIError({ code: 'POLL_EXPIRED' }); throw e } finally { clearTimeout(timer) }
}
