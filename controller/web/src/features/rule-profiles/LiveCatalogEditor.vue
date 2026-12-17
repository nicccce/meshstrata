<script setup lang="ts">
import { computed, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import type { CatalogWire, PinWire } from '../../data/contracts'
import type { CatalogKind } from '../../data/b11'
import { useB11, useCursor, useIntent, useMemoryForm } from '../../data/b11/ui'
import { useI18n } from 'vue-i18n'
import RuleSource from './RuleSource.vue'
import { actions, fallbackOf, insertRules, referencedSets, removeSetRules, templates, validateRuleLines, type Action } from './live-rules'
import LiveFrame from '../subscriptions/LiveFrame.vue'
import LivePin from '../subscriptions/LivePin.vue'
import LivePager from '../subscriptions/LivePager.vue'
import { RouterLink } from 'vue-router'

const props = defineProps<{ kind: CatalogKind; id?: string }>()
const emit = defineEmits<{ saved: [id: string]; close: [] }>()

const ui = useB11(), { b, l, busy, error, notice } = ui
const item = shallowRef<CatalogWire>(), current = shallowRef<CatalogWire>(), revision = ref(0)
const { t } = useI18n()
const help = (key: string) => t('features.subscriptions.formHelp.' + key)
const routing = (key: string) => t('features.subscriptions.routing.' + key)

const setAction = ref<Action>('PROXY')
const form = reactive({
  name: '',
  source: !props.id && props.kind === 'rule-profiles' ? templates.split : '',
  domains: '',
})
const sets = ref<PinWire[]>([]), confirmed = ref(false), archived = ref(false), conflicted = ref(false)
const snapshot = () => ({ ...form, sets: sets.value, revision: revision.value })
const memory = useMemoryForm(snapshot, () => l('leave'))
const action = useIntent(ui)
const choices = useCursor(ui, (cursor, signal) => b.domainSets({ cursor, limit: 25 }, signal))
const references = useCursor(ui, (cursor, signal) => b.references(props.kind, props.id!, { cursor, limit: 25 }, signal))

watch(error, e => { if (e?.status === 409) conflicted.value = true })

async function load() {
  if (props.id) {
    const result = await ui.run(signal => b.catalog(props.kind, props.id!, signal))
    if (!result) return
    item.value = result
    revision.value = result.pin.revision
    form.name = result.name
    form.source = result.source ?? ''
    form.domains = (result.domains ?? []).join('\n')
    sets.value = result.sets ?? []
  }
  memory.markSaved()
  if (props.kind === 'rule-profiles') await choices.load()
  if (props.id) await references.load()
}

const tried = ref(false)
const issue = computed(() => {
  if (props.kind === 'rule-profiles') {
    if (!fallbackOf(form.source)) return help('requiredSource')
    const lineErrs = validateRuleLines(form.source)
    if (lineErrs.length) return help('validation') || routing('missing')
    const ids = referencedSets(form.source)
    return ids.size === sets.value.length && sets.value.every(pin => ids.has(pin.id)) ? '' : routing('setMismatch')
  }
  const domains = form.domains.split('\n').map(v => v.trim()).filter(Boolean)
  return domains.length && domains.every(v => !/[\s/:?#@\\]/.test(v) && !/^[\d.]+$/.test(v) && v.split('.').every(part => part && !part.startsWith('-') && !part.endsWith('-'))) ? '' : help('requiredDomains')
})

function save() {
  tried.value = true
  if (!form.name.trim() || issue.value) return
  if (props.kind === 'rule-profiles') {
    void action.submit(() => b.profileIntent({ id: props.id, revision: revision.value, name: form.name.trim(), source: form.source, sets: sets.value }), done)
  } else {
    void action.submit(() => b.domainSetIntent({ id: props.id, revision: revision.value, name: form.name.trim(), domains: form.domains.split('\n').map(v => v.trim()).filter(Boolean) }), done)
  }
}

function done(result: { pin: PinWire }) {
  revision.value = result.pin.revision
  item.value = { pin: result.pin, name: form.name.trim() }
  memory.markSaved()
  ui.notice.value = l('saved')
  emit('saved', result.pin.id)
}

function add(pin: PinWire) {
  if (sets.value.some(p => p.id === pin.id)) return
  sets.value = [...sets.value, pin]
  if (!referencedSets(form.source).has(pin.id)) form.source = insertRules(form.source, ['RULE-SET,' + pin.id + ',' + setAction.value])
}
function remove(pin: PinWire) {
  sets.value = sets.value.filter(p => p.id !== pin.id)
  form.source = removeSetRules(form.source, pin.id)
}
async function readCurrent() { current.value = await ui.run(signal => b.catalog(props.kind, props.id!, signal)) }
function archive() {
  if (item.value && confirmed.value) {
    void action.submit(() => b.archiveIntent(props.kind, item.value!), () => {
      archived.value = true
      memory.markSaved()
      emit('saved', props.id!)
      ui.notice.value = l('saved')
    })
  }
}
function close() { if (!memory.dirty.value || window.confirm(l('leave'))) emit('close') }
onMounted(load)
</script>
<template>
  <LiveFrame :title="l(kind === 'rule-profiles' ? 'profile' : 'sets')" :busy="busy" :error="error" :notice="notice">
    <template #actions>
      <button type="button" @click="close">← {{ l('back') }}</button>
    </template>
    <LivePin v-if="item" :pin="item.pin" />
    <fieldset class="panel editor-form" :disabled="busy || action.pending.value || archived || (!!id && !item)">
      <label>{{ l('name') }}
        <input v-model="form.name" maxlength="100" autocomplete="off" :aria-invalid="tried && !form.name.trim()" />
        <span v-if="tried && !form.name.trim()" class="field-error">{{ help('name') }}</span>
      </label>

      <template v-if="kind === 'rule-profiles'">
        <RuleSource v-model="form.source" :issue="tried ? issue : ''" :has-sets="!!sets.length" />
        <details class="advanced-box" :open="sets.length > 0">
          <summary>{{ l('sets') }}<span v-if="sets.length" class="muted"> ({{ sets.length }})</span></summary>
          <div class="sets-panel">
            <label v-if="choices.data.value?.items.length">{{ routing('setAction') }}
              <select v-model="setAction"><option v-for="act in actions" :key="act" :value="act">{{ routing(act) }}</option></select>
            </label>
            <article v-for="pin in sets" :key="pin.id" class="card set-row">
              <span>{{ choices.data.value?.items.find(s => s.pin.id === pin.id)?.name }}</span>
              <LivePin :pin="pin" />
              <button type="button" @click="remove(pin)">{{ routing('removeSet') }}</button>
            </article>
            <article v-for="set in choices.data.value?.items" :key="set.pin.id" class="card set-row">
              <span>{{ set.name }}</span>
              <LivePin :pin="set.pin" />
              <button type="button" :disabled="sets.some(p => p.id === set.pin.id)" @click="add(set.pin)">{{ l('select') }} {{ set.name }}</button>
            </article>
            <LivePager v-if="choices.previous.value || choices.data.value?.next_cursor" :page="choices.number.value" :previous="choices.previous.value" :next="!!choices.data.value?.next_cursor" :busy="busy" @next="choices.next" @previous="choices.back" @refresh="choices.refresh" />
          </div>
        </details>
      </template>

      <label v-else>{{ l('domains') }}
        <textarea v-model="form.domains" spellcheck="false" autocomplete="off" rows="8" placeholder="example.com" :aria-invalid="tried && !!issue" />
        <span v-if="tried && issue" class="field-error">{{ issue }}</span>
      </label>

      <div class="actions">
        <button type="button" class="primary" @click="save">{{ l('save') }}</button>
        <button v-if="action.replayable.value" type="button" :disabled="busy" @click="action.replay">{{ l('replay') }}</button>
      </div>
    </fieldset>

    <div v-if="id && conflicted" class="panel">
      <button type="button" :disabled="busy" @click="readCurrent">{{ l('readCurrent') }}</button>
      <article v-if="current" class="card">
        <LivePin :pin="current.pin" />
        <pre>{{ current.source ?? current.domains?.join('\n') }}</pre>
        <button type="button" @click="revision = current.pin.revision; item = current; conflicted = false">{{ l('adoptCurrent') }}</button>
      </article>
    </div>

    <details v-if="id" class="panel advanced-box">
      <summary>{{ l('references') }} / {{ l('archive') }}</summary>
      <div class="sets-panel">
        <article v-for="target in references.data.value?.items" :key="target" class="card">
          <RouterLink :to="kind === 'rule-profiles' ? { name: 'subscription-detail', params: { subscriptionId: target } } : { name: 'profile-edit', params: { profileId: target } }">{{ target }}</RouterLink>
        </article>
        <LivePager v-if="references.previous.value || references.data.value?.next_cursor" :page="references.number.value" :previous="references.previous.value" :next="!!references.data.value?.next_cursor" :busy="busy" @next="references.next" @previous="references.back" @refresh="references.refresh" />
        <p class="muted">{{ l('archiveHint') }}</p>
        <label class="inline-check"><input v-model="confirmed" type="checkbox" /> {{ l('confirmAction') }}</label>
        <button type="button" class="danger-btn" :disabled="!confirmed || busy || action.pending.value || archived" @click="archive">{{ l('archive') }}</button>
      </div>
    </details>
  </LiveFrame>
</template>
<style scoped>
.editor-form { display: grid; gap: 14px; border: 0; }
.sets-panel { display: grid; gap: 10px; margin-top: 12px; }
.set-row { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.inline-check { display: inline-flex; align-items: center; gap: 8px; cursor: pointer; }
.actions { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 6px; }
</style>
