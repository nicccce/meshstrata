<script setup lang="ts">
import { computed, onMounted, ref, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useB10Action } from '../routes/live'
import { boundedResourceQuery } from '../../data/resource-query'
import { readTrafficHistory, type TrafficHistory, type TrafficKind, type TrafficPeriod, type TrafficSort } from '../../data/traffic-history'

const { t, locale } = useI18n()
const label = (key: string) => t('features.activity.traffic.' + key)
const action = useB10Action()
const kind = ref<TrafficKind>('node'), period = ref<TrafficPeriod>('24'), sort = ref<TrafficSort>('total_desc')
const longPeriod = computed(() => period.value === 'month' || period.value === 'lifetime')
const page = shallowRef<TrafficHistory>(), offset = ref(0)
const previous = ref<number[]>([]), endSlot = ref<number>()

function read(nextOffset = offset.value, nextPrevious = previous.value) {
  const selectedKind = kind.value, selectedPeriod = period.value, selectedSort = sort.value
  const selectedEnd = endSlot.value
  void action.run(signal => boundedResourceQuery(
    s => readTrafficHistory(action.context.api!, selectedKind, selectedPeriod, selectedSort, nextOffset, selectedEnd, s), signal, 15000,
  ), result => { page.value = result; endSlot.value = result.end_slot; offset.value = nextOffset; previous.value = nextPrevious })
}
function reset() {
  action.cancel()
  action.error.value = undefined
  page.value = undefined
  previous.value = []
  offset.value = 0
  endSlot.value = undefined
  read()
}
function next() {
  if (!page.value || page.value.next_offset === null || action.busy.value) return
  read(page.value.next_offset, [...previous.value, offset.value])
}
function back() {
  if (!previous.value.length || action.busy.value) return
  read(previous.value[previous.value.length - 1]!, previous.value.slice(0, -1))
}
function amount(value: string) {
  return new Intl.NumberFormat(locale.value).format(BigInt(value)) + ' B'
}
function date(value: string) {
  return new Intl.DateTimeFormat(locale.value, {
    dateStyle: 'medium', timeStyle: 'short', timeZone: period.value === 'month' ? 'Asia/Shanghai' : undefined,
  }).format(new Date(value))
}
watch([kind, period, sort], reset, { flush: 'sync' })
onMounted(() => read())
</script>

<template>
  <section class="card" :aria-label="label('title')">
    <h2>{{ label('title') }}</h2>
    <p>{{ label('estimateHint') }}</p>
    <p v-if="kind === 'node'">{{ label('nodeHint') }}</p>
    <p v-if="longPeriod">{{ label('historyHint') }}</p>
    <div class="columns">
      <label>{{ label('dimension') }}
        <select v-model="kind">
          <option value="node">{{ label('node') }}</option>
          <option value="subscription">{{ label('subscription') }}</option>
          <option value="route">{{ label('route') }}</option>
        </select>
      </label>
      <label>{{ label('period') }}
        <select v-model="period">
          <option value="1">{{ label('hour') }}</option>
          <option value="24">{{ label('day') }}</option>
          <option value="month">{{ label('month') }}</option>
          <option value="lifetime">{{ label('lifetime') }}</option>
        </select>
      </label>
      <label>{{ label('sort') }}
        <select v-model="sort"><option value="total_desc">{{ label('highest') }}</option><option value="total_asc">{{ label('lowest') }}</option></select>
      </label>
    </div>
    <div class="bar">
      <button type="button" :disabled="action.busy.value" @click="reset">{{ label('refresh') }}</button>
      <button type="button" :disabled="!previous.length || action.busy.value" @click="back">{{ label('previous') }}</button>
      <button type="button" :disabled="!page || page.next_offset === null || action.busy.value" @click="next">{{ label('next') }}</button>
    </div>
    <p v-if="action.busy.value" role="status">{{ label('loading') }}</p>
    <p v-if="action.error.value" role="alert">{{ label('failed') }} · {{ action.error.value.problem.code }}</p>
    <template v-if="page">
      <p v-if="period !== 'lifetime' || page.started_at !== page.ended_at">{{ label('window') }} · {{ date(page.started_at) }} – {{ date(page.ended_at) }}</p>
      <p v-if="!page.items.length">{{ label('empty') }}</p>
      <div v-else class="traffic-table">
        <table>
          <thead><tr>
            <th scope="col">{{ label('name') }}</th>
            <th v-if="kind === 'node'" scope="col">{{ label('interface') }}</th>
            <th scope="col">{{ label(kind === 'node' ? 'received' : 'download') }}</th>
            <th scope="col">{{ label(kind === 'node' ? 'transmitted' : 'upload') }}</th>
            <th scope="col">{{ label('total') }}</th>
            <th scope="col">{{ label('coverage') }}</th>
            <th scope="col">{{ label('samples') }}</th>
            <th v-if="longPeriod" scope="col">{{ label('recordedSince') }}</th>
          </tr></thead>
          <tbody><tr v-for="item in page.items" :key="item.id + '/' + (item.interface ?? '')">
            <td>{{ item.name }}<br><code>{{ item.id }}</code></td>
            <td v-if="kind === 'node'">{{ item.interface || '—' }}</td>
            <td>{{ item.coverage === 'none' ? '—' : amount(item.received_bytes) }}</td>
            <td>{{ item.coverage === 'none' ? '—' : amount(item.transmitted_bytes) }}</td>
            <td>{{ item.coverage === 'none' ? '—' : amount(item.total_bytes) }}</td>
            <td>{{ label(period === 'lifetime' && item.coverage === 'partial' ? 'coverage_uncertain' : 'coverage_' + item.coverage) }}</td>
            <td>{{ item.sample_count }}</td>
            <td v-if="longPeriod">{{ item.recorded_since ? date(item.recorded_since) : '—' }}</td>
          </tr></tbody>
        </table>
      </div>
    </template>
  </section>
</template>

<style scoped>
.traffic-table { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; }
th, td { padding: 0.5rem; border-bottom: 1px solid var(--border-color, #ddd); text-align: left; vertical-align: top; }
</style>
