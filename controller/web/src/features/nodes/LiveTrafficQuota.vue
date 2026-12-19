<script setup lang="ts">
import { computed, nextTick, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useFormat } from '../../composables/useFormat'
import { quotaAmount, quotaBytes, quotaIntent, quotaUnits, type NodeQuota, type QuotaPolicy, type QuotaUnit } from '../../data/traffic-quota'
import { useB10Action, useB10Mutation } from '../routes/live'
import LiveFeedback from '../routes/LiveFeedback.vue'
import QuotaMeter from './QuotaMeter.vue'
import { useTrafficQuotas } from './useTrafficQuotas'

const props = defineProps<{ nodeId: string }>()
const { t, locale } = useI18n()
const { date } = useFormat()
const label = (key: string, params: Record<string, string | number> = {}) => t('features.nodes.quota.' + key, params)
const editing = ref(false), saved = ref(false)
const heading = ref<HTMLElement>()
const { rows, refresh, busy, error } = useTrafficQuotas(() => [props.nodeId], () => editing.value)
const current = computed(() => rows.value[props.nodeId])
const usage = computed(() => current.value?.usage)
const policy = computed(() => current.value?.policy)
const action = useB10Action()
const mutation = useB10Mutation<NodeQuota>(action)
const locked = computed(() => action.busy.value || mutation.unknown.value)
const offsets = Array.from({ length: 27 }, (_, i) => i - 12)
const zone = (n: number) => 'UTC' + (n > 0 ? '+' + n : n || '')
const draft = reactive({
  iface: '', direction: 'both' as QuotaPolicy['direction'], amount: '', unit: 'GB' as QuotaUnit,
  day: 1, offset: 8, warning: 80, reading: '', readingUnit: 'GB' as QuotaUnit,
})
const limit = computed(() => quotaBytes(draft.amount, draft.unit))
const reading = computed(() => quotaBytes(draft.reading, draft.readingUnit))
const valid = computed(() => /^(?!\.{1,2}$)[a-zA-Z0-9_.-]{1,15}$/.test(draft.iface) &&
  limit.value && limit.value !== '0' && (!draft.reading || reading.value !== undefined) &&
  Number.isInteger(draft.day) && draft.day >= 1 && draft.day <= 31 &&
  Number.isInteger(draft.warning) && draft.warning >= 1 && draft.warning <= 99)
const removesBaseline = computed(() => usage.value?.baseline_at && !draft.reading && policy.value &&
  (draft.iface !== policy.value.interface || draft.direction !== policy.value.direction ||
   draft.day !== policy.value.reset_day || draft.offset !== policy.value.utc_offset))
const displayUnit = computed(() => policy.value ? quotaAmount(policy.value.limit_bytes).unit : 'GB')
function amount(value: string | null) {
  if (value === null) return '—'
  const unit = displayUnit.value
  const n = Number(value) / Number(quotaUnits[unit])
  const text = n > 0 && n < 0.001 ? '<0.001' : new Intl.NumberFormat(locale.value, { maximumFractionDigits: 3 }).format(n)
  return text + ' ' + unit
}
function edit() {
  const p = policy.value
  const quantities = p ? quotaAmount(p.limit_bytes) : { amount: '', unit: 'GB' }
  Object.assign(draft, quantities, {
    iface: p?.interface ?? (current.value?.interfaces.length === 1 ? current.value.interfaces[0] : ''),
    direction: p?.direction ?? 'both', day: p?.reset_day ?? 1, offset: p?.utc_offset ?? 8,
    warning: p?.warn_percent ?? 80, reading: '', readingUnit: quantities.unit,
  })
  saved.value = false
  editing.value = true
}
function cancel() {
  editing.value = false
  action.error.value = undefined
  refresh()
  returnToSummary()
}
function returnToSummary() {
  void nextTick(() => {
    heading.value?.focus({ preventScroll: true })
    heading.value?.scrollIntoView({ block: 'nearest' })
  })
}
function submit(disable = false) {
  const row = current.value
  if (!row || locked.value || (!disable && !valid.value)) return
  const next = disable ? null : {
    interface: draft.iface, direction: draft.direction, limit_bytes: limit.value!,
    warn_percent: draft.warning, reset_day: draft.day, utc_offset: draft.offset,
  }
  void mutation.perform(() => quotaIntent(action.context.api!, row, next, reading.value), result => {
    rows.value = { [result.node_id]: result }
    editing.value = false
    saved.value = true
    error.value = undefined
    returnToSummary()
  })
}
</script>
<template>
  <section class="panel quota" :aria-label="label('title')">
    <div class="heading">
      <div>
        <h2 ref="heading" tabindex="-1">{{ label('title') }}</h2>
        <p class="muted">{{ label('hint') }}</p>
      </div>
      <div v-if="!editing" class="bar">
        <button type="button" :disabled="busy" @click="refresh">{{ label('refresh') }}</button>
        <button v-if="current" type="button" :disabled="busy" @click="edit">{{ label(policy ? 'edit' : 'enable') }}</button>
      </div>
    </div>
    <p v-if="error" role="alert" class="callout warning">{{ label('failed') }} · {{ error.problem.code }}</p>
    <p v-if="saved" role="status" class="success">{{ label('saved') }}</p>
    <template v-if="current && policy && usage">
      <div class="summary">
        <QuotaMeter :quota="current" />
        <dl class="facts">
          <div><dt>{{ label('used') }}</dt><dd>{{ amount(usage.used_bytes) }} / {{ amount(policy.limit_bytes) }}</dd></div>
          <div><dt>{{ label('remaining') }}</dt><dd>{{ amount(usage.remaining_bytes) }}</dd></div>
          <div><dt>{{ label('reset') }}</dt><dd>{{ date(usage.resets_at) }}</dd></div>
        </dl>
      </div>
      <p class="muted">
        {{ policy.interface }} · {{ label(policy.direction) }} · {{ label('rule', { day: policy.reset_day, zone: zone(policy.utc_offset), percent: policy.warn_percent }) }}
      </p>
      <p v-if="usage.baseline_at && usage.baseline_bytes" class="muted">{{ label('baseline', { when: date(usage.baseline_at), amount: amount(usage.baseline_bytes) }) }}</p>
      <p class="muted">
        {{ label('samples', { count: usage.sample_count, expected: usage.expected_samples }) }}
        <span v-if="usage.last_observed_at"> · {{ label('last', { when: date(usage.last_observed_at) }) }}</span>
      </p>
      <p v-if="usage.status === 'unknown'" class="field-hint">{{ label('missing') }}</p>
      <p v-else-if="usage.sample_count < usage.expected_samples" class="field-hint">{{ label('gaps') }}</p>
    </template>

    <form v-if="editing && current" @submit.prevent="submit()">
      <fieldset :disabled="locked">
        <div class="fields">
          <label>{{ label('interface') }}
            <input v-model.trim="draft.iface" list="quota-interfaces" maxlength="15" placeholder="eth0" required />
            <datalist id="quota-interfaces"><option v-for="iface in current.interfaces" :key="iface" :value="iface" /></datalist>
          </label>
          <label>{{ label('direction') }}
            <select v-model="draft.direction"><option v-for="value in ['both', 'tx', 'rx']" :key="value" :value="value">{{ label(value) }}</option></select>
          </label>
          <div>
            <label for="quota-limit">{{ label('limit') }}</label>
            <div class="quantity">
              <input id="quota-limit" v-model.trim="draft.amount" inputmode="decimal" required placeholder="1000" />
              <select v-model="draft.unit" :aria-label="label('unit')"><option v-for="(_, unit) in quotaUnits" :key="unit">{{ unit }}</option></select>
            </div>
          </div>
          <label>{{ label('day') }}<input v-model.number="draft.day" type="number" min="1" max="31" required /></label>
          <label>{{ label('zone') }}
            <select v-model="draft.offset"><option v-for="offset in offsets" :key="offset" :value="offset">{{ zone(offset) }}</option></select>
          </label>
          <label>{{ label('warningAt') }}<input v-model.number="draft.warning" type="number" min="1" max="99" required /></label>
        </div>
        <p class="field-hint">{{ label('interfaceHint') }}</p>
        <div class="calibrate">
          <div>
            <label for="quota-reading">{{ label('reading') }}</label>
            <div class="quantity">
              <input id="quota-reading" v-model.trim="draft.reading" inputmode="decimal" :placeholder="label('optional')" />
              <select v-model="draft.readingUnit" :aria-label="label('readingUnit')"><option v-for="(_, unit) in quotaUnits" :key="unit">{{ unit }}</option></select>
            </div>
          </div>
          <p class="field-hint">{{ label('readingHint') }}</p>
        </div>
        <p v-if="removesBaseline" class="callout warning">{{ label('clears') }}</p>
        <p v-if="!valid" class="field-hint">{{ label('invalid') }}</p>
        <div class="bar">
          <button class="primary" :disabled="!valid" type="submit">{{ label('save') }}</button>
          <button type="button" @click="cancel">{{ label('cancel') }}</button>
          <button v-if="policy" type="button" class="text-button disable" @click="submit(true)">{{ label('disable') }}</button>
        </div>
      </fieldset>
      <LiveFeedback :busy="action.busy.value" :error="action.error.value" :unknown="mutation.unknown.value" @replay="mutation.replay" />
    </form>
  </section>
</template>
<style scoped>
.heading, .summary { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 16px; }
.quota h2, .quota p, .facts { margin: 0; }
.quota h2 { scroll-margin-top: 100px; }
.quota p { font-size: 13px; margin-top: 5px; }
.success { color: var(--color-success); }
.summary, form { border-top: 1px solid var(--color-border); margin-top: 14px; padding-top: 16px; }
.summary { margin-bottom: 12px; gap: 24px; }
.summary > :first-child { flex: 1 1 190px; }
.facts { flex: 3 1 460px; display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
dd { font-weight: 620; font-variant-numeric: tabular-nums; }
fieldset { padding: 0; border: none; margin: 0; }
.fields, .calibrate { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 250px), 1fr)); gap: 14px 18px; }
.quota label { margin: 0; }
label input, label select, .quantity { display: block; margin-top: 4px; width: 100%; }
.quantity { display: flex; gap: 6px; }
.quantity input { flex: 1; width: 0; }
.quantity select { width: auto; }
.calibrate { margin: 16px 0; align-items: center; }
.calibrate p { grid-column: span 2; }
.bar { display: flex; gap: 8px; flex-wrap: wrap; }
form .bar { margin-top: 12px; }
.disable { color: var(--color-error); margin-left: auto; }
@media(max-width: 960px) { .calibrate p { grid-column: 1 / -1; } }
</style>
