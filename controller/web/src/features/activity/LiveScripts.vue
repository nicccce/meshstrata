<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { useI18n } from 'vue-i18n'
import { useB10Action } from '../routes/live'
import { scripts, examples, type JobDetail, type ScriptInput, type ScriptList } from '../../data/scripts'
import { boundedResourceQuery } from '../../data/resource-query'
import type { NodeSummary } from '../../data/contracts'
import ScriptOutput from './ScriptOutput.vue'
import Icon from '../../components/Icon.vue'

const { t, locale } = useI18n()
const l = (key: string, params: Record<string, string | number> = {}) => t('features.activity.scripts.' + key, params)
const date = (ms: number) => new Intl.DateTimeFormat(locale.value, { dateStyle: 'medium', timeStyle: 'medium' }).format(ms)
const action = useB10Action(), nodesAction = useB10Action()
const { busy, error } = action
const api = scripts(action.context.api!)
const catalog = shallowRef<ScriptList>()
const job = shallowRef<JobDetail>()
const nodes = shallowRef<NodeSummary[]>([])
const draft = ref<ScriptInput>()
const draftID = ref(''), selected = ref(''), secret = ref(''), clearSecret = ref(false), fileError = ref('')
const confirm = ref<'run' | 'cancel' | 'delete'>()
const active = computed(() => ['running', 'queued'].includes(job.value?.last_state ?? ''))
const visibleRun = computed(() => job.value?.runs.find(r => r.id === selected.value) ?? job.value?.runs[0])
const valid = computed(() => {
  const v = draft.value
  const length = (value: string) => new TextEncoder().encode(value).length
  return v && v.name.trim() && length(v.name) <= 120 && v.source.trim() && !v.source.includes('\0') && length(v.source) <= 32768 &&
    length(secret.value) <= 4096 && (!v.enabled || catalog.value?.runtime && (!v.network || catalog.value.network_allowed)) &&
    Number.isInteger(v.interval_minutes) && v.interval_minutes >= 1 && v.interval_minutes <= 10080 &&
    Number.isInteger(v.timeout_seconds) && v.timeout_seconds >= 1 && v.timeout_seconds <= 300 && (!v.sync_quota || v.node_id)
})
function load(id = job.value?.id, reset = false) {
  if (busy.value || draft.value || confirm.value) return
  void action.run(signal => boundedResourceQuery(async s => {
    const list = await api.list(s)
    const pick = list.items.find(row => row.id === id) ?? list.items[0]
    return { list, detail: pick && await api.read(pick.id, s) }
  }, signal, 15000), result => {
    catalog.value = result.list
    if (reset || result.detail?.id !== job.value?.id) selected.value = ''
    job.value = result.detail
  })
}
function loadNodes() {
  void nodesAction.run(async signal => {
    const all: NodeSummary[] = []
    let cursor: string | undefined
    do {
      const page = await action.context.read!.nodes({ limit: 200, cursor }, signal)
      all.push(...page.items)
      cursor = page.next_cursor ?? undefined
    } while (cursor && all.length < 4000)
    return all
  }, result => { nodes.value = result })
}
let timer: ReturnType<typeof setInterval>
onMounted(() => {
  load()
  loadNodes()
  let ticks = 0
  timer = setInterval(() => {
    ticks++
    if (!document.hidden && (active.value || ticks % 10 === 0) && !error.value) load()
  }, 2000)
})
onBeforeUnmount(() => clearInterval(timer))
function edit(existing?: JobDetail) {
  fileError.value = ''
  confirm.value = undefined
  secret.value = ''
  clearSecret.value = false
  draftID.value = existing?.id ?? 'script_' + crypto.randomUUID().replaceAll('-', '')
  draft.value = {
    name: existing?.name ?? '', node_id: existing?.node_id ?? '', language: existing?.language ?? 'python',
    enabled: existing?.enabled ?? false, sync_quota: existing?.sync_quota ?? false, network: existing?.network ?? false,
    interval_minutes: existing?.interval_minutes ?? 15, timeout_seconds: existing?.timeout_seconds ?? 30,
    source: existing?.source ?? examples.python, expected_revision: existing?.revision ?? 0,
  }
}
function close() {
  draft.value = undefined
  secret.value = ''
  confirm.value = undefined
  error.value = undefined
}
function update(row: JobDetail | null) {
  close()
  selected.value = ''
  job.value = row ?? undefined
  if (catalog.value) {
    const items = catalog.value.items.filter(item => item.id !== (row?.id ?? draftID.value))
    if (row) items.unshift(row)
    catalog.value = { ...catalog.value, items }
  }
}
function save() {
  if (!draft.value || !valid.value || busy.value) return
  const body = { ...draft.value, name: draft.value.name.trim(), secret: clearSecret.value ? '' : secret.value || undefined }
  void action.run(signal => api.save(draftID.value, body, signal), update)
}
async function command() {
  const row = job.value, op = confirm.value
  if (!row || !op || busy.value) return
  confirm.value = undefined
  draftID.value = row.id
  const result = await action.run(signal => api.command(row, op, signal), update)
  if (result === null) load()
}
async function upload(event: Event) {
  const input = event.target as HTMLInputElement
  const v = draft.value, file = input.files?.[0]
  if (!v || !file) return
  input.value = ''
  try {
    if (file.size > 32768 || !/\.(py|sh)$/i.test(file.name)) throw Error()
    const text = new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer())
    if (text.includes('\0') || !text.trim()) throw Error()
    if (v !== draft.value) return
    v.source = text.replace(/\r\n?/g, '\n')
    v.language = /\.py$/i.test(file.name) ? 'python' : 'shell'
    if (!v.name) v.name = file.name.slice(0, 60)
    fileError.value = ''
  } catch { fileError.value = l('fileError') }
}
</script>

<template>
  <div class="scripts">
    <div class="head">
      <div><h2>{{ l('title') }}</h2><p class="muted">{{ l('intro') }}</p></div>
      <div v-if="!draft" class="buttons">
        <button type="button" :disabled="busy || !!confirm" @click="load()"><Icon name="refresh" :size="15" />{{ l('refresh') }}</button>
        <button type="button" class="primary" :disabled="busy || !catalog || !!confirm" @click="edit()"><Icon name="plus" :size="15" />{{ l('add') }}</button>
      </div>
    </div>
    <div v-if="catalog && !catalog.runtime" class="callout info">{{ l('disabled') }}</div>
    <p v-if="error" class="callout danger" role="alert">{{ l('requestFailed') }} · {{ error.problem.code }}</p>
    <form v-if="draft" class="panel editor" @submit.prevent="save">
      <fieldset :disabled="busy">
        <div class="fields">
          <label>{{ l('name') }}<input v-model="draft.name" id="script-name" required maxlength="120" /></label>
          <label>{{ l('language') }}<select v-model="draft.language"><option value="python">Python 3</option><option value="shell">Shell · /bin/sh</option></select></label>
          <label>{{ l('node') }}
            <select v-model="draft.node_id" @change="draft.sync_quota = false">
              <option value="">{{ l('independent') }}</option>
              <option v-if="draft.node_id && !nodes.some(n => n.id === draft?.node_id)" :value="draft.node_id">{{ draft.node_id }}</option>
              <option v-for="node in nodes" :key="node.id" :value="node.id">{{ node.name }}</option>
            </select>
          </label>
          <label>{{ l('interval') }}<input type="number" v-model.number="draft.interval_minutes" min="1" max="10080" required /></label>
          <label>{{ l('timeoutLabel') }}<input type="number" v-model.number="draft.timeout_seconds" min="1" max="300" required /></label>
          <label>{{ l('secret') }}<input type="password" v-model="secret" :disabled="clearSecret" autocomplete="new-password" :placeholder="draft.expected_revision && job?.has_secret ? l('retained') : 'MS_SECRET'" /></label>
        </div>
        <p v-if="nodesAction.error.value" class="field-error">{{ l('nodesUnavailable') }}</p>
        <label v-if="draft.expected_revision && job?.has_secret"><input v-model="clearSecret" type="checkbox" />{{ l('clearSecret') }}</label>
        <div class="source-head">
          <label for="script-source">{{ l('source') }}</label>
          <input type="file" accept=".sh,.py" :aria-label="l('upload')" @change="upload" />
          <button type="button" @click="draft.source = examples[draft.language]">{{ l('template') }}</button>
        </div>
        <textarea id="script-source" v-model="draft.source" rows="13" spellcheck="false" wrap="off" required />
        <p v-if="fileError" class="field-error">{{ fileError }}</p>
        <details>
          <summary>{{ l('protocol') }}</summary>
          <p>{{ l('environment') }}</p>
          <p>{{ l('format') }}</p>
          <pre>{"status":"ok","summary":"API","metrics":[{"label":"Latency","value":28,"unit":"ms","max":100}],"rows":[{"region":"HK","ok":true}]}</pre>
          <p>{{ l('pauseHint') }}</p>
        </details>
        <label><input type="checkbox" v-model="draft.network" :disabled="!catalog?.network_allowed && !draft.network" />{{ l('network') }}</label>
        <p class="field-hint" v-if="!catalog?.network_allowed">{{ l('networkDisabled') }}</p>
        <label><input type="checkbox" v-model="draft.sync_quota" :disabled="!draft.node_id" />{{ l('sync') }}</label>
        <label><input type="checkbox" v-model="draft.enabled" :disabled="!catalog?.runtime && !draft.enabled" />{{ l('schedule') }}</label>
        <p class="callout warning" v-if="draft.network || draft.enabled">{{ l('risk') }}</p>
        <p v-if="!valid" class="field-hint">{{ l('invalid') }}</p>
        <div class="buttons footer">
          <button class="primary" type="submit" :disabled="!valid">{{ l('save') }}</button>
          <button type="button" @click="close(); load()">{{ l('back') }}</button>
        </div>
      </fieldset>
    </form>
    <p v-else-if="catalog && !catalog.items.length" class="panel muted">{{ l('empty') }}</p>
    <div v-else-if="job && catalog" class="workspace-grid">
      <nav class="panel jobs" :aria-label="l('title')">
        <button v-for="item in catalog.items" :key="item.id" type="button" :class="{ picked: job.id === item.id }"
          :disabled="busy || !!confirm" @click="load(item.id, true)">
          <strong>{{ item.name }}</strong>
          <small>{{ item.enabled ? l('every', { n: item.interval_minutes }) : l('manualOnly') }} ·
            <b v-if="item.last_state === 'success' && item.last_status" :class="item.last_status">{{ l(item.last_status) }}</b>
            <span v-else :class="item.last_state">{{ l(item.last_state || 'never') }}</span>
          </small>
        </button>
      </nav>
      <div class="panel details">
        <div class="head">
          <div>
            <h2>{{ job.name }}</h2>
            <p>{{ job.language === 'shell' ? 'Shell' : 'Python 3' }} · {{ job.node_id ? nodes.find(n => n.id === job?.node_id)?.name ?? job.node_id : l('independent') }}
              · {{ job.network ? l('online') : l('offline') }}</p>
            <p>{{ job.enabled ? l('next', { when: date(job.next_at) }) : l('manualOnly') }}</p>
          </div>
          <div class="buttons" v-if="!confirm">
            <button type="button" v-if="active" :disabled="busy" @click="confirm = 'cancel'">{{ l('stop') }}</button>
            <template v-else>
              <button type="button" class="primary" :disabled="busy || !catalog.runtime || (job.network && !catalog.network_allowed)" @click="confirm = 'run'">{{ l('run') }}</button>
              <button type="button" :disabled="busy" @click="edit(job)">{{ l('edit') }}</button>
              <button class="text-button danger" type="button" :disabled="busy" @click="confirm = 'delete'">{{ l('delete') }}</button>
            </template>
          </div>
        </div>
        <div v-if="confirm" role="alert" class="callout warning">
          <p>{{ l('confirm_' + confirm) }}</p>
          <div class="buttons"><button type="button" class="primary" :disabled="busy" @click="command">{{ l('confirm') }}</button>
            <button type="button" @click="confirm = undefined">{{ l('back') }}</button></div>
        </div>
        <div class="history">
          <h3>{{ l('history') }}</h3>
          <select v-if="job.runs.length" v-model="selected" :aria-label="l('history')">
            <option value="">{{ l('latest') }}</option>
            <option v-for="r in job.runs" :key="r.id" :value="r.id">{{ date(r.started_at) }} · {{ l(r.state) }}</option>
          </select>
        </div>
        <ScriptOutput v-if="visibleRun" :key="visibleRun.id" :run="visibleRun" :history="job.runs" />
        <p v-else class="muted">{{ l('never') }}</p>
      </div>
    </div>
  </div>
</template>
<style scoped>
.head,.buttons,.source-head,.history { display:flex; align-items:center; gap:10px; flex-wrap:wrap; }
.head,.history { justify-content:space-between; margin-bottom:16px; }
.head h2,.head p,.history h3 { margin:0; }
.head p,small { font-size:13px; }
.workspace-grid { display:grid; grid-template-columns: minmax(200px, 25%) minmax(0, 1fr); align-items:start; gap:16px; }
.jobs { display:grid; padding:8px; max-height:70vh; overflow:auto; gap:4px; }
.jobs button { display:grid; justify-content:stretch; text-align:left; gap:4px; border:none; padding:12px; min-width:0; }
.jobs .picked { background:var(--tint); color:var(--color-primary); }
.jobs small { color:var(--color-muted); }
.jobs .warning,.jobs .interrupted { color:var(--color-warning); }
.jobs .ok { color:var(--color-success); }
.jobs .failed,.jobs .timeout,.jobs .error { color:var(--color-error); }
.scripts { overflow-wrap:anywhere; }
.details,.head > div,.jobs,.editor { min-width:0; }
.history { border-top:1px solid var(--color-border); padding-top:18px; }
.history select { width:auto; }
.fields { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,250px),1fr)); gap:12px; }
.fields input,.fields select { width:100%; margin-top:4px; }
.source-head { margin:14px 0 6px; }
.source-head label { margin:0 auto 0 0; }
textarea { width:100%; line-height:1.55; font:14px/1.6 ui-monospace, monospace; tab-size:4; color:#faf8ff; background:#232032; padding:14px; resize:vertical; }
details { margin-bottom:12px; }
fieldset { margin:0; padding:0; border:none; }
.footer { margin-top:18px; }
.danger { color:var(--color-error); }
@media(max-width:840px){.workspace-grid { grid-template-columns:minmax(0,1fr); gap:0; }.jobs {max-height:200px;} }
</style>
