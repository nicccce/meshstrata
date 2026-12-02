import { onBeforeUnmount } from 'vue'
import { useAppContext } from '../app/context'
import { createRequestScope } from '../data/operations'
export function useRequestScope(kind: 'session' | 'auth' = 'session') {
  const context = useAppContext(), scope = createRequestScope(kind === 'auth' ? context.lifecycleSignal : context.signal)
  onBeforeUnmount(scope.cancel)
  // A leave guard can be rejected by a dirty form. Cancel only when the page
  // actually unmounts, so choosing Stay keeps its request scope usable.
  return scope
}
// Login intentionally advances the session generation. Its caller must survive
// that transition, while still cancelling on leave/unmount/mode disposal.
export function useAuthScope() { return useRequestScope('auth') }
