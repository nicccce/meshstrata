<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { createLogPolicy, decodeLogPolicy, validDebugDuration, type LogPolicy, type LogSettings, type NodeLogPolicy } from '../../data/log-policy'
import type { NodeSummary, Page } from '../../data/contracts'
import { boundedResourceQuery } from '../../data/resource-query'
import { createCursorPages } from '../../data/operations'
import { useB10Action, useB10Mutation } from '../routes/live'
import LogPolicyFields from './LogPolicyFields.vue'
import LogPolicyReport from './LogPolicyReport.vue'
const a = useB10Action(), nodesAction = useB10Action(), nodeAction = useB10Action(), { t } = useI18n()
const l = (key: string) => t(`features.settings.logPolicy.${key}`)
const service = createLogPolicy({ api: a.context.api!, read: a.context.read!, session: a.context.session!, get capabilities() { return a.context.capabilities } })
const saved = shallowRef<LogSettings>(), form = reactive({ level: 'warn', fileBytes: 5242880, files: 4, totalBytes: 20971520, retentionSeconds: 604800 })
const inWrite = ref(false)
const duration = ref(600), debugApproved = ref(false), notice = ref(''), blocked = ref(false)
const writes = useB10Mutation<LogSettings>(a), selected = ref(''), nodeView = shallowRef<NodeLogPolicy>(), nodes = shallowRef<Page<NodeSummary>>()
const pages = createCursorPages(), pageNumber = ref(1), now = ref(Date.now())
let clock: ReturnType<typeof setInterval> | undefined
const toPolicy = (): LogPolicy => decodeLogPolicy({ level: form.level, file_bytes: form.fileBytes, files: form.files, total_bytes: form.totalBytes, retention_seconds: form.retentionSeconds })
const valid = computed(() => { try { return toPolicy() } catch { return undefined } })
const dirty = computed(() => !!saved.value && JSON.stringify({ level: form.level, file_bytes: form.fileBytes, files: form.files, total_bytes: form.totalBytes, retention_seconds: form.retentionSeconds }) !== JSON.stringify(saved.value.policy))
const locked = computed(() => a.busy.value || writes.unknown.value || blocked.value)
const expired = computed(() => saved.value?.debug_state === 'active' && !!saved.value.debug_until && Date.parse(saved.value.debug_until) <= now.value)
function populate(value: LogSettings) {
  saved.value = value
  Object.assign(form, { level: value.policy.level, fileBytes: value.policy.file_bytes, files: value.policy.files, totalBytes: value.policy.total_bytes, retentionSeconds: value.policy.retention_seconds })
  debugApproved.value = false
  blocked.value = false
}
function acceptWrite(value: LogSettings) {
  populate(value)
  notice.value = value.replayed ? l('replayed') : l('saved')
  if (selected.value) readNode()
}
async function load() {
  if (a.busy.value || (dirty.value && !window.confirm(l('discardConfirm')))) return
  notice.value = ''
  await a.run(signal => boundedResourceQuery(s => service.read(s), signal, 12000), populate)
}
async function mutate(kind: 'save' | 'debug' | 'stop') {
  if (locked.value || !saved.value) return
  if (kind === 'save' && !valid.value) return
  if (kind === 'debug' && (!saved.value.configured || !validDebugDuration(duration.value) || !debugApproved.value)) return
  if (kind !== 'save' && dirty.value) { notice.value = l('saveOrDiscard'); return }
  const revision = saved.value.revision
  notice.value = ''
  inWrite.value = true
  await writes.perform(() => kind === 'save' ? service.save(revision, valid.value!) : kind === 'debug' ? service.startDebug(revision, duration.value) : service.stopDebug(revision), acceptWrite)
  inWrite.value = false
  if (a.error.value?.status === 409) blocked.value = true
}
function stopGlobal() {
  a.cancel()
  notice.value = inWrite.value ? l('outcomeUnknown') : l('readCancelled')
}
function loadNodes(direction = '') {
  if (nodesAction.busy.value) return
  if (direction === 'next' && nodes.value) pages.next(nodes.value)
  if (direction === 'previous') pages.previous()
  pageNumber.value = pages.page
  void nodesAction.run(signal => a.context.read!.nodes({ limit: 25, cursor: pages.cursor }, signal), value => { nodes.value = value })
}
function readNode(refresh = false) {
  if (!selected.value || nodeAction.busy.value) return
  const id = selected.value
  void nodeAction.run(signal => boundedResourceQuery(s => refresh ? service.refreshNode(id, s) : service.node(id, s), signal, refresh ? 7000 : 12000), value => { if (selected.value === id) nodeView.value = value })
}
watch(selected, () => { nodeAction.cancel(); nodeView.value = undefined; readNode() })
watch(duration, () => { debugApproved.value = false })
watch(a.error, error => { if (error?.status === 409) blocked.value = true })
function canLeave() { return !dirty.value || window.confirm(l('discardConfirm')) }
onBeforeRouteLeave(canLeave)
onBeforeRouteUpdate((to, from) => to.query.section === from.query.section || canLeave())
onMounted(() => { void load(); loadNodes(); clock = setInterval(() => { now.value = Date.now() }, 1000) })
onBeforeUnmount(() => { clearInterval(clock); a.cancel(); nodeAction.cancel(); nodesAction.cancel() })
</script>
<template>
  <section class="panel log-policy" :aria-label="l('title')">
    <h1>{{ l('title') }}</h1><p>{{ l('help') }}</p><p>{{ l('scopeHelp') }}</p>
    <p v-if="a.error.value" role="alert">{{ a.error.value.status || '' }} {{ a.error.value.problem.code }} · {{ a.error.value.status === 409 ? l('conflict') : a.error.value.status === 404 || a.error.value.status === 501 ? l('unavailable') : l('failed') }}</p>
    <p v-if="a.busy.value" role="status">{{ l('working') }}</p><p v-if="notice" role="status">{{ notice }}</p>
    <div v-if="writes.unknown.value" role="alert"><p>{{ l('outcomeUnknown') }}</p><button :disabled="a.busy.value" @click="writes.replay">{{ l('replay') }}</button></div>
    <button :disabled="a.busy.value" @click="load">{{ l('read') }}</button><button v-if="a.busy.value" @click="stopGlobal">{{ l('stopWaiting') }}</button>
    <template v-if="saved">
      <h2>{{ saved.configured ? l('savedPolicy') : l('defaultsOnly') }}</h2>
      <p>{{ l('revision') }} {{ saved.revision }} · {{ saved.configured ? l('managementEnabled') : l('startupPriority') }}</p>
      <p v-if="saved.operation_revision">{{ l('operationRevision') }} {{ saved.operation_revision }}</p>
      <p class="saved-values">{{ l('configured') }}: {{ saved.policy.level }} · {{ saved.policy.file_bytes }} B · {{ saved.policy.files }} {{ l('files') }} · {{ saved.policy.total_bytes }} B · {{ saved.policy.retention_seconds }} s</p>
      <form @submit.prevent="mutate('save')">
        <LogPolicyFields :value="form" :disabled="locked" :levels="['error', 'warn', 'info']" @change="(key, value) => { Object.assign(form, { [key]: value }) }" />
        <p>{{ l('limits') }}</p><p>{{ l('rotation') }}</p><p>{{ l('saveEffects') }}</p>
        <p v-if="!valid" role="alert">{{ l('invalid') }}</p><p v-if="dirty">{{ l('unsaved') }}</p>
        <button type="submit" :disabled="locked || !valid">{{ l('save') }}</button>
      </form>
      <section :aria-label="l('debug')" class="debug">
        <h2>{{ l('debug') }}</h2><p>{{ l('debugHelp') }}</p>
        <p>{{ l('restoreLevel') }}: {{ saved.policy.level }} · {{ l('debugState') }}: {{ saved.debug_state }}</p>
        <p v-if="saved.debug_until">{{ l('debugUntil') }}: {{ saved.debug_until }}</p><p v-else>{{ l('noDebug') }}</p>
        <p v-if="expired">{{ l('expired') }}</p>
        <label>{{ l('debugSeconds') }}<input v-model.number="duration" type="number" min="1" max="3600" step="1" :disabled="locked" /></label>
        <label><input v-model="debugApproved" type="checkbox" :disabled="locked" /> {{ l('confirmed') }}</label>
        <p v-if="!saved.configured">{{ l('saveFirst') }}</p>
        <button :disabled="locked || !saved.configured || !validDebugDuration(duration) || !debugApproved || dirty" @click="mutate('debug')">{{ l('startDebug') }}</button>
        <button :disabled="locked || !saved.configured || saved.debug_state !== 'active' || dirty" @click="mutate('stop')">{{ l('stopDebug') }}</button>
      </section>
      <h2>{{ l('runtime') }}</h2><LogPolicyReport :title="l('controller')" :state="saved.controller.state" :report="saved.controller.report" />
    </template>
    <section :aria-label="l('agents')" class="agents">
      <h2>{{ l('agents') }}</h2><p>{{ l('selectedOnly') }}</p>
      <p v-if="nodesAction.error.value" role="alert">{{ nodesAction.error.value.status }} {{ nodesAction.error.value.problem.code }}</p>
      <label>{{ l('selectNode') }}<select v-model="selected"><option value="">{{ l('chooseNode') }}</option><option v-if="selected && !nodes?.items.some(n => n.id === selected)" :value="selected">{{ selected }}</option><option v-for="node in nodes?.items" :key="node.id" :value="node.id">{{ node.name }} · {{ node.id }}</option></select></label>
      <div class="bar"><button :disabled="nodesAction.busy.value || pageNumber === 1" @click="loadNodes('previous')">{{ l('previous') }}</button><span>{{ l('page') }} {{ pageNumber }}</span><button :disabled="nodesAction.busy.value || !nodes?.next_cursor" @click="loadNodes('next')">{{ l('next') }}</button></div>
      <button :disabled="!selected || nodeAction.busy.value" @click="readNode()">{{ l('readNode') }}</button><button :disabled="!selected || nodeAction.busy.value || nodeView?.capability !== 'supported' || nodeView?.connection !== 'online'" @click="readNode(true)">{{ l('refreshNode') }}</button><button v-if="nodeAction.busy.value" @click="nodeAction.cancel">{{ l('stopWaiting') }}</button>
      <p v-if="nodeAction.error.value" role="alert">{{ nodeAction.error.value.status || '' }} {{ nodeAction.error.value.problem.code }}</p>
      <template v-if="nodeView"><p>{{ l('connection') }}: {{ nodeView.connection }} · {{ l('capability') }}: {{ nodeView.capability }} · {{ l('desiredRevision') }} {{ nodeView.desired_revision }}</p><p v-if="saved && saved.revision !== nodeView.desired_revision">{{ l('differentRead') }}</p><p v-if="nodeView.error_code">{{ l('errorCode') }}: {{ nodeView.error_code }}</p><LogPolicyReport :title="nodeView.node_id" :state="nodeView.state" :report="nodeView.actual" /></template>
    </section>
  </section>
</template>
<style scoped>.log-policy { max-width: 1100px; min-width: 0; } p { line-height: 1.7; overflow-wrap: anywhere; } .debug, .agents { border-top: 1px solid var(--color-border); margin-top: 24px; padding-top: 12px; } button { min-height: 44px; padding: 8px 12px; margin: 8px 10px 8px 0; font: inherit; } label { display: block; margin: 12px 0; } select, input[type=number] { box-sizing: border-box; width: 100%; min-height: 44px; padding: 9px; font: inherit; } .bar { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }</style>
