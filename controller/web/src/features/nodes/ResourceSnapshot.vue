<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import type { ResourceSnapshot, ResourceMetric } from '../../data/resource-snapshot'
import { resourceNumber } from '../../data/resource-snapshot'
import { useFormat } from '../../composables/useFormat'
import StatusBadge from '../../components/StatusBadge.vue'

const props = defineProps<{ snapshot: ResourceSnapshot }>()
const { t, locale } = useI18n()
const { bytes: formatBytes, rate: formatRate, date } = useFormat()
const l = (key: string) => t(`features.nodes.resources.${key}`)

const showLoopback = ref(false)
const fmtBytes = (value: string | null) => value == null ? l('unavailable') : formatBytes(value)
const fmtPercent = (value: number | null) => resourceNumber(value, locale.value, '%') ?? l('unavailable')
const fmtRate = (value: number | null) => value == null ? l('unavailable') : formatRate(value)
const state = (metric: ResourceMetric) => l('availability.' + metric.state)
const pctWidth = (value: number | null) => value == null ? 0 : Math.min(100, Math.max(0, Math.round(value)))

const visibleInterfaces = computed(() => {
  const list = props.snapshot.network.interfaces
  if (showLoopback.value) return list
  const nonLo = list.filter(i => i.name !== 'lo' && !i.name.startsWith('lo:'))
  return nonLo.length ? nonLo : list
})
</script>
<template>
  <div class="resource-snapshot">
    <div class="snap-head muted">
      <StatusBadge :status="snapshot.state" :label="state(snapshot)" />
      <span>{{ l('sampleTime') }}: {{ date(snapshot.started_at) }}</span>
      <span>{{ l('window') }}: {{ snapshot.interval.elapsed_ms }} ms</span>
      <span v-if="snapshot.reason">{{ snapshot.reason }}</span>
    </div>

    <div class="metrics">
      <section class="metric-card" :aria-label="l('cpu')">
        <div class="metric-top">
          <h3>{{ l('cpu') }}</h3>
          <StatusBadge :status="snapshot.cpu.state" :label="state(snapshot.cpu)" />
        </div>
        <div class="metric-main">{{ fmtPercent(snapshot.cpu.usage_percent) }}</div>
        <div class="progress-bar"><span :style="{ width: pctWidth(snapshot.cpu.usage_percent) + '%' }" /></div>
        <p class="muted">{{ l('logicalCPUs') }}: {{ snapshot.cpu.logical_cpus ?? l('unavailable') }}</p>
        <p v-if="snapshot.cpu.reason" class="muted">{{ snapshot.cpu.reason }}</p>
      </section>

      <section class="metric-card" :aria-label="l('memory')">
        <div class="metric-top">
          <h3>{{ l('memory') }}</h3>
          <StatusBadge :status="snapshot.memory.state" :label="state(snapshot.memory)" />
        </div>
        <div class="metric-main">{{ fmtBytes(snapshot.memory.used_bytes) }} / {{ fmtBytes(snapshot.memory.total_bytes) }}</div>
        <div class="progress-bar"><span :style="{ width: pctWidth(snapshot.memory.used_percent) + '%' }" /></div>
        <p class="muted">{{ fmtPercent(snapshot.memory.used_percent) }} · {{ l('available') }} {{ fmtBytes(snapshot.memory.available_bytes) }}</p>
        <p v-if="snapshot.memory.reason" class="muted">{{ snapshot.memory.reason }}</p>
      </section>

      <section class="metric-card" :aria-label="l('disk')">
        <div class="metric-top">
          <h3>{{ l('disk') }}</h3>
          <StatusBadge :status="snapshot.disk.state" :label="state(snapshot.disk)" />
        </div>
        <div class="metric-main">{{ fmtBytes(snapshot.disk.used_bytes) }} / {{ fmtBytes(snapshot.disk.total_bytes) }}</div>
        <div class="progress-bar"><span :style="{ width: pctWidth(snapshot.disk.used_percent) + '%' }" /></div>
        <p class="muted">{{ fmtPercent(snapshot.disk.used_percent) }} · {{ l('available') }} {{ fmtBytes(snapshot.disk.available_bytes) }}</p>
        <p v-if="snapshot.disk.reason" class="muted">{{ snapshot.disk.reason }}</p>
      </section>
    </div>

    <section class="net-section" :aria-label="l('network')">
      <div class="net-head">
        <div class="net-title">
          <h3>{{ l('network') }}</h3>
          <StatusBadge :status="snapshot.network.state" :label="state(snapshot.network)" />
        </div>
        <label v-if="snapshot.network.interfaces.some(i => i.name === 'lo' || i.name.startsWith('lo:'))" class="inline-check">
          <input v-model="showLoopback" type="checkbox" /> {{ l('allInterfaces') }}
        </label>
      </div>
      <p v-if="snapshot.network.reason" class="muted">{{ snapshot.network.reason }}</p>
      <p v-if="!visibleInterfaces.length" class="muted">{{ l('noInterfaces') }}</p>
      <div v-else class="table-scroll">
        <table>
          <thead>
            <tr>
              <th>{{ l('interface') }}</th>
              <th>{{ l('metricState') }}</th>
              <th>{{ l('rxRate') }}</th>
              <th>{{ l('txRate') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="iface in visibleInterfaces" :key="iface.index + ':' + iface.name">
              <th scope="row">{{ iface.name }} <small>#{{ iface.index }}</small></th>
              <td><StatusBadge :status="iface.state" :label="state(iface)" /><small v-if="iface.reason">{{ iface.reason }}</small></td>
              <td>{{ fmtRate(iface.rx_bytes_per_second) }}</td>
              <td>{{ fmtRate(iface.tx_bytes_per_second) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <details class="advanced-box">
      <summary>{{ l('scopeNotes') }}</summary>
      <ul class="scope-list muted">
        <li>{{ l('cpuScope') }} ({{ snapshot.scope.cpu }})</li>
        <li>{{ l('memoryScope') }} ({{ date(snapshot.memory.measured_at) }} · {{ snapshot.scope.memory }})</li>
        <li>{{ l('diskScope') }} ({{ date(snapshot.disk.measured_at) }} · {{ snapshot.scope.disk }})</li>
        <li>{{ l('networkScope') }} ({{ snapshot.scope.network }})</li>
      </ul>
    </details>
  </div>
</template>
<style scoped>
.resource-snapshot { display: grid; gap: 18px; margin-top: 12px; }
.snap-head { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; font-size: 13px; }
.metrics { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }
.metric-card { padding: 16px; border: 1px solid var(--color-border); border-radius: var(--radius-md); background: var(--color-surface-subtle); display: grid; gap: 10px; align-content: start; min-width: 0; }
.metric-top { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.metric-top h3 { margin: 0; font-size: 15px; }
.metric-main { font-size: 18px; font-weight: 640; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.metric-card p { margin: 0; font-size: 13px; }
.net-section { min-width: 0; }
.net-head { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; margin-bottom: 10px; }
.net-title { display: flex; align-items: center; gap: 8px; }
.net-title h3 { margin: 0; font-size: 15px; }
.inline-check { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; cursor: pointer; }
table { width: 100%; border-collapse: collapse; text-align: left; min-width: 500px; }
td, th { padding: 10px 12px; border-bottom: 1px solid var(--color-border); overflow-wrap: anywhere; }
th { font-size: 13px; color: var(--color-muted); font-weight: 550; }
small { display: block; color: var(--color-muted); font-weight: 400; }
.scope-list { margin: 10px 0 0; padding-left: 18px; display: grid; gap: 4px; font-size: 13px; }
@media (max-width: 850px) { .metrics { grid-template-columns: 1fr; } }
</style>
