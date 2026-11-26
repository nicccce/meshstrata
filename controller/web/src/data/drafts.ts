import { ref, type Ref } from 'vue'
import type { Draft } from '../domain'
import { APIError, argument } from './errors'
export interface DraftStore {
  readonly epoch: Readonly<Ref<number>>
  load(id: string): Draft | undefined
  save(draft: Draft): void
  remove(id: string): void
}
export interface DraftScope { mode: 'live'; instance: string; subject: string }
export interface StorageLike { getItem(key: string): string | null; setItem(key: string, value: string): void; removeItem(key: string): void }
const forbiddenKey = /token|password|secret|credential|authorization|key|capability|download|url|yaml|response|cache|body/i
const forbiddenValue = /https?:\/\/|\/subscriptions\/v1\/|-----BEGIN|(?:^|\n)\s*(?:proxies|proxy-providers|mixed-port|tun|listeners)\s*:|(?:password|secret|token|uuid|private-key)\s*[:=]/i
function inspect(value: unknown, depth = 0): void {
  if (depth > 12) return argument()
  if (typeof value === 'string' && (value.length > 16384 || forbiddenValue.test(value))) throw new APIError({ code: 'SENSITIVE_DRAFT_REJECTED' })
  if (value && typeof value === 'object') for (const [key, v] of Object.entries(value)) {
    if (forbiddenKey.test(key)) throw new APIError({ code: 'SENSITIVE_DRAFT_REJECTED' })
    inspect(v, depth + 1)
  }
}
const reference = (v: unknown): v is string => typeof v === 'string' && /^[a-zA-Z0-9_.-]{1,128}$/.test(v)
// Deliberately small live whitelist. No response snapshots, source text, full YAML or material fields.
export function projectLiveDraft(value: unknown): Draft {
  inspect(value)
  if (!value || typeof value !== 'object') return argument()
  const v = value as Record<string,unknown>
  const keys = new Set(['id','feature','name','nodeIds','routeIds','objectId','profileId','step','updatedAt'])
  if (Object.keys(v).some(key => !keys.has(key))) throw new APIError({ code: 'DRAFT_FIELD_UNSUPPORTED' })
  if (!reference(v.id) || !reference(v.feature) || typeof v.name !== 'string' || v.name.length > 128 || !Array.isArray(v.nodeIds) || !v.nodeIds.every(reference) || !Array.isArray(v.routeIds) || !v.routeIds.every(reference) || v.nodeIds.length > 200 || v.routeIds.length > 200) return argument()
  if (v.objectId !== undefined && !reference(v.objectId) || v.profileId !== undefined && !reference(v.profileId) || v.step !== undefined && !reference(v.step)) return argument()
  return { id: v.id, feature: v.feature, name: v.name, nodeIds: [...v.nodeIds], routeIds: [...v.routeIds], ...(v.objectId ? { objectId: v.objectId as string } : {}), ...(v.profileId ? { profileId: v.profileId as string } : {}), ...(v.step ? { step: v.step as string } : {}), updatedAt: new Date().toISOString() }
}
export function createLiveDraftStore(scope: DraftScope, storage: StorageLike, signal?: AbortSignal): DraftStore {
  if (scope.mode !== 'live' || !/^[A-Za-z0-9_-]{1,128}$/.test(scope.instance) || !/^[a-zA-Z0-9_.-]{1,64}$/.test(scope.subject)) return argument()
  const prefix = `meshstrata.drafts.v1.live.${scope.instance}.${scope.subject}.`, epoch = ref(0)
  const key = (id: string) => { if (!reference(id)) return argument(); return prefix + id }
  const active = () => { if (signal?.aborted) throw new APIError({ code: 'DRAFT_SCOPE_EXPIRED' }) }
  return {
    epoch,
    load(id) {
      active()
      try { const raw = storage.getItem(key(id)); if (!raw) return; return projectLiveDraft(JSON.parse(raw)) } catch { throw new APIError({ code: 'DRAFT_STORAGE_INVALID' }) }
    },
    save(draft) { active(); const projected = projectLiveDraft(draft); try { storage.setItem(key(draft.id),JSON.stringify(projected)) } catch { throw new APIError({ code: 'DRAFT_STORAGE_UNAVAILABLE' }) } },
    remove(id) { active(); storage.removeItem(key(id)); epoch.value++ },
  }
}
