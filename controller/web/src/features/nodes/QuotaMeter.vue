<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { quotaPercent, type NodeQuota } from '../../data/traffic-quota'

const props = defineProps<{ quota: NodeQuota }>()
const { t, locale } = useI18n()
const label = (key: string) => t('features.nodes.quota.' + key)
const percent = computed(() => {
  const { policy, usage } = props.quota
  return policy && usage?.used_bytes ? quotaPercent(usage.used_bytes, policy.limit_bytes) : null
})
</script>
<template>
  <div v-if="quota.usage" class="meter" :class="quota.usage.status">
    <div class="line">
      <strong>{{ label(quota.usage.status) }}</strong>
      <span v-if="percent !== null">{{ new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(percent) }}%</span>
    </div>
    <progress v-if="percent !== null" :value="Math.min(100, percent)" max="100" :aria-label="label('title')" />
    <span v-if="percent !== null && quota.usage.sample_count < quota.usage.expected_samples" class="gap">{{ label('partial') }}</span>
  </div>
  <span v-else class="muted">{{ label('off') }}</span>
</template>
<style scoped>
.meter { --meter: var(--color-primary); min-width: 128px; font-size: 13px; font-variant-numeric: tabular-nums; }
.warning { --meter: var(--color-warning); }
.exhausted { --meter: var(--color-error); }
.unknown { --meter: var(--color-muted); }
.line { display: flex; justify-content: space-between; gap: 10px; color: var(--meter); }
progress { display: block; width: 100%; height: 7px; margin: 5px 0; border: none; border-radius: 6px; overflow: hidden; background: var(--color-bg); }
progress::-webkit-progress-bar { background: var(--color-bg); }
progress::-webkit-progress-value { background: var(--meter); }
progress::-moz-progress-bar { background: var(--meter); }
.gap { color: var(--color-warning); font-size: 12px; }
</style>
