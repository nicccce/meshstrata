<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { displayReport, type ScriptRun } from '../../data/scripts'

const props = defineProps<{ run: ScriptRun; history: ScriptRun[] }>()
const { t, locale } = useI18n()
const l = (key: string) => t('features.activity.scripts.' + key)
const report = computed(() => displayReport(props.run))
const date = (n: number) => new Intl.DateTimeFormat(locale.value, { dateStyle: 'short', timeStyle: 'medium' }).format(n)
const trends = computed(() => {
  const past = props.history.filter(r => r.state === 'success' && r.started_at <= props.run.started_at && r.revision === props.run.revision)
    .reverse().map(r => ({ at: r.started_at, metrics: displayReport(r)?.metrics }))
  return report.value?.metrics.map(metric => {
    const points = past.flatMap(row => {
      const m = row.metrics?.find(item => item.label === metric.label && item.unit === metric.unit)
      return typeof m?.value === 'number' ? [{ value: m.value, at: row.at }] : []
    })
    if (points.length < 2 || props.run.state !== 'success') return
    const low = Math.min(...points.map(p => p.value)), high = Math.max(...points.map(p => p.value))
    if (!Number.isFinite(high - low)) return
    const path = points.map((p, i) => [i * 156 / (points.length - 1) + 2, high === low ? 17 : 31 - 28 * (p.value - low) / (high - low)].join(',')).join(' ')
    return { path, description: points.map(p => date(p.at) + ' · ' + p.value + ' ' + metric.unit).join('\n') }
  })
})
</script>
<template>
  <article class="output">
    <div class="info">
      <strong :class="run.state">{{ l(run.state) }}</strong>
      <span>{{ date(run.started_at) }} · {{ l(run.trigger) }} · r{{ run.revision }}</span>
      <span v-if="run.finished_at">{{ Math.max(0, run.finished_at - run.started_at) }} ms</span>
      <span v-if="run.exit_code !== null">{{ l('exit') }} {{ run.exit_code }}</span>
      <span v-if="run.synced" class="success">{{ l('synced') }}</span>
    </div>
    <p v-if="run.issue" role="alert" class="callout warning">{{ l('issues.' + run.issue) }}</p>
    <p v-if="run.truncated" class="callout warning">{{ l('truncated') }}</p>
    <template v-if="report">
      <div v-if="report.status || report.summary" class="brief">
        <b v-if="report.status" :class="report.status">{{ l(report.status) }}</b>
        <strong>{{ report.summary }}</strong>
      </div>
      <div class="metrics" v-if="report.metrics.length">
        <div v-for="(m, i) in report.metrics" :key="i" class="metric">
          <span class="muted">{{ m.label }}</span>
          <div><strong>{{ m.value }}</strong> {{ m.unit }}</div>
          <progress v-if="m.percent !== undefined" :value="m.percent" max="100" :aria-label="m.label" />
          <svg v-if="trends?.[i]" viewBox="0 0 160 34" role="img" :aria-label="l('trend')">
            <title>{{ trends[i]?.description }}</title>
            <polyline :points="trends[i]?.path" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" />
          </svg>
        </div>
      </div>
      <div class="table-scroll" v-if="report.table">
        <table>
          <thead><tr><th v-for="col in report.table.columns" :key="col">{{ col }}</th></tr></thead>
          <tbody><tr v-for="(row, i) in report.table.rows" :key="i"><td v-for="(cell, j) in row" :key="j">{{ cell }}</td></tr></tbody>
        </table>
      </div>
      <details><summary>{{ l('formatted') }}</summary><pre>{{ report.json }}</pre></details>
    </template>
    <details v-if="run.stdout" :open="!report"><summary>{{ l('stdout') }}</summary><pre>{{ run.stdout }}</pre></details>
    <details v-if="run.stderr" open><summary>{{ l('stderr') }}</summary><pre>{{ run.stderr }}</pre></details>
    <p v-if="run.finished_at && !run.stdout && !run.stderr" class="muted">{{ l('noOutput') }}</p>
  </article>
</template>
<style scoped>
.info, .brief { display:flex; flex-wrap:wrap; gap:6px 14px; align-items:center; }
.info { font-size:13px; color:var(--color-muted); }
.brief { margin:16px 0; }
.success,.ok { color:var(--color-success); }
.warning,.interrupted,.timeout { color:var(--color-warning); }
.error,.failed { color:var(--color-error); }
.metrics { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(170px,100%),1fr)); gap:12px; margin:12px 0; }
.metric { border:1px solid var(--color-border); background:#fbfafd; padding:12px 16px; border-radius:12px; min-width:0; }
.metric strong { font-weight:650; font-size:22px; font-variant-numeric:tabular-nums; }
progress,svg { display:block; margin-top:6px; width:100%; height:9px; color:var(--color-primary); }
svg { height:38px; }
pre { margin:0; padding:14px; background:#22212e; color:#f6f5fa; border-radius:9px; max-height:360px; overflow:auto; }
table { width:100%; border-collapse:collapse; margin-bottom:10px; }
th,td { text-align:left; border-bottom:1px solid var(--color-border); padding:8px 12px; min-width:90px; }
th { background:var(--color-bg); }
details { margin:8px 0; }
</style>
