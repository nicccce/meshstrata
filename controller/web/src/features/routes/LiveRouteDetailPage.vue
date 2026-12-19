<script setup lang="ts">
import { computed, shallowRef, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import type { ArchiveWire, EgressWire, Page, RouteVersionWire, RouteWire } from '../../data/contracts'
import { samePin, taskLocation } from '../../data/task-references'
import { createCursorPages } from '../../data/operations'
import { APIError } from '../../data/errors'
import { useB10Action, useB10Mutation } from './live'
import LiveFeedback from './LiveFeedback.vue'
import LiveTask from './LiveTask.vue'
import PageHeader from '../../components/PageHeader.vue'
import StatusBadge from '../../components/StatusBadge.vue'
import TrafficBadge from '../../components/TrafficBadge.vue'
import Icon from '../../components/Icon.vue'

const route = useRoute(), { t } = useI18n(), a = useB10Action(), mutation = useB10Mutation<ArchiveWire>(a)
const label = (key: string) => t(`features.routes.live.${key}`)
const id = computed(() => typeof route.params.routeId === 'string' ? route.params.routeId : '')
const detail = shallowRef<RouteWire>(), history = shallowRef<Page<RouteVersionWire>>(), refs = shallowRef<Page<string>>(), policy = shallowRef<EgressWire>()
const historyPages = createCursorPages(), refsPages = createCursorPages(), historyPage = ref(1), refsPage = ref(1), taskId = ref(''), confirmArchive = ref(false), archived = shallowRef<ArchiveWire>()

function refresh() {
  if (a.busy.value || mutation.unknown.value) return
  void a.run(signal => a.service.read.route(id.value, signal), value => {
    detail.value = value
    confirmArchive.value = false
    refs.value = undefined
  })
}

watch(id, () => {
  a.cancel()
  detail.value = undefined
  history.value = undefined
  refs.value = undefined
  policy.value = undefined
  taskId.value = ''
  archived.value = undefined
  historyPages.reset()
  refsPages.reset()
  refresh()
}, { immediate: true })

function loadHistory(direction = '') {
  if (direction === 'next' && history.value) historyPages.next(history.value)
  if (direction === 'previous') historyPages.previous()
  historyPage.value = historyPages.page
  void a.run(signal => a.service.read.routeHistory(id.value, { limit: 25, cursor: historyPages.cursor }, signal), value => { history.value = value })
}

function loadReferences(direction = '') {
  if (direction === 'next' && refs.value) refsPages.next(refs.value)
  if (direction === 'previous') refsPages.previous()
  if (!direction) refsPages.reset()
  refsPage.value = refsPages.page
  confirmArchive.value = false
  void a.run(signal => a.service.read.references('routes', id.value, { limit: 50, cursor: refsPages.cursor }, signal), value => { refs.value = value })
}

function loadPolicy() {
  const pin = detail.value?.egress
  if (!pin) return
  void a.run(async signal => {
    const value = await a.service.read.egressPolicy(pin.id, signal)
    if (!samePin(value.pin, pin)) throw new APIError({ code: 'POLICY_HEAD_DIFFERS_FROM_PIN' })
    return value
  }, value => { policy.value = value })
}

function archive() {
  if (!detail.value || !refs.value || refs.value.items.length || refs.value.next_cursor || refsPage.value !== 1 || !confirmArchive.value) return
  const pin = detail.value.pin
  void mutation.perform(() => a.service.archive('routes', pin), value => { archived.value = value; confirmArchive.value = false })
}

const locked = computed(() => a.busy.value || mutation.unknown.value || !!archived.value)
</script>
<template>
  <div class="detail">
    <PageHeader :title="detail?.name ?? label('detail')">
      <template #actions>
        <RouterLink :to="{ name: 'routes' }">← {{ label('routes') }}</RouterLink>
        <button type="button" :disabled="locked" @click="refresh"><Icon name="refresh" :size="15" /> {{ label('refresh') }}</button>
        <RouterLink v-if="detail && !archived && !mutation.unknown.value" class="primary-link" :to="{ name: 'route-edit', params: { routeId: id } }">{{ label('edit') }}</RouterLink>
      </template>
    </PageHeader>

    <LiveFeedback :busy="a.busy.value" :error="a.error.value" :unknown="mutation.unknown.value" @replay="mutation.replay" />

    <template v-if="detail">
      <section class="panel">
        <div class="summary-head">
          <div>
            <h2>{{ label('draftTopology') }}</h2>
            <p class="muted">{{ label('fixedPath') }}</p>
          </div>
          <div class="status-pills">
            <span class="revision-state">
              <StatusBadge status="draft" :label="`${label('draft')} · r${detail.pin.revision}`" />
              <TrafficBadge :udp="detail.business_udp" />
            </span>
            <span class="revision-state">
              <StatusBadge :status="detail.published ? 'published' : 'draft'" :label="detail.published ? `${label('published')} · r${detail.published.revision}` : label('unpublished')" />
              <TrafficBadge v-if="detail.published" :udp="detail.published_business_udp" />
            </span>
          </div>
        </div>

        <p v-if="!detail.hops?.length" class="muted">{{ label('listNoHops') }}</p>
        <div v-else class="hop-flow">
          <article v-for="(hop, index) in detail.hops" :key="index" class="hop-card">
            <div class="hop-head">
              <h3>{{ t('features.routes.live.hop', { index: index + 1 }) }} · {{ hop.node_id }}</h3>
              <RouterLink :to="{ name: 'node-detail', params: { nodeId: hop.node_id } }">{{ t('features.node-detail.NodeDetailPage.title') }} →</RouterLink>
            </div>
            <p>{{ t('features.routes.protocols.' + hop.endpoint.protocol) }} · {{ hop.endpoint.host }} · {{ hop.endpoint.port || label('autoPort') }} (IP {{ hop.dial_ip }})</p>
            <p v-if="hop.endpoint.protocol !== 'vless' && hop.endpoint.server_name" class="muted">{{ label('tlsName') }} · {{ hop.endpoint.server_name }}</p>
            <p v-if="hop.endpoint.protocol === 'vless'" class="muted">SNI: {{ hop.endpoint.server_name }} · Short ID: {{ hop.endpoint.short_id }}</p>
          </article>
        </div>

        <details class="advanced-box">
          <summary>{{ label('diagnostics') }}</summary>
          <p class="pin">{{ label('draft') }} · {{ detail.pin.id }} · r{{ detail.pin.revision }} · {{ detail.pin.digest }}</p>
          <p v-if="detail.published" class="pin">{{ label('published') }} · {{ detail.published.id }} · r{{ detail.published.revision }} · {{ detail.published.digest }}</p>
          <div v-for="(hop, index) in detail.hops" :key="index" class="pin-group">
            <p class="pin">#{{ index + 1 }} {{ label('socketPin') }}: {{ hop.node_config.id }} · r{{ hop.node_config.revision }} · {{ hop.node_config.digest }}</p>
            <p class="pin">#{{ index + 1 }} DNS: {{ hop.dns.id }} · r{{ hop.dns.revision }} · {{ hop.dns.digest }}</p>
            <p v-if="hop.endpoint.protocol === 'vless'" class="pin">{{ label('publicKey') }}: {{ hop.endpoint.reality_public_key }}</p>
          </div>
        </details>
      </section>

      <section class="panel">
        <h2>{{ label('egress') }}</h2>
        <p class="muted">{{ label('nodeDefault') }} · {{ label(String(detail.egress_is_default)) }}</p>
        <div class="actions">
          <button type="button" :disabled="locked" @click="loadPolicy">{{ label('loadPolicy') }}</button>
        </div>
        <div v-if="policy" class="policy-box">
          <p><strong>{{ policy.name }}</strong> · {{ policy.node_id }}</p>
          <p v-for="(rule, index) in policy.rules" :key="index" class="muted">{{ rule.destination }} → {{ rule.target?.id ?? 'REJECT' }}</p>
        </div>
        <details class="advanced-box">
          <summary>{{ label('diagnostics') }}</summary>
          <p class="pin">{{ detail.egress.id }} · r{{ detail.egress.revision }} · {{ detail.egress.digest }}</p>
          <p v-if="policy?.dns" class="pin">DNS: {{ policy.dns.id }} · r{{ policy.dns.revision }} · {{ policy.dns.digest }}</p>
        </details>
      </section>

      <section class="panel">
        <div class="summary-head">
          <h2>{{ label('history') }}</h2>
          <button type="button" :disabled="locked" @click="loadHistory()">{{ label('loadHistory') }}</button>
        </div>
        <p class="muted">{{ label('taskWarning') }}</p>
        <template v-if="history">
          <p v-if="!history.items.length" class="muted">{{ label('empty') }}</p>
          <article v-for="version in history.items" :key="version.draft.revision" class="version-row">
            <div>
              <strong>r{{ version.draft.revision }}</strong>
              <StatusBadge :status="version.state" />
              <span class="muted">{{ version.published ? `${label('published')} r${version.published.revision}` : label('unpublished') }}</span>
            </div>
            <div v-if="version.task_id" class="actions">
              <RouterLink :to="taskLocation(version.task_id)">{{ label('trackTask') }} →</RouterLink>
              <button type="button" :disabled="a.busy.value" @click="taskId = version.task_id!; a.context.references.remember(taskId, { kind: 'route', id })">{{ label('follow') }}</button>
            </div>
          </article>
          <nav class="actions pager">
            <button type="button" :disabled="locked || historyPage === 1" @click="loadHistory('previous')">{{ label('previous') }}</button>
            <span class="muted">{{ label('page') }} {{ historyPage }}</span>
            <button type="button" :disabled="locked || !history.next_cursor" @click="loadHistory('next')">{{ label('next') }}</button>
          </nav>
        </template>
      </section>

      <LiveTask v-if="taskId" :task-id="taskId" :route-id="id" @refreshed="refresh" />

      <details class="panel advanced-box">
        <summary>{{ label('archive') }}</summary>
        <p class="muted">{{ label('cleanupUnknown') }}</p>
        <div class="actions">
          <button type="button" :disabled="locked" @click="loadReferences()">{{ label('references') }}</button>
        </div>
        <template v-if="refs">
          <p class="muted">{{ label('page') }} {{ refsPage }}</p>
          <p v-for="reference in refs.items" :key="reference" class="pin">{{ reference }}</p>
          <div v-if="refs.items.length || refs.next_cursor || refsPage > 1" class="actions">
            <button type="button" :disabled="locked || refsPage === 1" @click="loadReferences('previous')">{{ label('previous') }}</button>
            <button type="button" :disabled="locked || !refs.next_cursor" @click="loadReferences('next')">{{ label('next') }}</button>
          </div>
          <p v-if="refs.items.length || refs.next_cursor || refsPage !== 1" class="field-error">{{ label('referenceBlocked') }}</p>
          <div v-else class="archive-confirm">
            <label class="inline-check"><input v-model="confirmArchive" type="checkbox" :disabled="locked" /> {{ label('archiveConfirm') }}</label>
            <button type="button" class="danger-btn" :disabled="locked || !confirmArchive" @click="archive">{{ label('archive') }}</button>
          </div>
        </template>
        <div v-if="archived" class="callout info" role="status">{{ label('accepted') }} · {{ label(archived.cleanup) }}</div>
      </details>
    </template>
  </div>
</template>
<style scoped>
.detail { display: grid; gap: 16px; min-width: 0; max-width: 1080px; margin: 0 auto; }
.panel { min-width: 0; margin-bottom: 0; }
.summary-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: wrap; }
.summary-head h2 { margin: 0 0 4px; }
.status-pills { display: flex; gap: 8px; flex-wrap: wrap; }
.revision-state { display: inline-flex; align-items: center; gap: 5px; }
.hop-flow { display: grid; gap: 12px; margin-top: 14px; }
.hop-card { padding: 14px 16px; border: 1px solid var(--color-border); border-radius: var(--radius-md); background: var(--color-surface-subtle); }
.hop-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 6px; }
.hop-head h3 { margin: 0; font-size: 15px; }
.hop-card p { margin: 4px 0; overflow-wrap: anywhere; }
.policy-box { margin-top: 12px; padding: 12px; border-radius: var(--radius-sm); background: var(--color-surface-subtle); border: 1px solid var(--color-border); }
.version-row { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; padding: 12px 0; border-top: 1px solid var(--color-border); }
.version-row > div:first-child { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.pin { overflow-wrap: anywhere; font-family: ui-monospace, monospace; font-size: 12px; }
.pin-group { margin-top: 8px; padding-top: 8px; border-top: 1px dashed var(--color-border); }
.inline-check { display: inline-flex; align-items: center; gap: 8px; margin-bottom: 10px; cursor: pointer; }
.archive-confirm { display: grid; gap: 10px; margin-top: 12px; justify-items: start; }
.pager { margin-top: 12px; }
button { min-height: 40px; }
</style>
