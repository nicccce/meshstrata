<script setup lang="ts">
import { computed, reactive, ref, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { createNodeMetadata, metadataValues, type NodeMetadata } from '../../data/node-metadata'
import { useFormat } from '../../composables/useFormat'
import { useB10Action, useB10Mutation } from '../routes/live'
import LiveNodeLocation from './LiveNodeLocation.vue'
import LiveFeedback from '../routes/LiveFeedback.vue'

const props = defineProps<{ nodeId: string; syncVersion?: number }>()
const a = useB10Action(), { t } = useI18n(), { date } = useFormat()
const service = createNodeMetadata({
  api: a.context.api!,
  read: a.context.read!,
  session: a.context.session!,
  get capabilities() { return a.context.capabilities },
})
const l = (key: string, params: Record<string, string | number> = {}) => t(`features.nodes.metadata.${key}`, params)
const saved = shallowRef<NodeMetadata>(), editing = ref(false), notice = ref('')
const form = reactive({ country: '', city: '', regulation: 'unknown' as NodeMetadata['regulation'], tags: '' })
const write = useB10Mutation<NodeMetadata>(a), locked = computed(() => a.busy.value || write.unknown.value)

const parsedTags = computed(() => form.tags.split('\n').map(s => s.trim()).filter(Boolean))
const values = computed(() => {
  try {
    return metadataValues({ country: form.country, city: form.city, regulation: form.regulation, tags: parsedTags.value })
  } catch {
    return undefined
  }
})

function populate(value: NodeMetadata) {
  saved.value = value
  form.country = value.country
  form.city = value.city
  form.regulation = value.regulation
  form.tags = value.tags.join('\n')
  editing.value = false
}
function load() { notice.value = ''; void a.run(signal => service.read(props.nodeId, signal), populate) }
function save() {
  if (locked.value || !saved.value || !values.value) return
  notice.value = ''
  void write.perform(() => service.save(props.nodeId, saved.value!.revision, values.value!), value => {
    populate(value)
    notice.value = l('saved')
  })
}
watch(() => [props.nodeId, props.syncVersion], load, { immediate: true })
</script>
<template>
  <section class="panel metadata" :aria-label="l('title')">
    <div class="meta-head">
      <div>
        <h2>{{ l('title') }}</h2>
        <p class="muted">{{ l('help') }}</p>
      </div>
      <div class="meta-actions">
        <button v-if="saved && !editing" type="button" class="primary" :disabled="locked" @click="editing = true; notice = ''">{{ l('edit') }}</button>
        <button type="button" :disabled="locked" @click="load">{{ l('reload') }}</button>
      </div>
    </div>

    <LiveFeedback :busy="a.busy.value" :error="a.error.value" :unknown="write.unknown.value" @replay="write.replay" />
    <div v-if="notice" class="callout success" role="status">{{ notice }}</div>

    <template v-if="saved">
      <template v-if="!editing">
        <dl class="facts">
          <div><dt>{{ l('country') }}</dt><dd>{{ saved.country || l('unset') }}</dd></div>
          <div><dt>{{ l('city') }}</dt><dd>{{ saved.city || l('unset') }}</dd></div>
          <div><dt>{{ l('regulation') }}</dt><dd>{{ t(`features.nodes.environment.${saved.regulation}`) }}</dd></div>
          <div>
            <dt>{{ l('tags') }}</dt>
            <dd>
              <span v-if="saved.tags.length" class="chip-list">
                <span v-for="tag in saved.tags" :key="tag" class="chip">{{ tag }}</span>
              </span>
              <span v-else class="muted">{{ l('unset') }}</span>
            </dd>
          </div>
        </dl>
        <p class="muted small-meta">{{ saved.manual_location ? l('manual') : l('noOverride') }} · r{{ saved.revision }} · {{ date(saved.updated_at) }}</p>
      </template>

      <form v-else class="edit-form" @submit.prevent="save">
        <fieldset :disabled="locked">
          <div class="two-col">
            <label>{{ l('country') }}
              <input v-model="form.country" maxlength="160" :placeholder="l('countryPlaceholder')" />
            </label>
            <label>{{ l('city') }}
              <input v-model="form.city" maxlength="160" :placeholder="l('cityPlaceholder')" />
            </label>
          </div>
          <label>{{ l('regulation') }}
            <select v-model="form.regulation" :aria-label="l('regulation')">
              <option v-for="level in ['unknown', 'strong_regulation', 'weak_regulation']" :key="level" :value="level">
                {{ t(`features.nodes.environment.${level}`) }}
              </option>
            </select>
          </label>
          <label>{{ l('tags') }}
            <textarea v-model="form.tags" maxlength="2048" rows="4" :placeholder="l('tagsPlaceholder')" />
          </label>
          <p class="muted">{{ l('tagCount', { count: parsedTags.length }) }} · {{ l('limits') }}</p>
          <p v-if="!values" class="field-error" role="alert">{{ l('invalid') }}</p>
          <p v-if="a.error.value?.status === 409" class="field-error" role="alert">{{ l('conflict') }}</p>
          <div class="actions">
            <button type="submit" class="primary" :disabled="!values">{{ l('save') }}</button>
            <button type="button" @click="populate(saved!)">{{ l('cancel') }}</button>
          </div>
        </fieldset>
      </form>
    </template>

    <LiveNodeLocation :node-id="nodeId" :metadata-revision="saved?.revision" @metadata="value => { if (!editing && !locked) populate(value) }" />
  </section>
</template>
<style scoped>
.metadata { min-width: 0; }
.meta-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; margin-bottom: 14px; }
.meta-head h2 { margin: 0 0 4px; }
.meta-head p { margin: 0; }
.meta-actions, .actions { display: flex; gap: 10px; flex-wrap: wrap; }
.meta-actions button, .actions button { min-height: 40px; }
.facts { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; margin: 14px 0; }
.facts dd { margin: 4px 0 0; font-weight: 550; overflow-wrap: anywhere; }
.small-meta { font-size: 13px; margin: 8px 0 0; }
.edit-form { margin-top: 14px; }
.two-col { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
fieldset { border: 0; padding: 0; min-width: 0; }
label { display: grid; gap: 6px; margin: 12px 0; }
@media (max-width: 720px) { .facts, .two-col { grid-template-columns: 1fr; } }
</style>
