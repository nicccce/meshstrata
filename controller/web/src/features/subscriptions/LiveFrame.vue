<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { APIError } from '../../data/errors'
defineProps<{ title: string; busy?: boolean; error?: APIError; notice?: string }>()
const { t } = useI18n(); const l = (key: string) => t(`features.subscriptions.live.${key}`)
</script>
<template>
  <section class="b11" :aria-busy="busy">
    <header><h1>{{ title }}</h1><slot name="actions" /></header>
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
.b11 { overflow-wrap:anywhere }
.b11 header, .b11 :deep(.bar) { display:flex; align-items:center; gap:12px; flex-wrap:wrap; margin-bottom:16px }
.b11 header { justify-content:space-between }
.b11 header h1, .b11 :deep(.bar h2) { margin:0 }
.b11 :deep(.bar h2) { margin-right:auto }
.b11 :deep(nav.bar a) { text-decoration:none; padding:8px 14px; border-radius:8px }
.b11 :deep(nav.bar a[aria-current=page]) { background:var(--tint); font-weight:600 }
.problem { border:1px solid #f1c8cd; padding:14px; border-radius:10px; color:var(--color-error); background:#fff6f7; margin:12px 0 }
.b11 :deep(.card) { padding:18px; margin:14px 0 }
.b11 :deep(label:not([class^=n-])) { display:block; margin:12px 0 }
.b11 :deep(input:not([type=checkbox],[type=radio],[class^=n-])),.b11 :deep(textarea),.b11 :deep(select) { display:block; width:100%; margin-top:6px }
.b11 :deep(textarea) { min-height:94px; resize:vertical }
.b11 :deep(pre) { margin:8px 0 }
.b11 :deep(code) { word-break:break-all }
.b11 :deep(dl) { display:grid; grid-template-columns:minmax(90px,1fr) 3fr; gap:10px }
.b11 :deep(.columns) { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,225px),1fr)); gap:0 18px }
.b11 :deep(fieldset.panel) { margin:16px 0; padding-top:12px }
.b11 :deep(fieldset.panel > h2), .b11 :deep(fieldset.panel > div.bar) { margin-top:22px; border-top:1px solid var(--color-border); padding-top:20px }
@media(max-width:500px){.b11 :deep(dl){display:block}.b11 :deep(dt){margin-top:10px;font-weight:600}}
</style>
