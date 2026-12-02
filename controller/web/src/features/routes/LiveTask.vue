<script setup lang="ts">
import { shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import type { TaskWire } from '../../data/contracts'
import { pollUntil } from '../../data/operations'
import { taskLocation } from '../../data/task-references'
import { useB10Action } from './live'
import LiveFeedback from './LiveFeedback.vue'
const props = defineProps<{ taskId: string; routeId: string }>()
const emit = defineEmits<{ refreshed: [] }>()
const { t } = useI18n(), a = useB10Action(), task = shallowRef<TaskWire>()
const label = (key: string) => t(`features.routes.live.${key}`)
function refresh(follow = false) {
  void a.run(async signal => {
    const query = async (s: AbortSignal) => { const value = await a.service.read.task(props.taskId,s); if (!s.aborted) task.value = value; return value }
    return follow ? pollUntil({ signal, query, done: v => !['queued','running'].includes(v.state), budgetMs: 60000, maxAttempts: 30, intervalMs: 2000 }) : query(signal)
  },() => emit('refreshed'))
}
watch(() => props.taskId,() => { task.value = undefined; refresh() },{ immediate: true })
</script>
<template><section class="panel"><h2>{{ label('task') }}</h2><RouterLink :to="taskLocation(taskId)">{{ taskId }}</RouterLink> · <RouterLink :to="{name:'route-detail',params:{routeId}}">{{ label('source') }}</RouterLink><p>{{ label('taskWarning') }}</p><div class="actions"><button :disabled="a.busy.value" @click="refresh()">{{ label('refresh') }}</button><button :disabled="a.busy.value" @click="refresh(true)">{{ label('follow') }}</button><button :disabled="!a.busy.value" @click="a.cancel">{{ label('stop') }}</button></div><LiveFeedback :busy="a.busy.value" :error="a.error.value" /><template v-if="task"><p>{{ label('state') }}: {{ label(task.state) }}</p><article v-for="node in task.nodes" :key="node.node_id"><p>{{ node.node_id }} · r{{ node.target_revision }}</p><p>{{ label('applied') }}: {{ label(String(node.applied)) }} · {{ label('verification') }}: {{ label(node.verification) }} · {{ label('rollback') }}: {{ label(node.rollback) }} · {{ label('cleanup') }}: {{ label(node.cleanup) }}</p><p v-if="node.issue">{{ node.issue.code }}</p></article></template><p>{{ label('cleanupUnknown') }}</p></section></template>
<style scoped>.panel{min-width:0;overflow-wrap:anywhere}.actions{display:flex;flex-wrap:wrap;gap:8px}button{min-height:44px}article{border-top:1px solid #ddd}</style>
