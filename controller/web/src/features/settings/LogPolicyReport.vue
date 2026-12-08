<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { LogPolicyReport } from '../../data/log-policy'
defineProps<{ report: LogPolicyReport | null; state: string; title: string }>()
const { t, locale } = useI18n(), l = (key: string) => t(`features.settings.logPolicy.${key}`)
const number = (value: number | string) => BigInt(value).toLocaleString(locale.value)
const states = ['confirmed', 'pending', 'degraded', 'offline', 'unsupported', 'unavailable']
const debugStates = ['none', 'active', 'expired', 'stopped', 'restart_ended']
</script>
<template>
  <section class="runtime-report" :aria-label="title">
    <h3>{{ title }}</h3>
    <p>{{ l('state') }}: {{ states.includes(state) ? l('states.' + state) : l('unknown') }} · {{ state }}</p>
    <p v-if="!report">{{ l('notConfigured') }}</p>
    <template v-else>
      <p>{{ l('reportSource') }}: {{ l('sources.' + report.source) }} · {{ l('appliedRevision') }} {{ report.revision }}</p>
      <p>{{ l('reportedAt') }}: {{ report.observed_at }} · {{ l('staleView') }}</p>
      <dl>
        <dt>{{ l('baseAtRuntime') }}</dt><dd>{{ report.policy.level }}</dd>
        <dt>{{ l('effectiveLevel') }}</dt><dd>{{ report.effective_level }}</dd>
        <dt>{{ l('fileBytes') }}</dt><dd>{{ number(report.policy.file_bytes) }} B</dd>
        <dt>{{ l('files') }}</dt><dd>{{ number(report.policy.files) }}</dd>
        <dt>{{ l('retention') }}</dt><dd>{{ number(report.policy.retention_seconds) }} s</dd>
        <dt>{{ l('totalBytes') }}</dt><dd>{{ number(report.policy.total_bytes) }} B</dd>
        <dt>{{ l('debug') }}</dt><dd>{{ debugStates.includes(report.debug_state) ? l('debugStates.' + report.debug_state) : report.debug_state }}</dd>
        <dt>{{ l('debugUntil') }}</dt><dd>{{ report.debug_until || l('none') }}</dd>
        <dt>{{ l('writerState') }}</dt><dd>{{ report.logging.state }} · {{ l('dropped') }} {{ number(report.logging.dropped) }} <span v-if="report.logging.code">· {{ report.logging.code }}</span></dd>
      </dl>
    </template>
  </section>
</template>
<style scoped>.runtime-report { min-width: 0; } dl { display: grid; grid-template-columns: minmax(120px, 1fr) 2fr; gap: 8px; } dd { margin: 0; overflow-wrap: anywhere; } p { overflow-wrap: anywhere; line-height: 1.7; } @media(max-width: 600px) { dl { display: block; } dt { margin-top: 10px; font-weight: bold; } }</style>
