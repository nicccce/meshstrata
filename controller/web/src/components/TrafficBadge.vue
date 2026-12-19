<script setup lang="ts">
import { useI18n } from 'vue-i18n'
defineProps<{ udp: boolean | undefined }>()
const { t } = useI18n()
</script>

<template>
  <span class="traffic-badge" :class="{ enabled: udp }">
    {{ t('features.routes.live.' + (udp === undefined ? 'trafficUnknown' : udp ? 'trafficBoth' : 'trafficTCP')) }}
  </span>
</template>

<style scoped>
.traffic-badge {
  display: inline-flex; align-items: center; width: fit-content; white-space: nowrap;
  font-size: 12px; font-weight: 600; line-height: 20px; border-radius: 6px; padding: 2px 8px;
  color: #565468; background: #f2f1f7;
}
.enabled { color: #00665e; background: #e3f5f2; }
</style>
