<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { pageLocation } from '../../app/router'
const route = useRoute(), { t } = useI18n()
const section = computed(() => route.query.section === 'logs' ? 'logs' : 'location')
const Location = defineAsyncComponent(() => import('./LiveLocationSettings.vue'))
const Logs = defineAsyncComponent(() => import('./LiveLogPolicySettings.vue'))
</script>
<template>
  <div class="live-settings">
    <nav :aria-label="t('features.settings.section')">
      <RouterLink :to="pageLocation('settings', {}, { section: 'location' })" :aria-current="section === 'location' ? 'page' : undefined">{{ t('features.settings.sections.location') }}</RouterLink>
      <RouterLink :to="pageLocation('settings', {}, { section: 'logs' })" :aria-current="section === 'logs' ? 'page' : undefined">{{ t('features.settings.sections.logs') }}</RouterLink>
    </nav>
    <Logs v-if="section === 'logs'" /><Location v-else />
  </div>
</template>
<style scoped>nav { display: flex; flex-wrap: wrap; gap: 20px; margin-bottom: 20px; } nav a { min-height: 44px; display: inline-flex; align-items: center; } nav a[aria-current] { font-weight: bold; text-decoration-thickness: 2px; }</style>
