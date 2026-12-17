<script setup lang="ts">
import { computed, onMounted, ref, shallowRef } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import type { TaskWire } from '../../data/contracts'
import { useB11, useIntent } from '../../data/b11/ui'
import { taskActionAllowed } from '../../data/b11'
import { followTask } from '../../data/b11/state'
import LiveFrame from '../subscriptions/LiveFrame.vue'
import LiveTaskSource from './LiveTaskSource.vue'
import StatusBadge from '../../components/StatusBadge.vue'
import Icon from '../../components/Icon.vue'

const ui = useB11(), { b, l, date, busy, error, notice } = ui, route = useRoute(), router = useRouter(), id = String(route.params.releaseId)
const { t, te } = useI18n()
const task = shallowRef<TaskWire>(), confirmation = ref(false), selected = ref<'retry' | 'cancel'>(), action = useIntent(ui), following = ref(false)
let tracking: AbortController | undefined

const canRetry = computed(() => task.value && taskActionAllowed(task.value, 'retry'))
const canCancel = computed(() => task.value && taskActionAllowed(task.value, 'cancel'))
const taskKindLabel = (kind: string) => te(`features.activity.kinds.${kind}`) ? t(`features.activity.kinds.${kind}`) : kind
const taskStateLabel = (state: string) => te(`features.activity.states.${state}`) ? t(`features.activity.states.${state}`) : state

async function load() {
  const value = await ui.run(signal => b.task(id, signal))
  if (value) { task.value = value; confirmation.value = false }
}
async function follow() {
  tracking = new AbortController(); following.value = true
  await ui.run(signal => followTask(async pollSignal => {
    const value = await b.task(id, pollSignal)
    if (!pollSignal.aborted) task.value = value
    return value
  }, AbortSignal.any([signal, tracking!.signal])))
  following.value = false; confirmation.value = false
}
function stop() { tracking?.abort(); ui.notice.value = l('cancelled') }
function submit() {
  const source = task.value; if (!source || !selected.value || !confirmation.value) return
  void action.submit(() => b.taskActionIntent(source, selected.value!), result => {
    const reference = ui.context.references.source(source)
    if (reference) ui.context.references.remember(result.task_id, reference)
    selected.value = undefined; confirmation.value = false
    if (result.task_id === id) void load()
    else void router.push({ name: 'release-detail', params: { releaseId: result.task_id } })
  })
}
onMounted(load)
</script>
<template>
  <LiveFrame :title="task ? taskKindLabel(task.kind) : l('tasks')" :busy="busy" :error="error" :notice="notice">
    <template #actions>
      <RouterLink :to="{ name: 'activity' }">← {{ l('back') }}</RouterLink>
      <button type="button" :disabled="busy" @click="load"><Icon name="refresh" :size="15" /> {{ l('load') }}</button>
      <button type="button" :disabled="busy" @click="follow">{{ l('follow') }}</button>
      <button v-if="following" type="button" @click="stop">{{ l('stop') }}</button>
    </template>

    <template v-if="task">
      <section class="panel">
        <div class="task-head">
          <div class="task-title">
            <StatusBadge :status="task.state" :label="taskStateLabel(task.state)" />
            <span class="muted">r{{ task.revision }}</span>
          </div>
          <code class="code-pill">{{ task.id }}</code>
        </div>
        <p class="muted">{{ l('taskHint') }}</p>
        <dl class="facts">
          <div><dt>{{ l('subject') }}</dt><dd><LiveTaskSource :task="task" /></dd></div>
          <div><dt>{{ l('created') }}</dt><dd>{{ date(task.created_at) }}</dd></div>
          <div><dt>{{ l('deadline') }}</dt><dd>{{ date(task.deadline) }}</dd></div>
        </dl>
      </section>

      <div class="node-list">
        <article v-for="node in task.nodes" :key="node.node_id" class="panel node-card">
          <div class="task-head">
            <h3><RouterLink :to="{ name: 'node-detail', params: { nodeId: node.node_id } }">{{ l('node') }} · {{ node.node_id }}</RouterLink></h3>
            <StatusBadge :status="node.verification" />
          </div>
          <dl class="facts">
            <div><dt>{{ l('applied') }}</dt><dd>{{ l(node.applied ? 'checked' : 'unchecked') }}</dd></div>
            <div><dt>{{ l('verified') }}</dt><dd>{{ taskStateLabel(node.verification) }}</dd></div>
            <div><dt>{{ l('rollback') }}</dt><dd>{{ node.rollback }}</dd></div>
            <div><dt>{{ l('cleanup') }}</dt><dd>{{ node.cleanup }}</dd></div>
            <div><dt>{{ l('confirmed') }}</dt><dd>{{ node.confirmed_at ? date(node.confirmed_at) : l('none') }}</dd></div>
            <div><dt>{{ l('target') }}</dt><dd>r{{ node.target_revision }} <code class="pin">{{ node.target_digest }}</code></dd></div>
          </dl>
          <p v-if="node.issue" class="callout danger" role="alert">{{ node.issue.code }}</p>
        </article>
      </div>

      <section v-if="canRetry || canCancel" class="panel">
        <p class="muted">{{ l('actionHint') }}</p>
        <div class="bar">
          <button v-if="canRetry" type="button" :disabled="busy || action.pending.value" @click="selected = 'retry'; confirmation = false">{{ l('retry') }}</button>
          <button v-if="canCancel" type="button" class="danger-btn" :disabled="busy || action.pending.value" @click="selected = 'cancel'; confirmation = false">{{ l('cancelTask') }}</button>
        </div>
        <fieldset v-if="selected" class="confirm-box" :disabled="busy || action.pending.value">
          <p>{{ l(selected === 'retry' ? 'retry' : 'cancelTask') }}: {{ task.id }} (r{{ task.revision }})</p>
          <label class="inline-check"><input v-model="confirmation" type="checkbox" /> {{ l('confirmAction') }}</label>
          <button type="button" class="primary" :disabled="!confirmation" @click="submit">{{ l('confirm') }}</button>
        </fieldset>
        <button v-if="action.replayable.value" type="button" :disabled="busy" @click="action.replay">{{ l('replay') }}</button>
      </section>
    </template>
  </LiveFrame>
</template>
<script lang="ts">
export default {}
</script>
<style scoped>
.task-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 10px; }
.task-head h3 { margin: 0; font-size: 16px; }
.task-title { display: flex; align-items: center; gap: 10px; }
.facts { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; margin-top: 10px; }
.facts dd { margin: 4px 0 0; overflow-wrap: anywhere; }
.node-list { display: grid; gap: 12px; }
.node-card { margin-bottom: 0; }
.pin { font-family: ui-monospace, monospace; font-size: 12px; }
.confirm-box { border: 0; border-top: 1px solid var(--color-border); padding: 14px 0 0; margin-top: 12px; display: grid; gap: 10px; justify-items: start; }
.inline-check { display: inline-flex; align-items: center; gap: 8px; cursor: pointer; }
</style>
