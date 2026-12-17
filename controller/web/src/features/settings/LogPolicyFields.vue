<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { LogPolicyForm } from './log-policy-form'

const props = defineProps<{ value: LogPolicyForm; disabled: boolean; levels: readonly string[] }>()
const emit = defineEmits<{ change: [key: keyof LogPolicyForm, value: string | number] }>()
const { t } = useI18n(), l = (key: string) => t(`features.settings.logPolicy.${key}`)

const mib = 1048576
const day = 86400
const toMiB = (bytes: number) => Number((bytes / mib).toFixed(4))
const toDays = (sec: number) => Number((sec / day).toFixed(4))

function updateLevel(event: Event) {
  emit('change', 'level', (event.target as HTMLSelectElement).value)
}
function updateScaled(key: 'fileBytes' | 'totalBytes' | 'retentionSeconds' | 'files', factor: number, event: Event) {
  const raw = (event.target as HTMLInputElement).value
  if (raw === '') { emit('change', key, NaN); return }
  const n = Number(raw)
  emit('change', key, Number.isFinite(n) ? Math.max(1, Math.round(n * factor)) : NaN)
}
function restoreDefaults() {
  emit('change', 'level', 'warn')
  emit('change', 'fileBytes', 5 * mib)
  emit('change', 'files', 4)
  emit('change', 'totalBytes', 20 * mib)
  emit('change', 'retentionSeconds', 7 * day)
}
const levelLabel = (lvl: string) =>
  lvl === 'warn' ? l('levelWarnRecommended') : lvl === 'info' ? l('levelInfo') : lvl === 'error' ? l('levelError') : lvl
</script>
<template>
  <fieldset :disabled="disabled">
    <label>{{ l('baseLevel') }}
      <select :value="value.level" @change="updateLevel">
        <option v-if="value.level === 'debug'" value="debug" disabled>{{ l('legacyBase') }}</option>
        <option v-for="level in levels" :key="level" :value="level">{{ levelLabel(level) }}</option>
      </select>
    </label>

    <details class="advanced-box">
      <summary>{{ l('rotationAdvanced') }}</summary>
      <div class="rot-body">
        <div class="fields">
          <label>{{ l('fileMiB') }}<input :value="toMiB(value.fileBytes)" type="number" min="0.001" step="any" @input="updateScaled('fileBytes', mib, $event)" /></label>
          <label>{{ l('files') }}<input :value="value.files" type="number" min="1" step="1" @input="updateScaled('files', 1, $event)" /></label>
          <label>{{ l('totalMiB') }}<input :value="toMiB(value.totalBytes)" type="number" min="0.001" step="any" @input="updateScaled('totalBytes', mib, $event)" /></label>
          <label>{{ l('retentionDays') }}<input :value="toDays(value.retentionSeconds)" type="number" min="0.001" step="any" @input="updateScaled('retentionSeconds', day, $event)" /></label>
        </div>
        <div>
          <button type="button" @click="restoreDefaults">{{ l('restoreDefaults') }}</button>
        </div>
      </div>
    </details>
  </fieldset>
</template>
<style scoped>
fieldset { border: 0; padding: 0; min-width: 0; display: grid; gap: 12px; }
.rot-body { display: grid; gap: 12px; margin-top: 12px; }
.fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
label { display: grid; gap: 6px; margin: 0; max-width: 440px; }
.fields label { max-width: none; }
input, select { min-height: 44px; box-sizing: border-box; width: 100%; padding: 9px; font: inherit; }
@media(max-width: 650px) { .fields { grid-template-columns: 1fr; } }
</style>
