import type { SubscriptionManagementWire, SubscriptionWire, TaskWire } from '../contracts'
import { APIError } from '../errors'
import { pollUntil } from '../operations'
export function authorization(sub: SubscriptionManagementWire, now = Date.now()): 'active' | 'expired' | 'revoked' {
  return sub.revoked_at !== null ? 'revoked' : Date.parse(sub.expires_at) <= now ? 'expired' : 'active'
}
export function toUTC(local: string): string {
  const date = new Date(local)
  if (!local || !Number.isFinite(date.getTime())) throw new APIError({ code: 'INVALID_EXPIRY' })
  return date.toISOString()
}
export function toLocal(utc: string) {
  const d = new Date(utc), local = new Date(d.getTime() - d.getTimezoneOffset()*60000)
  return local.toISOString().slice(0,16)
}
export function operationTasks(sub: SubscriptionWire) {
  return [...new Set(sub.operations.flatMap(o => [o.task_id,o.cleanup_task_id]).filter((id): id is string => id !== null))]
}
export function taskDone(task: TaskWire) { return !['queued','running'].includes(task.state) }
export function followTask(query: (signal: AbortSignal) => Promise<TaskWire>, signal: AbortSignal, budgetMs = 120000) {
  return pollUntil({ query, signal, budgetMs, intervalMs: 2000, maxAttempts: 60, done: taskDone })
}
// No URL in a reactive DTO/list/cache. Explicit clipboard or short manual fallback only.
export function createLinkLease(parent: AbortSignal) {
  let value = '', epoch = 0
  const clear = () => { value = ''; epoch++ }
  parent.addEventListener('abort',clear,{ once: true })
  return {
    get value() { return value },
    clear,
    async copy(load: () => Promise<{ download_url: string }>, write: (text: string) => Promise<void>) {
      clear(); const own = epoch
      if (parent.aborted) return 'cancelled' as const
      const link = await load()
      if (parent.aborted || own !== epoch) return 'cancelled' as const
      value = link.download_url
      try {
        await write(value)
        if (own !== epoch || parent.aborted) return 'cancelled' as const
        clear(); return 'copied' as const
      } catch {
        if (own !== epoch || parent.aborted) return 'cancelled' as const
        return 'manual' as const
      }
    },
    dispose() { clear(); parent.removeEventListener('abort',clear) },
    toJSON() { return { kind: 'sensitive_link_lease' } },
  }
}
