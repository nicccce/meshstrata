<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { APIError } from '../../data/errors'
import PageHeader from '../../components/PageHeader.vue'

const props = defineProps<{ title: string; description?: string; busy?: boolean; error?: APIError; notice?: string }>()
const { t, te } = useI18n()
const l = (key: string) => t(`features.subscriptions.live.${key}`)
const friendly = computed(() => {
  const code = props.error?.problem.code
  return code && te(`errors.${code}`) ? t(`errors.${code}`) : ''
})
</script>
<template>
  <section class="b11" :aria-busy="busy">
    <PageHeader :title="title" :description="description">
      <template #actions><slot name="actions" /></template>
    </PageHeader>
    <p v-if="busy" role="status" class="callout info">{{ l('loading') }}</p>
    <div v-if="error" role="alert" class="problem callout danger">
      <div class="problem-head">
        <strong>{{ friendly || l('error') }}</strong>
        <code class="code-pill">{{ error.problem.code }}<template v-if="error.status"> ({{ error.status }})</template></code>
      </div>
      <p v-if="error.status === 409">{{ l('conflict') }} <span v-if="error.problem.current_revision">r{{ error.problem.current_revision }}</span></p>
      <p v-if="error.failure === 'unknown_outcome'">{{ l('unknown') }}</p>
      <p v-if="error.status === 403">{{ l('forbidden') }}</p>
      <p v-if="error.failure === 'cancelled'">{{ l('cancelled') }}</p>
      <ul v-if="error.issues.length || error.problem.fields?.length">
        <li v-for="(issue, i) in error.issues" :key="i">{{ issue.path }} · {{ issue.line }}:{{ issue.column }} · {{ issue.code }}</li>
        <li v-for="(field, i) in error.problem.fields" :key="`f${i}`">{{ field.path }} · {{ field.code }}</li>
      </ul>
    </div>
    <p v-if="notice" role="status" class="callout success">{{ notice }}</p>
    <slot />
  </section>
</template>
<style scoped>
.b11 { overflow-wrap: anywhere }
.b11 :deep(.bar) { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 16px }
.b11 :deep(.bar h2) { margin: 0 auto 0 0 }
.b11 :deep(nav.bar a) { text-decoration: none; padding: 7px 14px; border-radius: 8px }
.b11 :deep(nav.bar a[aria-current=page]) { background: var(--tint); font-weight: 600 }
.problem-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; }
.code-pill { font-size: 12px; padding: 2px 8px; border-radius: 6px; background: #ffffffc8; border: 1px solid #ecc6cd; color: var(--color-error); }
.problem ul { margin: 8px 0 0; padding-left: 18px; font-size: 13px; }
.b11 :deep(.card) { padding: 20px 22px; margin: 14px 0 }
.b11 :deep(label:where(:not([class^=n-]))) { display: block; margin: 12px 0 }
.b11 :deep(input:not([type=checkbox],[type=radio],[class^=n-])),
.b11 :deep(textarea),
.b11 :deep(select) { display: block; width: 100%; margin-top: 6px }
.b11 :deep(textarea) { min-height: 94px; resize: vertical }
.b11 :deep(pre) { margin: 8px 0 }
.b11 :deep(code) { word-break: break-all }
.b11 :deep(dl) { display: grid; grid-template-columns: minmax(110px, 1fr) 3fr; gap: 10px }
.b11 :deep(.columns) { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 240px), 1fr)); gap: 0 18px }
.b11 :deep(fieldset.panel) { margin: 16px 0; padding-top: 16px }
.b11 :deep(fieldset.panel > h2), .b11 :deep(fieldset.panel > div.bar) { margin-top: 20px; border-top: 1px solid var(--color-border); padding-top: 18px }
@media(max-width:560px) { .b11 :deep(dl) { display: block } .b11 :deep(dt) { margin-top: 10px; font-weight: 600 } }
</style>
