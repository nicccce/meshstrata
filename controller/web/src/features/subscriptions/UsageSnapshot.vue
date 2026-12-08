<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { UsageDisplay } from './usage-view'
import { usageReasons } from '../../data/subscription-usage'
import { resourceBytes } from '../../data/resource-snapshot'
const props = defineProps<{ value: UsageDisplay }>()
const { t, locale } = useI18n()
const l = (key: string) => t(`features.subscriptions.usageLive.${key}`)
const count = (value: string | null) => value === null ? l('unavailable') : BigInt(value).toLocaleString(locale.value)
const reason = (code: string) => usageReasons.has(code) ? l('reasons.' + code) : l('unknownReason')
const bytes = (value: string | null) => resourceBytes(value, locale.value) ?? l('unavailable')
</script>
<template>
  <div class="usage-snapshot">
    <p>{{ l('resultState') }}: {{ l('availability.' + value.state) }} · {{ value.complete ? l('complete') : l('incomplete') }}</p>
    <p>{{ l('coverage') }}: {{ value.covered }} / {{ value.requested }} · {{ l('revision') }} {{ value.subscriptionRevision }}</p>
    <p>{{ l('queryTime') }}: {{ value.requestedAt }} → {{ value.finishedAt || l('unavailable') }}</p>
    <p class="scope">{{ l('scope') }}</p>
    <section :aria-label="l('totals')">
      <h3>{{ l('totals') }}</h3>
      <p v-if="!value.complete">{{ l('noPartialTotal') }}</p>
      <dl>
        <dt>{{ l('activeConnections') }}</dt><dd>{{ count(value.complete ? value.totals.connections : null) }}</dd>
        <dt>{{ l('uploaded') }}</dt><dd>{{ bytes(value.complete ? value.totals.uploaded : null) }}</dd>
        <dt>{{ l('downloaded') }}</dt><dd>{{ bytes(value.complete ? value.totals.downloaded : null) }}</dd>
        <dt>{{ l('activeTotal') }}</dt><dd>{{ bytes(value.complete ? value.totals.total : null) }}</dd>
      </dl>
    </section>
    <p v-if="!value.entries.length">{{ l('noEntries') }}</p>
    <div v-else class="table-scroll">
      <table>
        <thead><tr><th>{{ l('entry') }}</th><th>{{ l('entryState') }}</th><th>{{ l('activeConnections') }}</th><th>{{ l('uploaded') }}</th><th>{{ l('downloaded') }}</th><th>{{ l('sampleTime') }}</th></tr></thead>
        <tbody><tr v-for="entry in value.entries" :key="entry.entryId + ':' + entry.identityId + ':' + entry.generation">
          <th scope="row"><code>{{ entry.entryId }}</code><small>{{ l('identity') }}: {{ entry.identityId }} · {{ l('generation') }} {{ entry.generation }}</small><small>{{ l('route') }}: {{ entry.routeId }} · r{{ entry.routeRevision }}</small><small>{{ l('entryNode') }}: {{ entry.nodeId }}</small></th>
          <td>{{ l('availability.' + entry.state) }}<small v-if="entry.reason">{{ reason(entry.reason) }} · {{ entry.reason }}</small></td>
          <td>{{ count(entry.connections) }}</td><td>{{ bytes(entry.uploaded) }}</td><td>{{ bytes(entry.downloaded) }}</td>
          <td>{{ entry.startedAt || l('unavailable') }}<small>→ {{ entry.finishedAt || l('unavailable') }}</small></td>
        </tr></tbody>
      </table>
    </div>
  </div>
</template>
<style scoped>
.usage-snapshot { min-width: 0; }
p, dd, small { overflow-wrap: anywhere; line-height: 1.6; }
dl { display: grid; grid-template-columns: minmax(120px, 1fr) 2fr; gap: 10px; }
dd { margin: 0; }
table { min-width: 800px; width: 100%; border-collapse: collapse; text-align: left; }
th, td { padding: 12px; border-bottom: 1px solid var(--color-border); vertical-align: top; }
small { display: block; color: var(--color-muted); font-weight: normal; }
code { overflow-wrap: anywhere; font-size: 12px; }
@media(max-width: 500px) { dl { display: block; } dt { margin-top: 10px; } }
</style>
