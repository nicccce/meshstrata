<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { pageLocation } from '../../app/router'
import PageHeader from '../../components/PageHeader.vue'

const route = useRoute(), { t } = useI18n()
const section = computed(() =>
  route.query.section === 'logs' ? 'logs' : route.query.section === 'location' ? 'location' : 'general'
)
const General = defineAsyncComponent(() => import('./LiveGeneralSettings.vue'))
const Location = defineAsyncComponent(() => import('./LiveLocationSettings.vue'))
const Logs = defineAsyncComponent(() => import('./LiveLogPolicySettings.vue'))
</script>
<template>
  <div class="live-settings">
    <PageHeader :title="t('features.settings.SettingsPage.title')" :goal="t('features.settings.SettingsPage.goal')" />
    <nav class="tabs-bar" :aria-label="t('features.settings.section')">
      <RouterLink :to="pageLocation('settings', {}, { section: 'general' })" :aria-current="section === 'general' ? 'page' : undefined">{{ t('features.settings.sections.general') }}</RouterLink>
      <RouterLink :to="pageLocation('settings', {}, { section: 'location' })" :aria-current="section === 'location' ? 'page' : undefined">{{ t('features.settings.sections.location') }}</RouterLink>
      <RouterLink :to="pageLocation('settings', {}, { section: 'logs' })" :aria-current="section === 'logs' ? 'page' : undefined">{{ t('features.settings.sections.logs') }}</RouterLink>
    </nav>
    <Logs v-if="section === 'logs'" />
    <Location v-else-if="section === 'location'" />
    <General v-else />
  </div>
</template>
<style scoped>
.tabs-bar { margin-bottom: 20px; }
.tabs-bar a[aria-current="page"] { background: white; color: var(--color-primary); font-weight: 600; box-shadow: 0 1px 4px #1f172712; border-radius: 9px; text-decoration: none; }
</style>
