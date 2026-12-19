<script setup lang="ts">
import { shallowRef } from 'vue'
import { useI18n } from 'vue-i18n'
import type { PinnedSocketWire } from '../../data/contracts'
import { useB10Action } from '../routes/live'
import LiveFeedback from '../routes/LiveFeedback.vue'
import { listenerPorts, transportName } from './listener'

const props = defineProps<{ nodeId: string }>()
const { t } = useI18n()
const label = (key: string) => t('features.routes.live.' + key)
const reader = useB10Action()
const sockets = shallowRef<PinnedSocketWire[]>()

function loadPorts() {
  sockets.value = undefined
  void reader.run(signal => reader.service.read.preparation(props.nodeId, signal), value => {
    if (value.node_id === props.nodeId) sockets.value = value.sockets
  })
}
function toggle(event: Event) {
  if ((event.target as HTMLDetailsElement).open) loadPorts()
  else reader.cancel()
}
</script>

<template>
  <details class="panel protocol-panel" @toggle="toggle">
    <summary>{{ label('nodeListeners') }}</summary>
    <div class="port-info">
      <span>{{ label('listenerHelp') }}</span>
      <button type="button" class="text-button" :disabled="reader.busy.value" @click="loadPorts">{{ label('refresh') }}</button>
    </div>
    <LiveFeedback :busy="reader.busy.value" :error="reader.error.value" />
    <p v-if="sockets && !sockets.length" class="muted">{{ label('noListeners') }}</p>
    <ul v-else-if="sockets?.length">
      <li v-for="s in sockets" :key="s.pin.id + '/' + s.pin.revision">
        <strong>{{ t('features.routes.protocols.' + s.protocol) }}</strong>
        <span>{{ transportName(s.spec.transport) }}</span>
        <code>{{ listenerPorts(s) }}</code>
      </li>
    </ul>
    <h3>{{ label('manualProtocols') }}</h3>
    <p>{{ label('protocolHint') }}</p>
    <code>PUT /api/v1/nodes/{{ nodeId }}/preparation</code>
  </details>
</template>

<style scoped>
.protocol-panel { overflow-wrap: anywhere; }
summary { font-weight: 600; }
.port-info, li { display: flex; align-items: center; gap: 6px 12px; flex-wrap: wrap; font-size: 13px; }
.port-info { margin-top: 10px; color: var(--color-muted); }
.port-info span { flex: 1 1 190px; }
ul { padding: 0; margin: 6px 0; }
li { padding: 10px 0; border-bottom: 1px solid var(--color-border); }
li strong { flex: 1 1 140px; }
li code { min-width: 11ch; text-align: right; }
h3 { margin: 18px 0 6px; font-size: 14px; }
p { font-size: 13px; color: var(--color-muted); }
</style>
