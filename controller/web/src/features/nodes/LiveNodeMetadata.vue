<script setup lang="ts">
import { computed, reactive, ref, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { createNodeMetadata, metadataValues, type NodeMetadata } from '../../data/node-metadata'
import { useB10Action, useB10Mutation } from '../routes/live'
import LiveNodeLocation from './LiveNodeLocation.vue'
import LiveFeedback from '../routes/LiveFeedback.vue'
const props = defineProps<{ nodeId: string }>()
const a = useB10Action(), { t } = useI18n()
const service = createNodeMetadata({ api: a.context.api!,read: a.context.read!,session: a.context.session!,get capabilities() { return a.context.capabilities } })
const l = (key: string) => t(`features.nodes.metadata.${key}`)
const saved = shallowRef<NodeMetadata>(), editing = ref(false), notice = ref('')
const form = reactive({ country: '',city: '',regulation: 'unknown' as NodeMetadata['regulation'],tags: '' })
const write = useB10Mutation<NodeMetadata>(a), locked = computed(() => a.busy.value || write.unknown.value)
const values = computed(() => { try { return metadataValues({ country: form.country,city: form.city,regulation: form.regulation,tags: form.tags.split('\n').map(s => s.trim()).filter(Boolean) }) } catch { return undefined } })
function populate(value: NodeMetadata) { saved.value = value; form.country = value.country; form.city = value.city; form.regulation = value.regulation; form.tags = value.tags.join('\n'); editing.value = false }
function load() { notice.value = ''; void a.run(signal => service.read(props.nodeId,signal),populate) }
function save() {
  if (locked.value || !saved.value || !values.value) return
  notice.value = ''
  void write.perform(() => service.save(props.nodeId,saved.value!.revision,values.value!),value => { populate(value); notice.value = l('saved') })
}
watch(() => props.nodeId,load,{ immediate: true })
</script>
<template>
<section class="panel metadata" :aria-label="l('title')">
<h2>{{ l('title') }}</h2><p>{{ l('help') }}</p>
<LiveFeedback :busy="a.busy.value" :error="a.error.value" :unknown="write.unknown.value" @replay="write.replay" />
<p v-if="notice" role="status">{{ notice }}</p>
<template v-if="saved">
<dl><dt>{{ l('country') }}</dt><dd>{{ saved.country || l('unset') }}</dd><dt>{{ l('city') }}</dt><dd>{{ saved.city || l('unset') }}</dd><dt>{{ l('regulation') }}</dt><dd>{{ t(`features.nodes.environment.${saved.regulation}`) }}</dd><dt>{{ l('tags') }}</dt><dd>{{ saved.tags.join(' · ') || l('unset') }}</dd></dl>
<p>{{ saved.manual_location ? l('manual') : l('noOverride') }} · {{ l('revision') }} {{ saved.revision }} · {{ saved.updated_at }}</p>
<button v-if="!editing" :disabled="locked" @click="editing = true; notice = ''">{{ l('edit') }}</button>
<form v-else @submit.prevent="save"><fieldset :disabled="locked">
<label>{{ l('country') }}<input v-model="form.country" maxlength="160" /></label>
<label>{{ l('city') }}<input v-model="form.city" maxlength="160" /></label>
<label>{{ l('regulation') }}<select v-model="form.regulation" :aria-label="l('regulation')"><option v-for="level in ['unknown','strong_regulation','weak_regulation']" :key="level" :value="level">{{ t(`features.nodes.environment.${level}`) }}</option></select></label>
<label>{{ l('tags') }}<textarea v-model="form.tags" maxlength="2048" rows="4" /></label><p>{{ l('limits') }}</p>
<p v-if="!values" role="alert">{{ l('invalid') }}</p>
<p v-if="a.error.value?.status === 409" role="alert">{{ l('conflict') }}</p>
<button type="submit" :disabled="!values">{{ l('save') }}</button><button type="button" @click="populate(saved!)">{{ l('cancel') }}</button>
</fieldset></form>
</template>
<button :disabled="locked" @click="load">{{ l('reload') }}</button>
<LiveNodeLocation :node-id="nodeId" :metadata-revision="saved?.revision" @metadata="value => { if (!editing && !locked) populate(value) }" />
</section>
</template>
<style scoped>.metadata{min-width:0}dl{display:grid;grid-template-columns:minmax(100px,1fr) 3fr;gap:8px}dd{margin:0;overflow-wrap:anywhere}fieldset{border:0;padding:0;min-width:0}label{display:grid;gap:6px;margin:12px 0}input,textarea,select{box-sizing:border-box;width:100%;max-width:100%;min-height:44px;font:inherit;border:1px solid var(--color-border);border-radius:5px;padding:8px}button{min-height:44px;margin:8px 10px 8px 0;font:inherit}p{overflow-wrap:anywhere;line-height:1.7}</style>
