<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { ResourceSnapshot, ResourceMetric } from '../../data/resource-snapshot'
import { resourceBytes,resourceNumber } from '../../data/resource-snapshot'
defineProps<{snapshot:ResourceSnapshot}>()
const {t,locale}=useI18n(),l=(key:string)=>t(`features.nodes.resources.${key}`)
const bytes=(value:string|null)=>resourceBytes(value,locale.value)??l('unavailable')
const percent=(value:number|null)=>resourceNumber(value,locale.value,'%')??l('unavailable')
const rate=(value:number|null)=>resourceNumber(value,locale.value,' B/s')??l('unavailable')
const state=(metric:ResourceMetric)=>l('availability.'+metric.state)
</script>
<template>
<div class="resource-snapshot">
<p>{{ l('snapshotState') }}: {{ state(snapshot) }} <span v-if="snapshot.reason">· {{ snapshot.reason }}</span></p>
<p>{{ l('sampleTime') }}: {{ snapshot.started_at }} → {{ snapshot.finished_at }}<br>{{ l('window') }}: {{ snapshot.interval.elapsed_ms }} ms</p>
<div class="metrics">
<section :aria-label="l('cpu')"><h3>{{ l('cpu') }} · {{ state(snapshot.cpu) }}</h3><p v-if="snapshot.cpu.reason">{{ snapshot.cpu.reason }}</p><dl><dt>{{ l('cpuUsage') }}</dt><dd>{{ percent(snapshot.cpu.usage_percent) }}</dd><dt>{{ l('logicalCPUs') }}</dt><dd>{{ snapshot.cpu.logical_cpus??l('unavailable') }}</dd></dl><p>{{ l('cpuScope') }}</p><small>{{ snapshot.scope.cpu }}</small></section>
<section :aria-label="l('memory')"><h3>{{ l('memory') }} · {{ state(snapshot.memory) }}</h3><p v-if="snapshot.memory.reason">{{ snapshot.memory.reason }}</p><dl><dt>{{ l('total') }}</dt><dd>{{ bytes(snapshot.memory.total_bytes) }}</dd><dt>{{ l('used') }}</dt><dd>{{ bytes(snapshot.memory.used_bytes) }} · {{ percent(snapshot.memory.used_percent) }}</dd><dt>{{ l('available') }}</dt><dd>{{ bytes(snapshot.memory.available_bytes) }}</dd></dl><p>{{ l('memoryScope') }}</p><small>{{ snapshot.memory.measured_at }} · {{ snapshot.scope.memory }}</small></section>
<section :aria-label="l('disk')"><h3>{{ l('disk') }} · {{ state(snapshot.disk) }}</h3><p v-if="snapshot.disk.reason">{{ snapshot.disk.reason }}</p><dl><dt>{{ l('total') }}</dt><dd>{{ bytes(snapshot.disk.total_bytes) }}</dd><dt>{{ l('used') }}</dt><dd>{{ bytes(snapshot.disk.used_bytes) }} · {{ percent(snapshot.disk.used_percent) }}</dd><dt>{{ l('available') }}</dt><dd>{{ bytes(snapshot.disk.available_bytes) }}</dd></dl><p>{{ l('diskScope') }}</p><small>{{ snapshot.disk.measured_at }} · {{ snapshot.scope.disk }}</small></section>
</div>
<section :aria-label="l('network')"><h3>{{ l('network') }} · {{ state(snapshot.network) }}</h3><p v-if="snapshot.network.reason">{{ snapshot.network.reason }}</p><p>{{ l('networkScope') }}</p><p>{{ snapshot.scope.network }}</p><p v-if="!snapshot.network.interfaces.length">{{ l('noInterfaces') }}</p><div class="table-scroll" v-else><table><thead><tr><th>{{ l('interface') }}</th><th>{{ l('metricState') }}</th><th>{{ l('rxRate') }}</th><th>{{ l('txRate') }}</th></tr></thead><tbody><tr v-for="iface in snapshot.network.interfaces" :key="iface.index+':'+iface.name"><th scope="row">{{ iface.name }}<small>#{{ iface.index }}</small></th><td>{{ state(iface) }}<small v-if="iface.reason">{{ iface.reason }}</small></td><td>{{ rate(iface.rx_bytes_per_second) }}</td><td>{{ rate(iface.tx_bytes_per_second) }}</td></tr></tbody></table></div></section>
</div>
</template>
<style scoped>.metrics{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:18px}section{min-width:0}p,small,dd{overflow-wrap:anywhere;line-height:1.6}dl{display:grid;grid-template-columns:minmax(90px,1fr) 2fr;gap:8px}dd{margin:0}table{width:100%;border-collapse:collapse;text-align:left;min-width:540px}td,th{padding:10px;border-bottom:1px solid var(--color-border);overflow-wrap:anywhere}small{display:block;color:var(--color-muted)}@media(max-width:850px){.metrics{grid-template-columns:1fr}}</style>
