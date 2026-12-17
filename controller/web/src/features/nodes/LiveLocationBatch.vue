<script setup lang="ts">
import { ref, shallowRef, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { entityLocation } from '../../app/router'
import { createLocation, type NodeLocation } from '../../data/location'
import { pollUntil } from '../../data/operations'
import { useB10Action } from '../routes/live'
import LiveFeedback from '../routes/LiveFeedback.vue'
import StatusBadge from '../../components/StatusBadge.vue'

const props = defineProps<{ ids: string[]; names?: Record<string, string> }>()
const a = useB10Action(), { t } = useI18n()
const l = (key: string) => t(`features.nodes.automatic.${key}`)
const api = createLocation({ api: a.context.api!, read: a.context.read!, session: a.context.session!, capabilities: a.context.capabilities })
const rows = shallowRef<NodeLocation[]>([])
const conflicts = ref<string[]>([])

function fill() {
  if (a.busy.value) return
  conflicts.value = []
  void a.run(async signal => {
    const current = await Promise.all(props.ids.map(id => api.read(id, signal)))
    const result = await api.batch(current, signal)
    if (signal.aborted) return []
    conflicts.value = result.items.filter(x => x.error).map(x => `${props.names?.[x.node_id] || x.node_id}: ${x.error!.code}`)
    const locations = result.items.flatMap(x => x.location ? [x.location] : [])
    rows.value = locations
    return pollUntil({
      signal,
      query: s => Promise.all(locations.map(v => api.read(v.node_id, s))),
      done: values => {
        rows.value = values
        return values.every(v => !['queued', 'pending', 'not_checked', 'stale'].includes(v.state))
      },
      budgetMs: 60000,
      intervalMs: 1500,
      maxAttempts: 40,
    })
  }, v => { rows.value = v })
}

watch(() => props.ids, () => { a.cancel(); rows.value = []; conflicts.value = [] })
</script>
<template>
  <section class="batch-box">
    <p class="muted">{{ l('batchHelp') }}</p>
    <LiveFeedback :busy="a.busy.value" :error="a.error.value" />
    <div class="batch-actions">
      <button type="button" :disabled="a.busy.value || !props.ids.length" @click="fill">{{ l('batch') }}</button>
      <button v-if="a.busy.value" type="button" @click="a.cancel">{{ l('cancel') }}</button>
    </div>
    <p v-for="err in conflicts" :key="err" role="alert" class="field-error">{{ err }}</p>
    <ul v-if="rows.length" class="batch-list">
      <li v-for="v in rows" :key="v.node_id">
        <RouterLink :to="entityLocation('node', v.node_id)">{{ names?.[v.node_id] || v.node_id }}</RouterLink>
        <StatusBadge :status="v.state" :label="l('states.' + v.state)" />
        <span>{{ [v.metadata.country, v.metadata.city].filter(Boolean).join(' · ') || '—' }}</span>
        <span v-if="v.error_code" class="code-pill">{{ v.error_code }}</span>
      </li>
    </ul>
  </section>
</template>
<style scoped>
.batch-box { margin-top: 12px; display: grid; gap: 12px; }
.batch-actions { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
.batch-actions button { min-height: 40px; }
.batch-list { list-style: none; padding: 0; margin: 0; display: grid; gap: 8px; }
.batch-list li { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; padding: 10px 12px; border: 1px solid var(--color-border); border-radius: var(--radius-sm); background: var(--color-surface); overflow-wrap: anywhere; }
</style>
