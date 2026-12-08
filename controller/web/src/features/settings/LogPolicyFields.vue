<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { LogPolicyForm } from './log-policy-form'
defineProps<{ value: LogPolicyForm; disabled: boolean; levels: readonly string[] }>()
const emit = defineEmits<{ change: [key: keyof LogPolicyForm, value: string | number] }>()
const { t } = useI18n(), l = (key: string) => t(`features.settings.logPolicy.${key}`)
function update(key: keyof LogPolicyForm, event: Event) {
  const value = (event.target as HTMLInputElement | HTMLSelectElement).value
  emit('change', key, key === 'level' ? value : value === '' ? NaN : Number(value))
}
</script>
<template>
  <fieldset :disabled="disabled">
    <label>{{ l('baseLevel') }}<select :value="value.level" @change="update('level', $event)"><option v-if="value.level === 'debug'" value="debug" disabled>{{ l('legacyBase') }}</option><option v-for="level in levels" :key="level" :value="level">{{ level }}</option></select></label>
    <div class="fields">
      <label>{{ l('fileBytes') }}<input :value="value.fileBytes" type="number" min="1" step="1" @input="update('fileBytes', $event)" /></label>
      <label>{{ l('files') }}<input :value="value.files" type="number" min="1" step="1" @input="update('files', $event)" /></label>
      <label>{{ l('retention') }}<input :value="value.retentionSeconds" type="number" min="1" step="1" @input="update('retentionSeconds', $event)" /></label>
      <label>{{ l('totalBytes') }}<input :value="value.totalBytes" type="number" min="1" step="1" @input="update('totalBytes', $event)" /></label>
    </div>
  </fieldset>
</template>
<style scoped>fieldset { border: 0; padding: 0; min-width: 0; } .fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; } label { display: grid; gap: 8px; margin: 12px 0; } input, select { min-height: 44px; box-sizing: border-box; width: 100%; padding: 9px; font: inherit; } @media(max-width: 650px) { .fields { grid-template-columns: 1fr; } }</style>
