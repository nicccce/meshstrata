import { computed, ref, onBeforeUnmount } from 'vue'
import { useAppContext } from '../../app/context'
import { useRequestScope } from '../../composables/useRequestScope'
import { createB10 } from '../../data/b10'
import { APIError } from '../../data/errors'
import { createRequestScope } from '../../data/operations'
export function useB10() {
  const context = useAppContext()
  if (!context.api || !context.read || !context.session) throw new APIError({ code: 'LIVE_NOT_READY' })
  return { context, service: createB10({ api: context.api, read: context.read, session: context.session, capabilities: context.capabilities }), scope: useRequestScope() }
}
// Each panel has a latest-query generation; leaving/closing prevents old UI writes.
export function useB10Action() {
  const { context, service, scope } = useB10()
  const busy = ref(false), error = ref<APIError>(), epoch = ref(0)
  let active: ReturnType<typeof createRequestScope> | undefined
  function cancel() { epoch.value++; active?.cancel(); busy.value = false }
  onBeforeUnmount(cancel)
  async function run<T>(operation: (signal: AbortSignal) => Promise<T>, commit: (value: T) => void = () => {}) {
    cancel(); const current = epoch.value; active = createRequestScope(scope.signal); busy.value = true; error.value = undefined
    try { const value = await active.run(operation); if (current === epoch.value) commit(value); return value }
    catch (e) { if (current === epoch.value && !active.signal.aborted) error.value = e instanceof APIError ? e : new APIError({ code: 'ACTION_UNAVAILABLE' }); return undefined }
    finally { if (current === epoch.value) busy.value = false }
  }
  const errorText = computed(() => error.value ? `${error.value.status || ''} ${error.value.problem.code}${error.value.problem.current_revision ? ` · r${error.value.problem.current_revision}` : ''}` : '')
  return { context, service, scope, busy, error, errorText, run, cancel }
}

import { createMutationSlot, type Intent } from '../../data/b10/state'
export function useB10Mutation<T>(action: ReturnType<typeof useB10Action>) {
  const slot = createMutationSlot<T>(), unknown = ref(false)
  let complete: (value: T) => void = () => {}
  async function perform(make: () => Intent<T>, commit: (value: T) => void) {
    if (unknown.value || action.busy.value) return
    complete = commit
    await action.run(signal => slot.run(make(),signal),commit)
    unknown.value = slot.unknown
  }
  async function replay() { await action.run(signal => slot.replay(signal),complete); unknown.value = slot.unknown }
  return { unknown, perform, replay }
}
