<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { actions, examples, fallbackOf, importedRules, insertRules, templates, validateRuleLines, withFallback, type Action } from './live-rules'

const source = defineModel<string>({ required: true })
defineProps<{ issue?: string; hasSets?: boolean; compact?: boolean }>()
const { t } = useI18n()
const routing = (key: string, params: Record<string, string | number> = {}) => t('features.subscriptions.routing.' + key, params)

const template = ref<keyof typeof templates>('split')
const kind = ref<keyof typeof examples>('DOMAIN-SUFFIX')
const target = ref<Action>('PROXY')
const value = ref('')
const noResolve = ref(true)
const pasteMessage = ref('')
const quickAddError = ref('')
const quickAddNotice = ref('')

function paste(event: ClipboardEvent) {
  const imported = importedRules(event.clipboardData?.getData('text/plain') ?? '')
  if (imported === undefined) return
  event.preventDefault()
  if (!imported) { pasteMessage.value = 'pasteFailed'; return }
  if (source.value && !window.confirm(routing('importConfirm'))) return
  source.value = imported
  pasteMessage.value = 'imported'
}

const ipRule = computed(() => kind.value === 'IP-CIDR' || kind.value === 'GEOIP')
const fallback = computed({
  get: () => fallbackOf(source.value),
  set: next => { if (actions.some(a => a === next)) source.value = withFallback(source.value, next as Action) },
})

const lineProblems = computed(() => validateRuleLines(source.value).slice(0, 5))
const lineProblemText = (p: { line: number; reason: string; detail?: string }) => {
  if (p.reason === 'unsupported') return t('features.rule-profiles.errors.unsupported', { detail: `${p.line}: ${p.detail ?? ''}` })
  if (p.reason === 'syntax') return t('features.rule-profiles.errors.syntax', { detail: `${p.line}${p.detail ? ` (${p.detail})` : ''}` })
  return t('features.rule-profiles.errors.multipleMatch')
}

const values = computed(() => value.value.trim().split(/[,，\s]+/).filter(Boolean))

function normalizeQuickItem(raw: string): { ok: true; value: string; stripped: boolean } | { ok: false; err: string } {
  if (kind.value === 'DOMAIN-SUFFIX' || kind.value === 'DOMAIN') {
    const hadPrefix = /^[a-z]+:\/\//i.test(raw) || raw.includes('/')
    const cleaned = raw.replace(/^[a-z]+:\/\//i, '').replace(/\/.*$/, '').replace(/:\d+$/, '').trim().toLowerCase()
    const valid = !!cleaned && cleaned.length <= 253 && cleaned.split('.').every(lbl => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(lbl))
    if (!valid) return { ok: false, err: routing('quickAddInvalidDomain') }
    return { ok: true, value: cleaned, stripped: hadPrefix }
  }
  if (kind.value === 'DOMAIN-KEYWORD') {
    if (/[\s,]/.test(raw) || !raw) return { ok: false, err: routing('quickAddInvalidDomain') }
    return { ok: true, value: raw, stripped: false }
  }
  if (kind.value === 'IP-CIDR') {
    const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})\/(\d|[12]\d|3[0-2])$/.exec(raw)
    if (!m || [m[1], m[2], m[3], m[4]].some(o => Number(o) > 255)) {
      return { ok: false, err: routing('quickAddInvalidCidr') }
    }
    return { ok: true, value: raw, stripped: false }
  }
  if (kind.value === 'DST-PORT') {
    if (!/^[1-9]\d{0,4}$/.test(raw) || Number(raw) > 65535) {
      return { ok: false, err: routing('quickAddInvalidPort') }
    }
    return { ok: true, value: raw, stripped: false }
  }
  return { ok: true, value: raw, stripped: false }
}

function add() {
  quickAddError.value = ''
  quickAddNotice.value = ''
  if (!values.value.length) return
  const normalized: string[] = []
  const strippedList: string[] = []
  for (const item of values.value) {
    const res = normalizeQuickItem(item)
    if (!res.ok) {
      quickAddError.value = res.err
      return
    }
    normalized.push(res.value)
    if (res.stripped) strippedList.push(res.value)
  }
  const option = ipRule.value && noResolve.value ? ',no-resolve' : ''
  source.value = insertRules(source.value, normalized.map(v => [kind.value, v, target.value].join(',') + option))
  if (strippedList.length) quickAddNotice.value = routing('quickAddStripped', { value: strippedList.join(', ') })
  value.value = ''
}

function apply() {
  if (!source.value.trim() || Object.values(templates).includes(source.value) || window.confirm(routing('replace'))) source.value = templates[template.value]
}
</script>
<template>
  <div class="rule-source">
    <div v-if="!compact" class="preset">
      <label>{{ routing('template') }}
        <select v-model="template">
          <option v-for="(_, key) in templates" :key="key" :value="key">{{ routing(key) }}</option>
        </select>
      </label>
      <button type="button" :disabled="hasSets || source === templates[template]" @click="apply">{{ routing('apply') }}</button>
    </div>
    <p v-if="hasSets" class="muted">{{ routing('setsAttached') }}</p>
    <div class="add-rule">
      <label>{{ routing('type') }}
        <select v-model="kind" @change="quickAddError = ''">
          <option v-for="(_, key) in examples" :key="key">{{ key }}</option>
        </select>
      </label>
      <label>{{ routing('value') }}
        <input v-model="value" :placeholder="examples[kind]" spellcheck="false" autocomplete="off" @input="quickAddError = ''" @keydown.enter.prevent="add" />
      </label>
      <label>{{ routing('action') }}
        <select v-model="target">
          <option v-for="action in actions" :key="action" :value="action">{{ routing(action) }}</option>
        </select>
      </label>
      <button type="button" :disabled="!values.length" @click="add">{{ routing('insert') }}</button>
    </div>
    <p v-if="quickAddError" class="field-error" role="alert">{{ quickAddError }}</p>
    <p v-if="quickAddNotice" class="muted" role="status">{{ quickAddNotice }}</p>
    <label v-if="ipRule" class="inline-check"><input v-model="noResolve" type="checkbox" /> {{ routing('noResolve') }}</label>
    <label>{{ routing('source') }}
      <textarea v-model="source" @paste="paste" @input="pasteMessage = ''" spellcheck="false" autocapitalize="off" autocomplete="off" rows="10" :aria-invalid="!!issue || lineProblems.length > 0" />
      <span v-if="issue" class="field-error">{{ issue }}</span>
      <ul v-if="lineProblems.length" class="line-errors">
        <li v-for="(p, idx) in lineProblems" :key="idx" class="field-error">{{ lineProblemText(p) }}</li>
      </ul>
    </label>
    <p v-if="pasteMessage" class="muted" role="status">{{ routing(pasteMessage) }}</p>
    <label class="fallback">{{ routing('fallback') }}
      <select v-model="fallback" :disabled="!fallback">
        <option v-if="!actions.some(a => a === fallback)" :value="fallback">{{ fallback || routing('missing') }}</option>
        <option v-for="action in actions" :key="action" :value="action">{{ routing(action) }}</option>
      </select>
    </label>
    <p class="muted">{{ routing('order') }}</p>
    <p v-if="/\bGEO(IP|SITE),/.test(source)" class="muted">{{ routing('geoHelp') }}</p>
  </div>
</template>
<style scoped>
.preset, .add-rule { display: grid; align-items: end; gap: 12px; margin: 14px 0; }
.preset { grid-template-columns: minmax(0, 1fr) auto; }
.add-rule { grid-template-columns: minmax(150px, 1fr) minmax(180px, 2fr) minmax(155px, 1fr) auto; }
.rule-source .preset label, .rule-source .add-rule label { margin: 0; min-width: 0; }
.rule-source textarea { font: 13px/1.6 ui-monospace, monospace; min-width: 0; white-space: pre; overflow: auto; }
.fallback { max-width: 360px; }
.inline-check { display: inline-flex; align-items: center; gap: 8px; margin-bottom: 12px; cursor: pointer; }
.line-errors { list-style: none; padding: 0; margin: 6px 0 0; display: grid; gap: 4px; }
@media (max-width: 900px) { .add-rule { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 550px) { .preset, .add-rule { grid-template-columns: minmax(0, 1fr); } }
</style>
