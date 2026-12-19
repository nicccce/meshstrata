<script setup lang="ts">
import { computed, onMounted, ref, shallowRef } from 'vue'
import { RouterLink } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { pageLocation, entityLocation } from '../../app/router'
import { createCursorPages } from '../../data/operations'
import type { Page, NodeSummary } from '../../data/contracts'
import { useFormat } from '../../composables/useFormat'
import { useB10Action } from '../routes/live'
import LiveFeedback from '../routes/LiveFeedback.vue'
import LiveLocationBatch from './LiveLocationBatch.vue'
import QuotaMeter from './QuotaMeter.vue'
import { useTrafficQuotas } from './useTrafficQuotas'
import Icon from '../../components/Icon.vue'
import StatusBadge from '../../components/StatusBadge.vue'
import PageHeader from '../../components/PageHeader.vue'
import EmptyState from '../../components/EmptyState.vue'

const a = useB10Action()
const { t } = useI18n()
const { date } = useFormat()
const rows = shallowRef<Page<NodeSummary>>()
const hasQuotas = computed(() => a.context.capabilities.preparation)
const { rows: quotas, error: quotaError } = useTrafficQuotas(() => hasQuotas.value ? rows.value?.items.map(n => n.id) ?? [] : [])
const pages = createCursorPages()
const number = ref(1)
const search = ref('')
const statusFilter = ref<'all' | 'online' | 'offline'>('all')
const l = (key: string) => t(`features.nodes.live.${key}`)

const nameMap = computed(() => Object.fromEntries((rows.value?.items ?? []).map(n => [n.id, n.name])))

const filteredNodes = computed(() => {
  const items = rows.value?.items ?? []
  const q = search.value.trim().toLowerCase()
  return items.filter(n => {
    if (statusFilter.value === 'online' && n.control !== 'online') return false
    if (statusFilter.value === 'offline' && n.control === 'online') return false
    if (!q) return true
    return n.name.toLowerCase().includes(q)
      || (n.address || '').toLowerCase().includes(q)
      || (n.controlAddress || '').toLowerCase().includes(q)
  })
})

function load(direction = '') {
  if (direction === 'next' && rows.value) pages.next(rows.value)
  if (direction === 'previous') pages.previous()
  number.value = pages.page
  void a.run(signal => a.context.read!.nodes({ limit: 25, cursor: pages.cursor }, signal), v => { rows.value = v })
}
onMounted(() => load())
</script>
<template>
  <div>
    <PageHeader :title="t('features.nodes.NodesPage.title')">
      <template #actions>
        <RouterLink class="primary-link" :to="pageLocation('node-new')"><Icon name="plus" :size="16" /> {{ l('add') }}</RouterLink>
      </template>
    </PageHeader>
    <LiveFeedback :busy="a.busy.value" :error="a.error.value" />
    <section class="panel">
      <div class="toolbar">
        <div class="filters">
          <input v-model="search" type="search" class="search-input" :placeholder="l('searchPlaceholder')" :aria-label="l('searchPlaceholder')" />
          <div class="tabs-bar" role="group">
            <button type="button" :class="{ active: statusFilter === 'all' }" @click="statusFilter = 'all'">{{ l('filterAll') }}</button>
            <button type="button" :class="{ active: statusFilter === 'online' }" @click="statusFilter = 'online'">{{ l('filterOnline') }}</button>
            <button type="button" :class="{ active: statusFilter === 'offline' }" @click="statusFilter = 'offline'">{{ l('filterOffline') }}</button>
          </div>
        </div>
        <div class="actions">
          <button type="button" :disabled="a.busy.value" @click="load()"><Icon name="refresh" :size="15" /> {{ l('refresh') }}</button>
          <template v-if="number > 1 || rows?.next_cursor">
            <button type="button" :disabled="a.busy.value || number === 1" @click="load('previous')">{{ l('previous') }}</button>
            <span class="muted">{{ l('page') }} {{ number }}</span>
            <button type="button" :disabled="a.busy.value || !rows?.next_cursor" @click="load('next')">{{ l('next') }}</button>
          </template>
        </div>
      </div>

      <p v-if="quotaError" class="callout warning" role="alert">{{ t('features.nodes.quota.failed') }} · {{ quotaError.problem.code }}</p>
      <EmptyState v-if="rows && !rows.items.length" icon="nodes" :title="l('empty')" :body="l('emptyBody')">
        <RouterLink class="primary-link" :to="pageLocation('node-new')"><Icon name="plus" :size="16" /> {{ l('add') }}</RouterLink>
      </EmptyState>
      <p v-else-if="rows && !filteredNodes.length" class="muted">{{ l('empty') }}</p>
      <div v-else-if="filteredNodes.length" class="table-scroll">
        <table>
          <thead>
            <tr>
              <th>{{ l('name') }}</th>
              <th>{{ l('address') }}</th>
              <th>{{ l('connection') }}</th>
              <th v-if="hasQuotas">{{ t('features.nodes.quota.title') }}</th>
              <th>{{ l('revision') }}</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="node in filteredNodes" :key="node.id">
              <td>
                <RouterLink class="node-link" :to="entityLocation('node', node.id)">{{ node.name }}</RouterLink>
              </td>
              <td>
                <span>{{ node.address || '—' }}</span>
                <small v-if="node.controlAddress && node.controlAddress !== node.address">{{ node.controlAddress }}</small>
              </td>
              <td>
                <div class="conn-cell">
                  <StatusBadge :status="node.control" />
                  <small>{{ t(`features.nodes.mode.${node.mode}`) }}</small>
                </div>
              </td>
              <td v-if="hasQuotas">
                <QuotaMeter v-if="quotas[node.id]" :quota="quotas[node.id]" />
                <span v-else class="muted">—</span>
              </td>
              <td>
                <span>r{{ node.revision }}</span>
                <small>{{ date(node.updatedAt) }}</small>
              </td>
              <td class="row-cta">
                <RouterLink class="row-action" :to="entityLocation('node', node.id)">
                  {{ node.control === 'online' ? l('manageNode') : l('continueSetup') }}
                  <Icon name="arrow" :size="14" />
                </RouterLink>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <details v-if="rows?.items.length" class="panel advanced-box">
      <summary>{{ t('features.nodes.automatic.batch') }}</summary>
      <LiveLocationBatch :ids="rows.items.map(n => n.id)" :names="nameMap" />
    </details>
  </div>
</template>
<style scoped>
.toolbar { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 18px; }
.filters, .actions { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
.search-input { width: min(240px, 100%); }
.actions button { min-height: 40px; }
table { width: 100%; min-width: 640px; text-align: left; border-collapse: collapse; }
th, td { padding: 14px 12px; border-bottom: 1px solid var(--color-border); vertical-align: middle; }
th { font-size: 13px; color: var(--color-muted); font-weight: 550; }
.node-link { font-weight: 600; color: var(--color-text); }
.node-link:hover { color: var(--color-primary); }
.conn-cell { display: grid; gap: 4px; justify-items: start; }
small { display: block; overflow-wrap: anywhere; color: var(--color-muted); margin-top: 3px; font-size: 12px; }
.row-cta { text-align: right; white-space: nowrap; }
.row-action { display: inline-flex; align-items: center; gap: 4px; padding: 6px 12px; border-radius: 9px; background: var(--tint); color: var(--color-primary); font-size: 13px; font-weight: 550; }
.row-action:hover { background: var(--tint-strong); }
</style>
