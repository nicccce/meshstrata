<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { APIError } from '../../data/errors'
defineProps<{ error?: APIError; busy?: boolean; unknown?: boolean }>()
defineEmits<{ replay: [] }>()
const { t } = useI18n()
const label = (key: string) => t(`features.routes.live.${key}`)
</script>
<template>
  <p v-if="busy" role="status">{{ label('loading') }}</p>
  <div v-if="error" role="alert" class="error"><strong>{{ error.status }} {{ error.problem.code }}</strong><p v-if="error.status === 404">{{ label('notFound') }}</p><p v-if="error.status === 409">{{ label('conflict') }} <span v-if="error.problem.current_revision">r{{ error.problem.current_revision }}</span></p><p v-if="error.status === 429">{{ label('rateLimit') }} {{ error.retryAfterMs }}</p><p v-if="[501,503].includes(error.status)">{{ label('unavailable') }}</p><p v-for="(issue,index) in error.issues" :key="index">{{ issue.path }} · {{ issue.code }} · {{ issue.line }}:{{ issue.column }}</p></div>
  <div v-if="unknown" role="alert" class="error"><p>{{ label('unknown') }}</p><button :disabled="busy" @click="$emit('replay')">{{ label('replay') }}</button></div>
</template>
<style scoped>.error{border:1px solid #ab652c;padding:12px;overflow-wrap:anywhere}button{min-height:44px}</style>
