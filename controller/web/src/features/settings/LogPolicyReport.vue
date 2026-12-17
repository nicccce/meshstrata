<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { LogPolicyReport } from '../../data/log-policy'
import { useFormat } from '../../composables/useFormat'
import StatusBadge from '../../components/StatusBadge.vue'

defineProps<{ report: LogPolicyReport | null; state: string; title: string }>()
const { t, locale } = useI18n()
const { bytes, date } = useFormat()
const l = (key: string) => t(`features.settings.logPolicy.${key}`)

const number = (value: number | string) => BigInt(value).toLocaleString(locale.value)
const daysLabel = (seconds: number) => `${Number((seconds / 86400).toFixed(2))} d`
const states = ['confirmed', 'pending', 'degraded', 'offline', 'unsupported', 'unavailable']
const debugStates = ['none', 'active', 'expired', 'stopped', 'restart_ended']
</script>
<template>
  <section class="runtime-report" :aria-label="title">
    <div class="rep-head">
      <h3>{{ title }}</h3>
      <StatusBadge :status="state" :label="states.includes(state) ? l('states.' + state) : l('unknown')" />
    </div>
    <p v-if="!report" class="muted">{{ l('notConfigured') }}</p>
    <template v-else>
      <p class="muted">{{ l('reportSource') }}: {{ l('sources.' + report.source) }} · r{{ report.revision }} · {{ l('reportedAt') }}: {{ date(report.observed_at) }}</p>
      <dl class="facts">
        <div><dt>{{ l('baseAtRuntime') }}</dt><dd>{{ report.policy.level }}</dd></div>
        <div><dt>{{ l('effectiveLevel') }}</dt><dd>{{ report.effective_level }}</dd></div>
        <div><dt>{{ l('fileMiB') }}</dt><dd>{{ bytes(report.policy.file_bytes) }}</dd></div>
        <div><dt>{{ l('files') }}</dt><dd>{{ number(report.policy.files) }}</dd></div>
        <div><dt>{{ l('totalMiB') }}</dt><dd>{{ bytes(report.policy.total_bytes) }}</dd></div>
        <div><dt>{{ l('retentionDays') }}</dt><dd>{{ daysLabel(report.policy.retention_seconds) }}</dd></div>
        <div><dt>{{ l('debug') }}</dt><dd>{{ debugStates.includes(report.debug_state) ? l('debugStates.' + report.debug_state) : report.debug_state }}</dd></div>
        <div><dt>{{ l('debugUntil') }}</dt><dd>{{ report.debug_until ? date(report.debug_until) : l('none') }}</dd></div>
        <div><dt>{{ l('writerState') }}</dt><dd>{{ report.logging.state }} · {{ l('dropped') }} {{ number(report.logging.dropped) }} <span v-if="report.logging.code">· {{ report.logging.code }}</span></dd></div>
      </dl>
    </template>
  </section>
</template>
<style scoped>
.runtime-report { min-width: 0; padding: 14px; border: 1px solid var(--color-border); border-radius: var(--radius-md); background: var(--color-surface-subtle); margin-top: 10px; }
.rep-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 6px; }
.rep-head h3 { margin: 0; font-size: 16px; }
.facts { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 10px; margin-top: 10px; }
.facts dd { margin: 3px 0 0; overflow-wrap: anywhere; font-weight: 550; }
p { overflow-wrap: anywhere; line-height: 1.6; }
</style>
