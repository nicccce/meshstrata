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
<template><div class="live-routes"><header><h1>{{ label('routes') }}</h1><RouterLink :to="{name:'route-new'}">{{ label('create') }}</RouterLink></header><p>{{ label('fixedPath') }}</p><div class="actions"><label>{{ label('filterPage') }}<input v-model="filter" /></label><button :disabled="a.busy.value" @click="load('refresh')">{{ label('refresh') }}</button></div><LiveFeedback :busy="a.busy.value" :error="a.error.value" /><p v-if="data && !items.length">{{ label('empty') }}</p><article v-for="route in items" :key="route.pin.id" class="panel"><h2><RouterLink :to="{name:'route-detail',params:{routeId:route.pin.id}}">{{ route.name }}</RouterLink></h2><p>{{ label('draft') }}: r{{ route.pin.revision }} · {{ label('published') }}: {{ route.published ? `r${route.published.revision}` : label('unpublished') }}</p><p>{{ label('listNoHops') }}</p><code>{{ route.pin.id }}</code></article><nav class="actions"><button :disabled="a.busy.value || pageNumber === 1" @click="load('previous')">{{ label('previous') }}</button><span>{{ label('page') }} {{ pageNumber }}</span><button :disabled="a.busy.value || !data?.next_cursor" @click="load('next')">{{ label('next') }}</button></nav><p>{{ label('unavailableStats') }}</p></div></template>
<style scoped>.live-routes{display:grid;gap:16px;min-width:0}.actions{display:flex;gap:12px;flex-wrap:wrap;align-items:center}label{display:grid;gap:6px}button,input{min-height:44px;max-width:100%}code{overflow-wrap:anywhere}h2{font-size:18px}</style>
