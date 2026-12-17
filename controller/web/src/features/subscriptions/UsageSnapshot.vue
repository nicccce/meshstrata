<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { UsageDisplay } from './usage-view'
import { usageReasons } from '../../data/subscription-usage'
import { useFormat } from '../../composables/useFormat'
import StatusBadge from '../../components/StatusBadge.vue'

defineProps<{ value: UsageDisplay }>()
const { t, locale } = useI18n()
const { bytes: formatBytes, date } = useFormat()
const l = (key: string) => t(`features.subscriptions.usageLive.${key}`)

const count = (value: string | null) => value === null ? l('unavailable') : BigInt(value).toLocaleString(locale.value)
const reason = (code: string) => usageReasons.has(code) ? l('reasons.' + code) : l('unknownReason')
const bytes = (value: string | null) => value == null ? l('unavailable') : formatBytes(value)
</script>
<template>
  <div class="usage-snapshot">
    <div class="snap-head muted">
      <StatusBadge :status="value.state" :label="l('availability.' + value.state)" />
      <span>{{ value.complete ? l('complete') : l('incomplete') }} ({{ value.covered }} / {{ value.requested }})</span>
      <span>r{{ value.subscriptionRevision }}</span>
      <span>{{ date(value.requestedAt) }}</span>
    </div>
    <p class="muted">{{ l('scope') }}</p>

    <section :aria-label="l('totals')">
      <h3>{{ l('totals') }}</h3>
      <p v-if="!value.complete" class="muted">{{ l('noPartialTotal') }}</p>
      <div class="summary-grid">
        <div class="metric-tile"><span>{{ l('activeConnections') }}</span><strong>{{ count(value.complete ? value.totals.connections : null) }}</strong></div>
        <div class="metric-tile"><span>{{ l('uploaded') }}</span><strong>{{ bytes(value.complete ? value.totals.uploaded : null) }}</strong></div>
        <div class="metric-tile"><span>{{ l('downloaded') }}</span><strong>{{ bytes(value.complete ? value.totals.downloaded : null) }}</strong></div>
        <div class="metric-tile"><span>{{ l('activeTotal') }}</span><strong>{{ bytes(value.complete ? value.totals.total : null) }}</strong></div>
      </div>
    </section>

    <p v-if="!value.entries.length" class="muted">{{ l('noEntries') }}</p>
    <div v-else class="table-scroll">
      <table>
        <thead>
          <tr>
            <th>{{ l('entry') }}</th>
            <th>{{ l('entryState') }}</th>
            <th>{{ l('activeConnections') }}</th>
            <th>{{ l('uploaded') }}</th>
            <th>{{ l('downloaded') }}</th>
            <th>{{ l('sampleTime') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="entry in value.entries" :key="entry.entryId + ':' + entry.identityId + ':' + entry.generation">
            <th scope="row">
              <code>{{ entry.entryId }}</code>
              <small>{{ l('route') }}: {{ entry.routeId }} · r{{ entry.routeRevision }}</small>
              <small>{{ l('entryNode') }}: {{ entry.nodeId }}</small>
            </th>
            <td>
              <StatusBadge :status="entry.state" :label="l('availability.' + entry.state)" />
              <small v-if="entry.reason">{{ reason(entry.reason) }} · {{ entry.reason }}</small>
            </td>
            <td>{{ count(entry.connections) }}</td>
            <td>{{ bytes(entry.uploaded) }}</td>
            <td>{{ bytes(entry.downloaded) }}</td>
            <td>{{ entry.startedAt ? date(entry.startedAt) : l('unavailable') }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
<style scoped>
.usage-snapshot { min-width: 0; display: grid; gap: 14px; }
.snap-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; font-size: 13px; }
.summary-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin-top: 8px; }
.metric-tile { padding: 12px 14px; border: 1px solid var(--color-border); border-radius: var(--radius-sm); background: var(--color-surface-subtle); display: grid; gap: 4px; }
.metric-tile span { font-size: 12px; color: var(--color-muted); }
.metric-tile strong { font-size: 18px; font-variant-numeric: tabular-nums; }
table { min-width: 720px; width: 100%; border-collapse: collapse; text-align: left; }
th, td { padding: 12px; border-bottom: 1px solid var(--color-border); vertical-align: top; }
small { display: block; color: var(--color-muted); font-weight: normal; }
code { overflow-wrap: anywhere; font-size: 12px; }
@media (max-width: 760px) { .summary-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
</style>
