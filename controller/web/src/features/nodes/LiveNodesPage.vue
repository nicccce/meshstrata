<script setup lang="ts">
import { ref, shallowRef, onMounted } from 'vue'
import { RouterLink } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { pageLocation, entityLocation } from '../../app/router'
import { createCursorPages } from '../../data/operations'
import type { Page, NodeSummary } from '../../data/contracts'
import { useB10Action } from '../routes/live'
import LiveFeedback from '../routes/LiveFeedback.vue'
import LiveLocationBatch from './LiveLocationBatch.vue'
import Icon from '../../components/Icon.vue'
import StatusBadge from '../../components/StatusBadge.vue'
import PageHeader from '../../components/PageHeader.vue'
const a = useB10Action(), { t } = useI18n(), rows = shallowRef<Page<NodeSummary>>(), pages = createCursorPages(), number = ref(1)
const l = (key: string) => t(`features.nodes.live.${key}`)
function load(direction = '') {
  if (direction === 'next' && rows.value) pages.next(rows.value)
  if (direction === 'previous') pages.previous()
  number.value = pages.page
  void a.run(signal => a.context.read!.nodes({ limit: 25, cursor: pages.cursor },signal),v => { rows.value = v })
}
onMounted(load)
</script>
<template>
<div>
<PageHeader :title="t('features.nodes.NodesPage.title')">
<template #actions>
<RouterLink class="primary-link" :to="pageLocation('node-new')"><Icon name="plus" />{{ l('add') }}</RouterLink>
</template>
</PageHeader>
<LiveFeedback :busy="a.busy.value" :error="a.error.value" />
<section class="panel">
<div class="actions">
<button :disabled="a.busy.value" @click="load()">{{ l('refresh') }}</button>
<template v-if="number > 1 || rows?.next_cursor"><button :disabled="a.busy.value || number === 1" @click="load('previous')">{{ l('previous') }}</button>
<span>{{ l('page') }} {{ number }}</span>
<button :disabled="a.busy.value || !rows?.next_cursor" @click="load('next')">{{ l('next') }}</button></template>
</div>
<p v-if="rows && !rows.items.length">{{ l('empty') }}</p>
<div class="table-scroll">
<table v-if="rows?.items.length">
<thead>
<tr>
<th>{{ l('name') }}</th>
<th>{{ l('address') }}</th>
<th>{{ l('connection') }}</th>
<th>{{ l('revision') }}</th>
</tr>
</thead>
<tbody>
<tr v-for="node in rows?.items" :key="node.id">
<td>
<RouterLink :to="entityLocation('node',node.id)">{{ node.name }}</RouterLink>
<small>{{ node.id }}</small>
</td>
<td>{{ node.address || '—' }}<small>{{ node.controlAddress }}</small>
</td>
<td>{{ t(`features.nodes.mode.${node.mode}`) }}<small><StatusBadge :status="node.control" /></small>
</td>
<td>r{{ node.revision }}<small>{{ node.updatedAt }}</small>
</td>
</tr>
</tbody>
</table>
</div>
</section>
<details v-if="rows?.items.length" class="panel">
  <summary>{{ t('features.nodes.automatic.batch') }}</summary>
  <LiveLocationBatch :ids="rows.items.map(n=>n.id)" />
</details>
</div>
</template>
<style scoped>.actions{margin:0 0 18px;display:flex;flex-wrap:wrap;gap:12px;align-items:center}button{min-height:44px}table{width:100%;min-width:640px;text-align:left;border-collapse:collapse}th,td{padding:14px;border-bottom:1px solid var(--color-border)}small{display:block;overflow-wrap:anywhere;color:var(--color-muted);margin-top:6px}</style>
