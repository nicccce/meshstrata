<script setup lang="ts">
import { computed, onMounted, ref, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useB11, useCursor } from '../../data/b11/ui'
import { readNodeLogs } from '../../data/node-logs'
import { boundedResourceQuery } from '../../data/resource-query'
import { useB10Action } from '../routes/live'
import LivePager from '../subscriptions/LivePager.vue'
import { useFormat } from '../../composables/useFormat'

const { t } = useI18n()
const { date } = useFormat()
const label = (key: string) => t('features.activity.logs.' + key)
const l = (key: string) => t('features.activity.liveLogs.' + key)
const ui = useB11()
const list = useCursor(ui, (cursor, signal) => ui.context.read!.nodes({ cursor, limit: 50 }, signal))
const { data: nodes, number, previous } = list
const action = useB10Action()
const selected = ref(''), lines = ref(50), bytes = ref(4096)
const tail = shallowRef<Awaited<ReturnType<typeof readNodeLogs>>>()

const limitsValid = computed(() =>
  Number.isInteger(lines.value) && lines.value >= 1 && lines.value <= 200 &&
  Number.isInteger(bytes.value) && bytes.value >= 1 && bytes.value <= 65536
)
const valid = computed(() => !!selected.value && limitsValid.value)

const feedback = computed(() => {
  const error = action.error.value
  if (!error) return ''
  const code = error.problem.code
  if (code === 'LOG_TIMEOUT' || code === 'STATUS_QUERY_TIMEOUT') return l('timeout')
  if (code === 'LOG_BUSY') return l('busy')
  if (code === 'LOG_OFFLINE') return l('offline')
  if (code === 'LOG_UNSUPPORTED' || error.status === 405) return l('unsupported')
  return l('failed') + ' ' + code
})

watch(nodes, page => {
  if (!page?.items.some(node => node.id === selected.value)) selected.value = ''
})
watch([selected, lines, bytes], () => {
  action.cancel()
  action.error.value = undefined
  tail.value = undefined
}, { flush: 'sync' })

function load() {
  if (!valid.value || action.busy.value) return
  const id = selected.value, maxLines = lines.value, maxBytes = bytes.value
  tail.value = undefined
  void action.run(signal => boundedResourceQuery(
    s => readNodeLogs(ui.context.api!, id, maxLines, maxBytes, s), signal, 13000,
  ), value => { tail.value = value })
}
onMounted(list.load)
</script>

<template>
  <section class="panel" :aria-label="t('features.activity.tabs.logs')">
    <h2>{{ t('features.activity.tabs.logs') }}</h2>
    <LivePager v-if="previous || nodes?.next_cursor || ui.error.value" :page="number"
      :previous="previous" :next="!!nodes?.next_cursor" :busy="ui.busy.value"
      @previous="list.back" @next="list.next" @refresh="list.refresh" />
    <p v-if="ui.error.value" class="field-error" role="alert">{{ ui.error.value.problem.code }}</p>

    <form class="log-form" @submit.prevent="load">
      <label>{{ label('node') }}
        <select v-model="selected" required>
          <option value="" disabled>{{ l('choose') }}</option>
          <option v-for="node in nodes?.items" :key="node.id" :value="node.id">{{ node.name }} · {{ t('status.' + node.control) }}</option>
        </select>
      </label>

      <details :open="!limitsValid" class="advanced-box">
        <summary>{{ l('limitsAdvanced') }}</summary>
        <div class="columns">
          <label>{{ label('lines') }}<input v-model.number="lines" type="number" min="1" max="200" required /></label>
          <label>{{ label('bytes') }}<input v-model.number="bytes" type="number" min="1" max="65536" required /></label>
        </div>
        <p v-if="!limitsValid" class="field-error" role="alert">{{ l('invalidLimits') }}</p>
      </details>

      <div>
        <button class="primary" :disabled="!valid || action.busy.value" type="submit">{{ l('load') }}</button>
      </div>
    </form>

    <div v-if="action.busy.value" class="callout info" role="status">{{ l('loading') }}</div>
    <div v-if="feedback" class="callout danger" role="alert">{{ feedback }}</div>
    <div v-if="tail" class="log-output" aria-live="polite">
      <p v-if="tail.truncated" class="muted">{{ l('truncated') }}</p>
      <p v-if="tail.skipped" class="muted">{{ t('features.activity.liveLogs.skipped', { count: tail.skipped }) }}</p>
      <p v-if="!tail.records.length" class="muted">{{ l('empty') }}</p>
      <pre v-for="(record, index) in tail.records" :key="index">{{ date(record.time) }}  [{{ record.level }}]  {{ record.msg }}<template v-for="key in (['code', 'error', 'stage', 'task', 'node', 'request'] as const)" :key="key"><template v-if="record[key]">  {{ key }}={{ record[key] }}</template></template></pre>
    </div>
  </section>
</template>

<style scoped>
.log-form { display: grid; gap: 14px; margin: 14px 0; }
.log-form select { max-width: 440px; }
.log-output { margin-top: 16px; display: grid; gap: 6px; }
.log-output pre { margin: 0; font-size: 12px; padding: 8px 12px; border-radius: var(--radius-sm); background: #211c29; color: #f6f2fa; overflow-x: auto; }
</style>
