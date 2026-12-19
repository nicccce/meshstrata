import { onBeforeUnmount, onMounted, shallowRef, watch } from 'vue'
import { boundedResourceQuery } from '../../data/resource-query'
import { readQuotas, type NodeQuota } from '../../data/traffic-quota'
import { useB10Action } from '../routes/live'

// Read only the visible nodes. Keep the last snapshot on failure and pause
// while the administrator is editing, so polling cannot replace their revision.
export function useTrafficQuotas(ids: () => string[], paused: () => boolean = () => false) {
  const action = useB10Action()
  const rows = shallowRef<Record<string, NodeQuota>>({})
  function refresh() {
    const selected = ids()
    if (!selected.length || paused() || action.busy.value) return
    void action.run(signal => boundedResourceQuery(
      s => readQuotas(action.context.api!, selected, s), signal, 15000,
    ), result => { rows.value = Object.fromEntries(result.map(row => [row.node_id, row])) })
  }
  watch(ids, () => {
    action.cancel()
    action.error.value = undefined
    rows.value = {}
    refresh()
  }, { immediate: true })
  const tick = () => { if (!document.hidden) refresh() }
  let timer: ReturnType<typeof setInterval>
  onMounted(() => {
    timer = setInterval(tick, 60_000)
    document.addEventListener('visibilitychange', tick)
  })
  onBeforeUnmount(() => {
    clearInterval(timer)
    document.removeEventListener('visibilitychange', tick)
  })
  return { rows, refresh, busy: action.busy, error: action.error }
}
