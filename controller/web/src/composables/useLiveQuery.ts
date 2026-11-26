import { shallowRef } from 'vue'
import { APIError } from '../data/errors'
import { useRequestScope } from './useRequestScope'
export function useLiveQuery<T>() {
  const scope = useRequestScope(), data = shallowRef<T>(), error = shallowRef<APIError>(), loading = shallowRef(false), queriedAt = shallowRef<string>()
  async function run(query: (signal: AbortSignal) => Promise<T>) {
    if (loading.value || scope.signal.aborted) return false
    loading.value = true; error.value = undefined
    try { data.value = await scope.run(query); queriedAt.value = new Date().toISOString(); return true }
    catch (e) { if (!scope.signal.aborted) error.value = e instanceof APIError ? e : new APIError({ code: 'QUERY_FAILED' }); return false }
    finally { loading.value = false }
  }
  return { data, error, loading, queriedAt, run, cancel: scope.cancel }
}
