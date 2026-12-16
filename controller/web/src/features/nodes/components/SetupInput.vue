<script setup lang="ts">
import { computed, ref } from 'vue'
import { NInput } from 'naive-ui'
import HelpTip from '../../../components/HelpTip.vue'

const value = defineModel<string>('value', { required: true })
const props = defineProps<{
  id: string; label: string; help?: string; error?: string; showError?: boolean
  placeholder?: string; disabled?: boolean; required?: boolean; multiline?: boolean
  numeric?: boolean; maxLength?: number; readonly?: boolean; mono?: boolean
}>()
const touched = ref(false)
const visibleError = computed(() => props.showError || touched.value ? props.error : undefined)
</script>

<template>
  <div class="field setup-field">
    <div class="field-label">
      <label :for="id">{{ label }}</label>
      <HelpTip v-if="help" :text="help" />
    </div>
    <NInput
      v-model:value="value"
      :type="multiline ? 'textarea' : 'text'"
      :class="{ mono }"
      :autosize="multiline ? { minRows: 2, maxRows: 8 } : undefined"
      :placeholder="placeholder"
      :maxlength="maxLength"
      :readonly="readonly"
      :disabled="disabled"
      :status="visibleError ? 'error' : undefined"
      :input-props="{
        id, autocomplete: 'off', spellcheck: false, inputmode: numeric ? 'numeric' : undefined,
        'aria-required': required || undefined, 'aria-invalid': visibleError ? true : undefined,
        'aria-describedby': visibleError ? id + '-error' : undefined,
      }"
      @blur="touched = true" @update:value="touched = true"
    />
    <p v-if="visibleError" :id="id + '-error'" class="field-error" aria-live="polite">{{ visibleError }}</p>
  </div>
</template>

<style scoped>
.setup-field { min-width: 0; }
.field-label { display: flex; align-items: center; gap: 6px; margin-bottom: 6px; }
.field-label label, .field-error { margin: 0; }
.field-error { color: #a1372d; font-size: .875rem; margin-top: 4px; }
.mono :deep(textarea), .mono :deep(input) { font-family: ui-monospace, monospace; overflow-wrap: anywhere; }
</style>
