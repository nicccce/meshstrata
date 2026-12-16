<script setup lang="ts">
import { computed, ref, shallowRef, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Page, RouteWire } from '../../data/contracts'
import { createCursorPages } from '../../data/operations'
import { useB10Action } from './live'
import LiveFeedback from './LiveFeedback.vue'
const { t } = useI18n(), a = useB10Action(), pages = createCursorPages()
const data = shallowRef<Page<RouteWire>>(), pageNumber = ref(1), filter = ref('')
const label = (key: string) => t(`features.routes.live.${key}`)
const items = computed(() => data.value?.items.filter(route => route.name.toLowerCase().includes(filter.value.toLowerCase())) ?? [])
function load(direction = '') {
  if (direction === 'next' && data.value) pages.next(data.value)
  if (direction === 'previous') pages.previous()
  if (direction === 'refresh') pages.reset()
  pageNumber.value = pages.page
  void a.run(signal => a.service.read.routes({ limit: 25, cursor: pages.cursor },signal),value => { data.value = value })
}
onMounted(() => load())
</script>
<template>
  <div class="live-routes">
    <header class="page-heading">
      <h1>{{ label('routes') }}</h1>
      <RouterLink class="primary-link" :to="{name:'route-new'}">＋ {{ label('create') }}</RouterLink>
    </header>
    <section class="panel">
      <div class="actions">
        <input type="search" :placeholder="label('filterPage')" :aria-label="label('filterPage')" v-model.trim="filter" />
        <button :disabled="a.busy.value" @click="load('refresh')">{{ label('refresh') }}</button>
      </div>
      <LiveFeedback :busy="a.busy.value" :error="a.error.value" />
      <p v-if="data && !items.length">{{ label('empty') }}</p>
      <article v-for="route in items" :key="route.pin.id">
        <h2><RouterLink :to="{name:'route-detail',params:{routeId:route.pin.id}}">{{ route.name }}</RouterLink></h2>
        <span>{{ label('draft') }} · r{{ route.pin.revision }}</span>
        <span>{{ route.published ? label('published') + ' · r'+route.published.revision : label('unpublished') }}</span>
      </article>
      <nav v-if="pageNumber>1 || data?.next_cursor" class="actions">
        <button :disabled="a.busy.value || pageNumber===1" @click="load('previous')">{{ label('previous') }}</button>
        <span>{{ label('page') }} {{ pageNumber }}</span>
        <button :disabled="a.busy.value || !data?.next_cursor" @click="load('next')">{{ label('next') }}</button>
      </nav>
    </section>
  </div>
</template>
<style scoped>
.actions{margin:0 0 16px}
article{display:flex;align-items:center;flex-wrap:wrap;gap:16px;color:var(--color-muted);padding:18px 0;border-top:1px solid var(--color-border)}
h2{margin:0 auto 0 0;font-size:16px}
input{flex:1;min-width:140px;max-width:420px}
</style>
