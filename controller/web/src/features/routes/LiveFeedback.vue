<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { APIError } from '../../data/errors'

const props = defineProps<{ error?: APIError; busy?: boolean; unknown?: boolean }>()
defineEmits<{ replay: [] }>()
const { t, te } = useI18n()
const label = (key: string) => t(`features.routes.live.${key}`)
const friendly = computed(() => {
  const code = props.error?.problem.code
  if (code && te(`errors.${code}`)) return t(`errors.${code}`)
  return ''
})
</script>
<template>
  <p v-if="busy" role="status" class="callout info">{{ label('loading') }}</p>
  <div v-if="error" role="alert" class="callout danger feedback-box">
    <div class="feedback-head">
      <strong>{{ friendly || label('errorFallback') }}</strong>
      <code class="code-pill">{{ error.status ? `${error.status} ` : '' }}{{ error.problem.code }}</code>
    </div>
    <p v-if="error.status === 404">{{ label('notFound') }}</p>
    <p v-if="error.status === 409">{{ label('conflict') }} <span v-if="error.problem.current_revision">r{{ error.problem.current_revision }}</span></p>
    <p v-if="error.status === 429">{{ label('rateLimit') }} {{ error.retryAfterMs ? Math.ceil(error.retryAfterMs / 1000) + 's' : '' }}</p>
    <p v-if="[501, 503].includes(error.status)">{{ label('unavailable') }}</p>
    <ul v-if="error.issues.length" class="issue-list">
      <li v-for="(issue, index) in error.issues" :key="index">
        <span>{{ issue.path }}</span> · <code>{{ issue.code }}</code>
        <span v-if="issue.line || issue.column"> ({{ issue.line }}:{{ issue.column }})</span>
      </li>
    </ul>
  </div>
  <div v-if="unknown" role="alert" class="callout warning feedback-box">
    <p>{{ label('unknown') }}</p>
    <div class="actions"><button type="button" :disabled="busy" @click="$emit('replay')">{{ label('replay') }}</button></div>
  </div>
</template>
<style scoped>
.feedback-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; }
.code-pill { font-size: 12px; padding: 2px 8px; border-radius: 6px; background: #ffffffb8; border: 1px solid #ecc6cd; color: var(--color-error); }
.issue-list { margin: 8px 0 0; padding-left: 18px; font-size: 13px; }
</style>
