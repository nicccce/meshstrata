<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { createLogPolicy, decodeLogPolicy, validDebugDuration, type LogPolicy, type LogSettings, type NodeLogPolicy } from '../../data/log-policy'
import type { NodeSummary, Page } from '../../data/contracts'
import { boundedResourceQuery } from '../../data/resource-query'
import { createCursorPages } from '../../data/operations'
import { useFormat } from '../../composables/useFormat'
import { useB10Action, useB10Mutation } from '../routes/live'
import LogPolicyFields from './LogPolicyFields.vue'
import LogPolicyReport from './LogPolicyReport.vue'
import StatusBadge from '../../components/StatusBadge.vue'
import Icon from '../../components/Icon.vue'

const a = useB10Action(), nodesAction = useB10Action(), nodeAction = useB10Action(), { t } = useI18n()
const { bytes, date } = useFormat()
const l = (key: string) => t(`features.settings.logPolicy.${key}`)
const service = createLogPolicy({ api: a.context.api!, read: a.context.read!, session: a.context.session!, get capabilities() { return a.context.capabilities } })

const saved = shallowRef<LogSettings>()
const form = reactive({ level: 'warn', fileBytes: 5242880, files: 4, totalBytes: 20971520, retentionSeconds: 604800 })
const inWrite = ref(false), duration = ref(600), debugApproved = ref(false), notice = ref(''), blocked = ref(false)
const writes = useB10Mutation<LogSettings>(a), selected = ref(''), nodeView = shallowRef<NodeLogPolicy>(), nodes = shallowRef<Page<NodeSummary>>()
const pages = createCursorPages(), pageNumber = ref(1), now = ref(Date.now())
let clock: ReturnType<typeof setInterval> | undefined

const toPolicy = (): LogPolicy => decodeLogPolicy({
  level: form.level, file_bytes: form.fileBytes, files: form.files,
  total_bytes: form.totalBytes, retention_seconds: form.retentionSeconds,
})
const valid = computed(() => { try { return toPolicy() } catch { return undefined } })
const dirty = computed(() => !!saved.value && JSON.stringify({
  level: form.level, file_bytes: form.fileBytes, files: form.files,
  total_bytes: form.totalBytes, retention_seconds: form.retentionSeconds,
}) !== JSON.stringify(saved.value.policy))
const locked = computed(() => a.busy.value || writes.unknown.value || blocked.value)
const expired = computed(() => saved.value?.debug_state === 'active' && !!saved.value.debug_until && Date.parse(saved.value.debug_until) <= now.value)

function populate(value: LogSettings) {
  saved.value = value
  Object.assign(form, {
    level: value.policy.level, fileBytes: value.policy.file_bytes, files: value.policy.files,
    totalBytes: value.policy.total_bytes, retentionSeconds: value.policy.retention_seconds,
  })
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
function stopGlobal() { a.cancel(); notice.value = inWrite.value ? l('outcomeUnknown') : l('readCancelled') }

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
  void nodeAction.run(signal => boundedResourceQuery(s => refresh ? service.refreshNode(id, s) : service.node(id, s), signal, refresh ? 7000 : 12000), value => {
    if (selected.value === id) nodeView.value = value
  })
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
  <div class="log-settings-stack">
    <section class="panel" :aria-label="l('title')">
      <div class="head-row">
        <div>
          <h2>{{ l('title') }}</h2>
          <p class="muted">{{ l('help') }}</p>
        </div>
        <div class="bar">
          <button type="button" :disabled="a.busy.value" @click="load"><Icon name="refresh" :size="15" /> {{ l('read') }}</button>
          <button v-if="a.busy.value" type="button" @click="stopGlobal">{{ l('stopWaiting') }}</button>
        </div>
      </div>
      <p class="muted">{{ l('scopeHelp') }}</p>

      <div v-if="a.error.value" class="callout danger" role="alert">
        <span class="code-pill">{{ a.error.value.status || '' }} {{ a.error.value.problem.code }}</span>
        {{ a.error.value.status === 409 ? l('conflict') : a.error.value.status === 404 || a.error.value.status === 501 ? l('unavailable') : l('failed') }}
      </div>
      <div v-if="a.busy.value" class="callout info" role="status">{{ l('working') }}</div>
      <div v-if="notice" class="callout success" role="status">{{ notice }}</div>
      <div v-if="writes.unknown.value" class="callout warning" role="alert">
        <span>{{ l('outcomeUnknown') }}</span>
        <button type="button" :disabled="a.busy.value" @click="writes.replay">{{ l('replay') }}</button>
      </div>

      <template v-if="saved">
        <div class="policy-summary">
          <StatusBadge :status="saved.configured ? 'confirmed' : 'not_checked'" :label="saved.configured ? l('savedPolicy') : l('defaultsOnly')" />
          <span class="muted">r{{ saved.revision }} · {{ saved.policy.level }} · {{ bytes(saved.policy.file_bytes) }} × {{ saved.policy.files }} ({{ bytes(saved.policy.total_bytes) }}) · {{ Math.round(saved.policy.retention_seconds / 86400) }} d</span>
        </div>

        <form class="policy-form" @submit.prevent="mutate('save')">
          <LogPolicyFields :value="form" :disabled="locked" :levels="['error', 'warn', 'info']" @change="(key, value) => { Object.assign(form, { [key]: value }) }" />
          <p class="muted">{{ l('rotation') }} {{ l('saveEffects') }}</p>
          <p v-if="!valid" class="field-error" role="alert">{{ l('invalid') }} ({{ l('limits') }})</p>
          <p v-if="dirty" class="callout warning">{{ l('unsaved') }}</p>
          <div>
            <button type="submit" class="primary" :disabled="locked || !valid">{{ l('save') }}</button>
          </div>
        </form>
      </template>
    </section>

    <section v-if="saved" :aria-label="l('debug')" class="panel debug">
      <div class="head-row">
        <div>
          <h2>{{ l('debug') }}</h2>
          <p class="muted">{{ l('debugHelp') }}</p>
        </div>
        <StatusBadge :status="saved.debug_state" :label="l('debugStates.' + saved.debug_state)" />
      </div>
      <p class="muted">
        {{ l('restoreLevel') }}: {{ saved.policy.level }} ·
        <template v-if="saved.debug_until">{{ l('debugUntil') }}: {{ date(saved.debug_until) }}</template>
        <template v-else>{{ l('noDebug') }}</template>
      </p>
      <p v-if="expired" class="callout warning">{{ l('expired') }}</p>

      <div class="preset-pills" role="group">
        <button v-for="sec in [300, 600, 1800, 3600]" :key="sec" type="button" :class="{ active: duration === sec }" :disabled="locked" @click="duration = sec">
          {{ Math.round(sec / 60) }} min
        </button>
      </div>
      <label class="dur-input">{{ l('debugSeconds') }}
        <input v-model.number="duration" type="number" min="1" max="3600" step="1" :disabled="locked" />
        <span v-if="!validDebugDuration(duration)" class="field-error">{{ l('debugRangeError') }}</span>
      </label>
      <label class="inline-check"><input v-model="debugApproved" type="checkbox" :disabled="locked" /> {{ l('confirmed') }}</label>
      <p v-if="!saved.configured" class="muted">{{ l('saveFirst') }}</p>
      <div class="bar">
        <button type="button" :disabled="locked || !saved.configured || !validDebugDuration(duration) || !debugApproved || dirty" @click="mutate('debug')">{{ l('startDebug') }}</button>
        <button type="button" :disabled="locked || !saved.configured || saved.debug_state !== 'active' || dirty" @click="mutate('stop')">{{ l('stopDebug') }}</button>
      </div>
    </section>

    <section v-if="saved" class="panel">
      <h2>{{ l('runtime') }}</h2>
      <LogPolicyReport :title="l('controller')" :state="saved.controller.state" :report="saved.controller.report" />
    </section>

    <section :aria-label="l('agents')" class="panel agents">
      <h2>{{ l('agents') }}</h2>
      <p class="muted">{{ l('selectedOnly') }}</p>
      <p v-if="nodesAction.error.value" class="field-error" role="alert">{{ nodesAction.error.value.status }} {{ nodesAction.error.value.problem.code }}</p>
      <label class="node-select">{{ l('selectNode') }}
        <select v-model="selected">
          <option value="">{{ l('chooseNode') }}</option>
          <option v-if="selected && !nodes?.items.some(n => n.id === selected)" :value="selected">{{ selected }}</option>
          <option v-for="node in nodes?.items" :key="node.id" :value="node.id">{{ node.name }} · {{ t('status.' + node.control) }}</option>
        </select>
      </label>
      <div v-if="pageNumber > 1 || nodes?.next_cursor" class="bar">
        <button type="button" :disabled="nodesAction.busy.value || pageNumber === 1" @click="loadNodes('previous')">{{ l('previous') }}</button>
        <span>{{ l('page') }} {{ pageNumber }}</span>
        <button type="button" :disabled="nodesAction.busy.value || !nodes?.next_cursor" @click="loadNodes('next')">{{ l('next') }}</button>
      </div>
      <div class="bar">
        <button type="button" :disabled="!selected || nodeAction.busy.value" @click="readNode()">{{ l('readNode') }}</button>
        <button type="button" :disabled="!selected || nodeAction.busy.value || nodeView?.capability !== 'supported' || nodeView?.connection !== 'online'" @click="readNode(true)">{{ l('refreshNode') }}</button>
        <button v-if="nodeAction.busy.value" type="button" @click="nodeAction.cancel">{{ l('stopWaiting') }}</button>
      </div>
      <p v-if="nodeAction.error.value" class="field-error" role="alert">{{ nodeAction.error.value.status || '' }} {{ nodeAction.error.value.problem.code }}</p>
      <template v-if="nodeView">
        <p class="muted">{{ l('connection') }}: {{ nodeView.connection }} · {{ l('capability') }}: {{ nodeView.capability }} · {{ l('desiredRevision') }} {{ nodeView.desired_revision }}</p>
        <p v-if="saved && saved.revision !== nodeView.desired_revision" class="callout warning">{{ l('differentRead') }}</p>
        <p v-if="nodeView.error_code" class="field-error">{{ l('errorCode') }}: {{ nodeView.error_code }}</p>
        <LogPolicyReport :title="nodes?.items.find(n => n.id === nodeView?.node_id)?.name || nodeView.node_id" :state="nodeView.state" :report="nodeView.actual" />
      </template>
    </section>
  </div>
</template>
<style scoped>
.log-settings-stack { display: grid; gap: 18px; max-width: 920px; }
.log-settings-stack .panel { margin-bottom: 0; display: grid; gap: 12px; }
.head-row { display: flex; justify-content: space-between; align-items: flex-start; gap: 14px; flex-wrap: wrap; }
.head-row h2 { margin: 0 0 4px; }
.head-row p { margin: 0; }
.policy-summary { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.policy-form { display: grid; gap: 12px; }
.dur-input { display: grid; gap: 6px; max-width: 300px; margin: 0; }
.node-select { display: grid; gap: 6px; max-width: 420px; margin: 0; }
.inline-check { display: inline-flex; align-items: center; gap: 8px; cursor: pointer; }
</style>
