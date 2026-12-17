<script setup lang="ts">
import { computed, ref, shallowRef, watch, onBeforeUnmount } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'
import { pageLocation } from '../../app/router'
import { createLocation, type NodeLocation } from '../../data/location'
import { pollUntil } from '../../data/operations'
import { useFormat } from '../../composables/useFormat'
import { useB10Action } from '../routes/live'
import LiveFeedback from '../routes/LiveFeedback.vue'
import StatusBadge from '../../components/StatusBadge.vue'

const props = defineProps<{ nodeId: string; metadataRevision?: number }>()
const emit = defineEmits<{ metadata: [value: NodeLocation['metadata']] }>()
const a = useB10Action(), { t } = useI18n(), { date } = useFormat()
const l = (key: string) => t(`features.nodes.automatic.${key}`)
const saved = shallowRef<NodeLocation>(), notice = ref('')
const api = createLocation({ api: a.context.api!, read: a.context.read!, session: a.context.session!, capabilities: a.context.capabilities })
const blocked = computed(() => !saved.value || ['manual', 'no_public_ip', 'disabled'].includes(saved.value.state))

function accept(v: NodeLocation) { saved.value = v; emit('metadata', v.metadata) }
async function follow(value: NodeLocation, signal: AbortSignal) {
  if (signal.aborted) return value
  accept(value)
  if (!['queued', 'pending', 'not_checked', 'stale'].includes(value.state)) return value
  return pollUntil({
    query: s => api.read(props.nodeId, s),
    done: v => { accept(v); return !['queued', 'pending', 'not_checked', 'stale'].includes(v.state) },
    signal, budgetMs: 60000, intervalMs: 1500, maxAttempts: 40,
  })
}
function load() { notice.value = ''; void a.run(signal => api.read(props.nodeId, signal).then(v => follow(v, signal)), accept) }
function update() { if (a.busy.value || blocked.value || !saved.value) return; notice.value = ''; void a.run(signal => api.update(saved.value!, signal).then(v => follow(v, signal)), accept) }
function cancel() { a.cancel(); notice.value = l('cancelled') }

watch(() => [props.nodeId, props.metadataRevision], load, { immediate: true })
onBeforeUnmount(() => a.cancel())
</script>
<template>
  <section class="sub-section automatic-location" :aria-label="l('title')">
    <div class="loc-head">
      <h3>{{ l('title') }}</h3>
      <StatusBadge v-if="saved" :status="saved.state" :label="l('states.' + saved.state)" />
    </div>
    <p class="muted">{{ l('help') }}</p>
    <LiveFeedback :busy="a.busy.value" :error="a.error.value" />
    <template v-if="saved">
      <p class="muted">
        {{ l('source') }}: {{ l('sources.' + saved.source) }} · {{ l('address') }}: {{ saved.ip || '—' }} ({{ l('addresses.' + saved.address_source) }})
      </p>
      <p v-if="saved.checked_at" class="muted">{{ l('checked') }}: {{ date(saved.checked_at) }} · {{ l('expires') }}: {{ date(saved.expires_at) }}</p>
      <p v-if="saved.error_code" class="field-error" role="alert">{{ saved.error_code }}</p>
      <div class="actions">
        <button type="button" :disabled="a.busy.value || blocked" @click="update">{{ l('update') }}</button>
        <button type="button" :disabled="a.busy.value" @click="load">{{ l('reload') }}</button>
        <button v-if="a.busy.value" type="button" @click="cancel">{{ l('cancel') }}</button>
        <RouterLink v-if="saved.state === 'disabled'" :to="pageLocation('settings')">{{ l('settings') }}</RouterLink>
      </div>
    </template>
    <p v-if="notice" class="muted" role="status">{{ notice }}</p>
  </section>
</template>
<style scoped>
.sub-section { margin-top: 22px; padding-top: 18px; border-top: 1px solid var(--color-border); }
.loc-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 4px; }
.loc-head h3 { margin: 0; font-size: 16px; }
.actions { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin-top: 10px; }
button { min-height: 40px; }
p { overflow-wrap: anywhere; line-height: 1.6; }
</style>
