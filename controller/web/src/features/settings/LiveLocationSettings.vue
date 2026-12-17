<script setup lang="ts">
import { computed, ref, shallowRef, onMounted, onBeforeUnmount } from 'vue'
import { useI18n } from 'vue-i18n'
import { createLocation, type LocationSettings } from '../../data/location'
import { useB10Action } from '../routes/live'
import LiveFeedback from '../routes/LiveFeedback.vue'
import StatusBadge from '../../components/StatusBadge.vue'
import Icon from '../../components/Icon.vue'

const a = useB10Action(), { t } = useI18n()
const l = (key: string) => t(`features.settings.liveLocation.${key}`)
const api = createLocation({ api: a.context.api!, read: a.context.read!, session: a.context.session!, capabilities: a.context.capabilities })

const saved = shallowRef<LocationSettings>(), enabled = ref(false), token = ref(''), notice = ref('')
const touched = ref(false)
const trimmedToken = computed(() => token.value.trim())
const invalidChars = computed(() => !!trimmedToken.value && !/^[\x21-\x7e]{1,512}$/.test(trimmedToken.value))
const valid = computed(() => !invalidChars.value)

function populate(v: LocationSettings) { saved.value = v; enabled.value = v.enabled }
function load() { token.value = ''; touched.value = false; notice.value = ''; void a.run(signal => api.settings(signal), populate) }

async function save() {
  touched.value = true
  if (!saved.value || !valid.value || a.busy.value) return
  const input = trimmedToken.value
  token.value = ''; touched.value = false; notice.value = ''
  const result = await a.run(signal => api.saveSettings(saved.value!.revision, enabled.value, input || undefined, signal), v => {
    populate(v)
    notice.value = l('saved')
  })
  if (!result) notice.value = l('reloadAfterError')
}

onMounted(load)
onBeforeUnmount(() => { token.value = '' })
</script>
<template>
  <section class="panel location-settings">
    <div class="loc-head">
      <div>
        <h2>{{ l('title') }}</h2>
        <p class="muted">{{ l('help') }}</p>
      </div>
      <StatusBadge v-if="saved" :status="saved.configured ? 'confirmed' : 'not_checked'" :label="saved.configured ? l('configured') : l('unconfigured')" />
    </div>
    <p class="callout info">{{ l('privacy') }}</p>

    <LiveFeedback :busy="a.busy.value" :error="a.error.value" />
    <div v-if="notice" class="callout success" role="status">{{ notice }}</div>

    <form v-if="saved" class="loc-form" @submit.prevent="save">
      <label class="inline-check"><input v-model="enabled" type="checkbox" /> {{ l('enabled') }}</label>
      <label>{{ l('token') }}
        <input v-model="token" type="password" autocomplete="new-password" maxlength="512"
          :placeholder="saved.configured ? l('tokenPlaceholderSaved') : l('tokenPlaceholderNew')"
          :aria-invalid="touched && invalidChars" @blur="touched = true" />
        <span v-if="(touched || token) && invalidChars" class="field-error">{{ l('tokenInvalidChars') }}</span>
      </label>
      <p class="muted">{{ l('tokenHelp') }}</p>
      <div class="actions">
        <button type="submit" class="primary" :disabled="a.busy.value || !valid || (enabled && !saved.configured && !trimmedToken)">{{ l('save') }}</button>
        <button type="button" :disabled="a.busy.value" @click="load"><Icon name="refresh" :size="15" /> {{ l('reload') }}</button>
      </div>
    </form>
  </section>
</template>
<style scoped>
.location-settings { max-width: 850px; display: grid; gap: 14px; }
.loc-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: wrap; }
.loc-head h2 { margin: 0 0 4px; }
.loc-head p { margin: 0; }
.loc-form { display: grid; gap: 12px; }
.loc-form label:not(.inline-check) { display: grid; gap: 6px; max-width: 520px; margin: 0; }
.inline-check { display: inline-flex; align-items: center; gap: 8px; cursor: pointer; }
.actions { display: flex; flex-wrap: wrap; gap: 10px; }
</style>
