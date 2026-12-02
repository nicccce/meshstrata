<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { APIError } from '../../data/errors'
defineProps<{ title: string; busy?: boolean; error?: APIError; notice?: string }>()
const { t } = useI18n(); const l = (key: string) => t(`features.subscriptions.live.${key}`)
</script>
<template>
  <section class="b11" :aria-busy="busy">
    <header><h1>{{ title }}</h1><small>{{ l('live') }}</small></header>
    <p v-if="busy" role="status">{{ l('loading') }}</p>
    <div v-if="error" role="alert" class="problem">
      <strong>{{ l('error') }}: {{ error.problem.code }}</strong> ({{ error.status }})
      <p v-if="error.status === 409">{{ l('conflict') }} {{ error.problem.current_revision }}</p>
      <p v-if="error.failure === 'unknown_outcome'">{{ l('unknown') }}</p>
      <p v-if="error.status === 403">{{ l('forbidden') }}</p>
      <p v-if="error.failure === 'cancelled'">{{ l('cancelled') }}</p>
      <ul><li v-for="(issue,i) in error.issues" :key="i">{{ issue.path }} · {{ issue.line }}:{{ issue.column }} · {{ issue.code }}</li>
      <li v-for="(field,i) in error.problem.fields" :key="`f${i}`">{{ field.path }} · {{ field.code }}</li></ul>
    </div>
    <p v-if="notice" role="status">{{ notice }}</p>
    <slot />
  </section>
</template>
<style scoped>
.b11{max-width:1100px;margin:auto;padding:20px;color:var(--color-text);overflow-wrap:anywhere}.b11 header{display:flex;justify-content:space-between;align-items:center;gap:12px}.b11 h1{font-size:1.55rem}.problem{border:1px solid #df8878;padding:14px;border-radius:10px}.b11 :deep(.bar){display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:14px 0}.b11 :deep(.card){padding:16px;border:1px solid var(--color-border);background:var(--color-surface);border-radius:12px;margin:16px 0;min-width:0}.b11 :deep(label){display:block;margin:14px 0}.b11 :deep(input:not([type=checkbox])),.b11 :deep(textarea),.b11 :deep(select){box-sizing:border-box;width:100%;background:var(--color-surface);color:var(--color-text);border:1px solid var(--color-border);border-radius:6px;padding:9px;font:inherit}.b11 :deep(textarea){min-height:110px;resize:vertical}.b11 :deep(button){background:var(--color-primary);color:#fff;border:1px solid var(--color-primary);border-radius:6px;padding:8px 12px;cursor:pointer;font:inherit}.b11 :deep(button:disabled){opacity:.5;cursor:default}.b11 :deep(a){color:var(--color-primary)}.b11 :deep(pre){white-space:pre-wrap;overflow-wrap:anywhere;margin:8px 0}.b11 :deep(code){word-break:break-all}.b11 :deep(dl){display:grid;grid-template-columns:minmax(90px,1fr) 3fr;gap:10px}.b11 :deep(dd){margin:0}.b11 :deep(.columns){display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:18px}.b11 :deep(.muted){opacity:.8}.b11 :deep(input[type=checkbox]){margin-right:8px}@media(max-width:500px){.b11{padding:12px}.b11 header{align-items:flex-start;flex-direction:column}.b11 :deep(dl){display:block}.b11 :deep(dt){margin-top:10px;font-weight:600}.b11 :deep(button){min-height:42px}.b11 :deep(.columns){display:block}}
</style>
