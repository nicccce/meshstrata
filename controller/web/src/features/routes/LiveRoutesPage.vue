<script setup lang="ts">
import { computed, ref, shallowRef, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Page, RouteWire } from '../../data/contracts'
import { createCursorPages } from '../../data/operations'
import { useB10Action } from './live'
import LiveFeedback from './LiveFeedback.vue'
import PageHeader from '../../components/PageHeader.vue'
import StatusBadge from '../../components/StatusBadge.vue'
import TrafficBadge from '../../components/TrafficBadge.vue'
import EmptyState from '../../components/EmptyState.vue'
import Icon from '../../components/Icon.vue'

const { t } = useI18n(), a = useB10Action(), pages = createCursorPages()
const data = shallowRef<Page<RouteWire>>(), pageNumber = ref(1), filter = ref(''), udpOnly = ref(false)
const label = (key: string) => t(`features.routes.live.${key}`)
const items = computed(() =>
  data.value?.items.filter(route => route.name.toLowerCase().includes(filter.value.trim().toLowerCase()) &&
    (!udpOnly.value || (route.published && route.published_business_udp === true))) ?? []
)

function load(direction = '') {
  if (direction === 'next' && data.value) pages.next(data.value)
  if (direction === 'previous') pages.previous()
  if (direction === 'refresh') pages.reset()
  pageNumber.value = pages.page
  void a.run(signal => a.service.read.routes({ limit: 25, cursor: pages.cursor }, signal), value => { data.value = value })
}
onMounted(() => load())
</script>
<template>
  <div class="live-routes">
    <PageHeader :title="label('routes')">
      <template #actions>
        <RouterLink class="primary-link" :to="{ name: 'route-new' }"><Icon name="plus" :size="16" /> {{ label('create') }}</RouterLink>
      </template>
    </PageHeader>
    <LiveFeedback :busy="a.busy.value" :error="a.error.value" />
    <section class="panel">
      <div class="toolbar">
        <input type="search" :placeholder="label('filterPage')" :aria-label="label('filterPage')" v-model.trim="filter" />
        <label class="udp-filter"><input type="checkbox" v-model="udpOnly" /> {{ label('filterUDP') }}</label>
        <button type="button" :disabled="a.busy.value" @click="load('refresh')"><Icon name="refresh" :size="15" /> {{ label('refresh') }}</button>
      </div>
      <EmptyState v-if="data && !data.items.length" icon="routes" :title="label('empty')" :body="label('emptyBody')">
        <RouterLink class="primary-link" :to="{ name: 'route-new' }"><Icon name="plus" :size="16" /> {{ label('create') }}</RouterLink>
      </EmptyState>
      <p v-else-if="data && !items.length" class="muted">{{ label('noMatches') }}
        <button type="button" class="text-button" @click="filter = ''; udpOnly = false">{{ label('resetFilters') }}</button>
      </p>
      <div v-else class="route-list">
        <article v-for="route in items" :key="route.pin.id" class="route-row">
          <div class="route-main">
            <h2><RouterLink :to="{ name: 'route-detail', params: { routeId: route.pin.id } }">{{ route.name }}</RouterLink></h2>
            <span class="muted">{{ label('draft') }} · r{{ route.pin.revision }}</span>
            <span v-if="route.published && route.published_business_udp !== undefined && route.business_udp !== route.published_business_udp" class="draft-diff">{{ label(route.business_udp ? 'draftOn' : 'draftOff') }}</span>
          </div>
          <div class="route-badges">
            <TrafficBadge :udp="route.published ? route.published_business_udp : route.business_udp" />
            <StatusBadge :status="route.published ? 'published' : 'draft'" :label="route.published ? `${label('published')} · r${route.published.revision}` : label('unpublished')" />
            <RouterLink class="row-action" :to="{ name: 'route-edit', params: { routeId: route.pin.id } }">{{ label('edit') }}</RouterLink>
          </div>
        </article>
      </div>
      <nav v-if="pageNumber > 1 || data?.next_cursor" class="actions pager">
        <button type="button" :disabled="a.busy.value || pageNumber === 1" @click="load('previous')">{{ label('previous') }}</button>
        <span class="muted">{{ label('page') }} {{ pageNumber }}</span>
        <button type="button" :disabled="a.busy.value || !data?.next_cursor" @click="load('next')">{{ label('next') }}</button>
      </nav>
    </section>
  </div>
</template>
<style scoped>
.toolbar { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; margin-bottom: 16px; }
.toolbar input[type=search] { flex: 1; min-width: min(180px, 100%); max-width: 360px; }
.udp-filter { margin: 0; cursor: pointer; }
.draft-diff { color: var(--color-warning); font-size: 12px; }
.toolbar button { min-height: 40px; }
.route-list { display: grid; }
.route-row { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px 18px; padding: 16px 0; border-top: 1px solid var(--color-border); }
.route-main { display: flex; align-items: baseline; flex-wrap: wrap; gap: 10px; min-width: 0; }
.route-main h2 { margin: 0; font-size: 16px; }
.route-badges { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }
.row-action { padding: 6px 12px; border-radius: 9px; background: var(--tint); color: var(--color-primary); font-size: 13px; font-weight: 550; }
.row-action:hover { background: var(--tint-strong); }
.pager { margin-top: 16px; }
</style>
