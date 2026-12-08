<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import type { SubscriptionWire } from '../../data/contracts'
import { createSubscriptionUsage, newUsageRequestID, type SubscriptionUsage } from '../../data/subscription-usage'
import { boundedResourceQuery } from '../../data/resource-query'
import { useB10Action } from '../routes/live'
import type { UsageDisplay } from './usage-view'
import UsageSnapshot from './UsageSnapshot.vue'
const props = defineProps<{ subscription: SubscriptionWire }>()
const a = useB10Action(), { t } = useI18n()
const l = (key: string) => t(`features.subscriptions.usageLive.${key}`)
const service = createSubscriptionUsage({
  api: a.context.api!, read: a.context.read!, session: a.context.session!,
  get capabilities() { return a.context.capabilities },
})
const result = shallowRef<SubscriptionUsage>(), notice = ref(''), active = ref('')
let generation = 0
const unavailable = { connections: null, uploaded: null, downloaded: null, total: null }
const display = computed<UsageDisplay | undefined>(() => {
  const value = result.value
  if (!value) return
  const metrics = (row: SubscriptionUsage['totals']) => row ? {
    connections: row.active_connections, uploaded: row.active_uploaded_bytes,
    downloaded: row.active_downloaded_bytes, total: row.active_total_bytes,
  } : unavailable
  return {
    subscriptionId: value.subscription_id, subscriptionRevision: value.subscription_revision,
    queryId: value.request_id, requestedAt: value.started_at, finishedAt: value.finished_at,
    state: value.state, complete: value.coverage === 'complete',
    covered: value.entries.filter(entry => entry.state === 'available').length,
    requested: props.subscription.entries.length,
    entries: value.entries.map(entry => ({
      ...metrics(entry), entryId: entry.entry_id, identityId: entry.identity_id,
      generation: entry.generation, routeId: entry.route.id, routeRevision: entry.route.revision,
      nodeId: entry.node_id, state: entry.state, reason: entry.reason || '',
      startedAt: entry.sample_started_at, finishedAt: entry.sample_finished_at,
    })),
    totals: metrics(value.totals),
  }
})
const errorLabel = computed(() => {
  const error = a.error.value
  if (error?.status === 404 || error?.status === 501) return l('apiUnavailable')
  if (error?.problem.code === 'USAGE_BUSY') return l('busy')
  if (error?.problem.code === 'USAGE_QUERY_STALE') return l('stale')
  if (error?.problem.code === 'STATUS_QUERY_TIMEOUT') return l('timeout')
  if (error?.problem.code === 'USAGE_RATE_LIMIT') return l('rateLimited')
  if (error?.problem.code === 'USAGE_CAPACITY') return l('capacity')
  return l('failed')
})
async function query() {
  if (a.busy.value) return
  const epoch = ++generation, subscription = props.subscription, id = newUsageRequestID()
  active.value = id
  notice.value = ''
  await a.run(signal => boundedResourceQuery(s => service.query(subscription, id, s), signal, 15000), value => {
    if (epoch !== generation || active.value !== id || props.subscription.id !== subscription.id ||
        props.subscription.revision !== subscription.revision || props.subscription.desired_revision !== subscription.desired_revision) return
    result.value = value
  })
  if (epoch === generation) active.value = ''
}
function cancel() {
  generation++
  active.value = ''
  a.cancel()
  notice.value = l('cancelled')
}
watch(() => [props.subscription.id, props.subscription.revision, props.subscription.desired_revision], (_next, old) => {
  generation++
  active.value = ''
  a.cancel()
  result.value = undefined
  notice.value = old ? l('changed') : ''
})
onBeforeUnmount(() => { generation++; a.cancel() })
</script>
<template>
  <section class="card usage-panel" :aria-label="l('title')">
    <h2>{{ l('title') }}</h2>
    <p>{{ l('help') }}</p>
    <div class="bar"><button :disabled="a.busy.value" @click="query">{{ l('query') }}</button><button v-if="a.busy.value" @click="cancel">{{ l('cancel') }}</button></div>
    <p v-if="a.busy.value" role="status">{{ l('inProgress') }}</p>
    <p v-if="notice" role="status">{{ notice }}</p>
    <p v-if="a.error.value" role="alert">{{ errorLabel }} <strong>{{ a.error.value.status || '' }} {{ a.error.value.problem.code }}</strong><span v-if="a.error.value.retryAfterMs"> · {{ l('retryAfter') }} {{ a.error.value.retryAfterMs / 1000 }} s</span></p>
    <h3 v-if="display && (a.busy.value || a.error.value || notice)">{{ l('previous') }}</h3>
    <UsageSnapshot v-if="display" :value="display" />
    <p v-else>{{ l('notQueried') }}</p>
    <section :aria-label="l('historyTitle')" class="history">
      <h3>{{ l('historyTitle') }}</h3><p>{{ l('historyUnavailable') }}</p>
      <dl><dt>{{ l('historyUploaded') }}</dt><dd>{{ l('unavailable') }}</dd><dt>{{ l('historyDownloaded') }}</dt><dd>{{ l('unavailable') }}</dd><dt>{{ l('historyConnections') }}</dt><dd>{{ l('unavailable') }}</dd></dl>
    </section>
  </section>
</template>
<style scoped>.usage-panel { min-width: 0; } p { line-height: 1.7; overflow-wrap: anywhere; } .history { margin-top: 24px; border-top: 1px solid var(--color-border); }</style>
