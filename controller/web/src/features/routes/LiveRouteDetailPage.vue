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
const route = useRoute(), { t } = useI18n(), a = useB10Action(), mutation = useB10Mutation<ArchiveWire>(a)
const label = (key: string) => t(`features.routes.live.${key}`)
const id = computed(() => typeof route.params.routeId === 'string' ? route.params.routeId : '')
const detail = shallowRef<RouteWire>(), history = shallowRef<Page<RouteVersionWire>>(), refs = shallowRef<Page<string>>(), policy = shallowRef<EgressWire>()
const historyPages = createCursorPages(), refsPages = createCursorPages(), historyPage = ref(1), refsPage = ref(1), taskId = ref(''), confirmArchive = ref(false), archived = shallowRef<ArchiveWire>()
function refresh() { if (a.busy.value || mutation.unknown.value) return; void a.run(signal => a.service.read.route(id.value,signal),value => { detail.value = value; confirmArchive.value = false; refs.value = undefined }) }
watch(id,() => { a.cancel(); detail.value = undefined; history.value = undefined; refs.value = undefined; policy.value = undefined; taskId.value = ''; archived.value = undefined; historyPages.reset(); refsPages.reset(); refresh() },{ immediate: true })
function loadHistory(direction = '') {
  if (direction === 'next' && history.value) historyPages.next(history.value)
  if (direction === 'previous') historyPages.previous()
  historyPage.value = historyPages.page
  void a.run(signal => a.service.read.routeHistory(id.value,{ limit: 25, cursor: historyPages.cursor },signal),value => { history.value = value })
}
function loadReferences(direction = '') {
  if (direction === 'next' && refs.value) refsPages.next(refs.value)
  if (direction === 'previous') refsPages.previous()
  if (!direction) refsPages.reset()
  refsPage.value = refsPages.page; confirmArchive.value = false
  void a.run(signal => a.service.read.references('routes',id.value,{ limit: 50, cursor: refsPages.cursor },signal),value => { refs.value = value })
}
function loadPolicy() {
  const pin = detail.value?.egress; if (!pin) return
  void a.run(async signal => { const value = await a.service.read.egressPolicy(pin.id,signal); if (!samePin(value.pin,pin)) throw new APIError({ code: 'POLICY_HEAD_DIFFERS_FROM_PIN' }); return value },value => { policy.value = value })
}
function archive() {
  if (!detail.value || !refs.value || refs.value.items.length || refs.value.next_cursor || refsPage.value !== 1 || !confirmArchive.value) return
  const pin = detail.value.pin
  void mutation.perform(() => a.service.archive('routes',pin),value => { archived.value = value; confirmArchive.value = false })
}
const locked = computed(() => a.busy.value || mutation.unknown.value || !!archived.value)
</script>
<template><div class="detail"><RouterLink :to="{name:'routes'}">← {{ label('routes') }}</RouterLink><h1>{{ detail?.name ?? label('detail') }}</h1><LiveFeedback :busy="a.busy.value" :error="a.error.value" :unknown="mutation.unknown.value" @replay="mutation.replay" /><div class="actions"><button :disabled="locked" @click="refresh">{{ label('refresh') }}</button><RouterLink v-if="detail && !archived && !mutation.unknown.value" :to="{name:'route-edit',params:{routeId:id}}">{{ label('edit') }}</RouterLink></div><p>{{ label('taskWarning') }}</p><template v-if="detail"><section class="panel"><h2>{{ label('draft') }}</h2><p class="pin">{{ detail.pin.id }} · r{{ detail.pin.revision }} · {{ detail.pin.digest }}</p><h2>{{ label('published') }}</h2><p v-if="detail.published" class="pin">{{ detail.published.id }} · r{{ detail.published.revision }} · {{ detail.published.digest }}</p><p v-else>{{ label('unpublished') }}</p><p>{{ label('draftTopology') }}</p><p>{{ label('fixedPath') }}</p><p v-if="!detail.hops">{{ label('listNoHops') }}</p><article v-for="(hop,index) in detail.hops" :key="index"><h3>{{ label('hop') }} {{ index + 1 }} · {{ hop.node_id }}</h3><p>{{ hop.endpoint.protocol }} · {{ hop.endpoint.host }}:{{ hop.endpoint.port }} · {{ hop.dial_ip }}</p><p v-if="hop.endpoint.protocol === 'vless'">REALITY · XTLS Vision · {{ hop.endpoint.server_name }} · {{ hop.endpoint.reality_public_key }} · {{ hop.endpoint.short_id }}</p><p class="pin">{{ label('socketPin') }}: {{ hop.node_config.id }} · r{{ hop.node_config.revision }} · {{ hop.node_config.digest }}</p><p class="pin">DNS: {{ hop.dns.id }} · r{{ hop.dns.revision }} · {{ hop.dns.digest }}</p></article></section><section class="panel"><h2>{{ label('egress') }}</h2><p class="pin">{{ detail.egress.id }} · r{{ detail.egress.revision }} · {{ detail.egress.digest }}</p><p>{{ label('nodeDefault') }}: {{ label(String(detail.egress_is_default)) }} · UDP: {{ label(String(detail.business_udp)) }}</p><button :disabled="locked" @click="loadPolicy">{{ label('loadPolicy') }}</button><template v-if="policy"><p>{{ policy.name }} · {{ policy.node_id }}</p><p v-for="(rule,index) in policy.rules" :key="index">{{ rule.destination }} → {{ rule.target?.id ?? 'REJECT' }}</p><p class="pin">DNS: {{ policy.dns?.id }} · r{{ policy.dns?.revision }} · {{ policy.dns?.digest }}</p></template></section><section class="panel"><h2>{{ label('history') }}</h2><button :disabled="locked" @click="loadHistory()">{{ label('loadHistory') }}</button><template v-if="history"><p v-if="!history.items.length">{{ label('empty') }}</p><article v-for="version in history.items" :key="version.draft.revision"><p>r{{ version.draft.revision }} · {{ label('state') }}: {{ version.state }} · {{ label('published') }}: {{ version.published ? `r${version.published.revision}` : label('unpublished') }}</p><p class="pin">{{ version.draft.digest }}</p><template v-if="version.task_id"><RouterLink :to="taskLocation(version.task_id)">{{ version.task_id }}</RouterLink><button :disabled="a.busy.value" @click="taskId = version.task_id!; a.context.references.remember(taskId,{kind:'route',id})">{{ label('trackTask') }}</button></template></article><nav class="actions"><button :disabled="locked || historyPage === 1" @click="loadHistory('previous')">{{ label('previous') }}</button><span>{{ label('page') }} {{ historyPage }}</span><button :disabled="locked || !history.next_cursor" @click="loadHistory('next')">{{ label('next') }}</button></nav></template></section><section class="panel"><h2>{{ label('archive') }}</h2><p>{{ label('archiveConfirm') }}</p><button :disabled="locked" @click="loadReferences()">{{ label('references') }}</button><template v-if="refs"><p>{{ label('page') }} {{ refsPage }}</p><p v-for="reference in refs.items" :key="reference" class="pin">{{ reference }}</p><div class="actions"><button :disabled="locked || refsPage === 1" @click="loadReferences('previous')">{{ label('previous') }}</button><button :disabled="locked || !refs.next_cursor" @click="loadReferences('next')">{{ label('next') }}</button></div><p v-if="refs.items.length || refs.next_cursor || refsPage !== 1">{{ label('referenceBlocked') }}</p><template v-else><label><input v-model="confirmArchive" type="checkbox" :disabled="locked" />{{ label('archiveConfirm') }}</label><button :disabled="locked || !confirmArchive" @click="archive">{{ label('archive') }}</button></template></template><p v-if="archived" role="status">{{ label('accepted') }} · {{ label(archived.cleanup) }}</p><p>{{ label('cleanupUnknown') }}</p></section><LiveTask v-if="taskId" :task-id="taskId" :route-id="id" @refreshed="refresh" /><section class="panel"><h2>{{ label('measurement') }}</h2><p>{{ label('unavailableStats') }}</p></section></template></div></template>
<style scoped>.detail{display:grid;gap:16px;min-width:0}.panel{min-width:0}.pin{overflow-wrap:anywhere;font-family:monospace}.actions{display:flex;gap:10px;align-items:center;flex-wrap:wrap}button,input{min-height:44px;max-width:100%}button{white-space:normal}article{border-top:1px solid #ddd;margin-top:12px}h2{font-size:18px}h3{font-size:16px}p{overflow-wrap:anywhere}</style>
