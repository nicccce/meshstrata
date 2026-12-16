<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { actions, examples, fallbackOf, importedRules, insertRules, templates, withFallback, type Action } from './live-rules'

const source = defineModel<string>({ required: true })
defineProps<{ issue?: string; hasSets?: boolean; compact?: boolean }>()
const { t } = useI18n()
const routing = (key: string) => t('features.subscriptions.routing.' + key)
const template = ref<keyof typeof templates>('split')
const kind = ref<keyof typeof examples>('DOMAIN-SUFFIX')
const target = ref<Action>('PROXY')
const value = ref('')
const noResolve = ref(true)
const pasteMessage = ref('')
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
const values = computed(() => value.value.trim().split(/[,，\s]+/).filter(Boolean))
function add() {
  const option = ipRule.value && noResolve.value ? ',no-resolve' : ''
  source.value = insertRules(source.value, values.value.map(v => [kind.value, v, target.value].join(',') + option))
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
      <label>{{ routing('type') }}<select v-model="kind">
        <option v-for="(_, key) in examples" :key="key">{{ key }}</option>
      </select></label>
      <label>{{ routing('value') }}<input v-model="value" :placeholder="examples[kind]" spellcheck="false" autocomplete="off" @keydown.enter.prevent="add"></label>
      <label>{{ routing('action') }}<select v-model="target">
        <option v-for="action in actions" :key="action" :value="action">{{ routing(action) }}</option>
      </select></label>
      <button type="button" :disabled="!values.length" @click="add">{{ routing('insert') }}</button>
    </div>
    <label v-if="ipRule"><input v-model="noResolve" type="checkbox"> {{ routing('noResolve') }}</label>
    <label>{{ routing('source') }}
      <textarea v-model="source" @paste="paste" @input="pasteMessage=''" spellcheck="false" autocapitalize="off" autocomplete="off" rows="10" :aria-invalid="!!issue" />
      <span v-if="issue" class="field-error">{{ issue }}</span>
    </label>
    <p v-if="pasteMessage" role="status">{{ routing(pasteMessage) }}</p>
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
.preset, .add-rule { display:grid; align-items:end; gap:12px; margin:16px 0 }
.preset { grid-template-columns:minmax(0,1fr) auto }
.add-rule { grid-template-columns:minmax(150px,1fr) minmax(180px,2fr) minmax(155px,1fr) auto }
.rule-source .preset label, .rule-source .add-rule label { margin:0; min-width:0 }
.rule-source textarea { font:14px/1.6 ui-monospace,monospace; min-width:0; white-space:pre; overflow:auto }
.fallback { max-width:360px }
@media(max-width:900px){.add-rule{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:550px){.preset,.add-rule{grid-template-columns:minmax(0,1fr)}}
</style>
