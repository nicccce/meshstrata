<script setup lang="ts">
import { computed, onMounted, ref, shallowRef } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import type { TaskWire } from '../../data/contracts'
import { useB11, useIntent } from '../../data/b11/ui'
import { taskActionAllowed } from '../../data/b11'
import { followTask } from '../../data/b11/state'
import LiveFrame from '../subscriptions/LiveFrame.vue'
import LiveTaskSource from './LiveTaskSource.vue'
const ui=useB11(),{b,l,date,busy,error,notice}=ui,route=useRoute(),router=useRouter(),id=String(route.params.releaseId)
const task=shallowRef<TaskWire>(),confirmation=ref(false), selected=ref<'retry'|'cancel'>(),action=useIntent(ui),following=ref(false)
let tracking:AbortController|undefined
const canRetry=computed(()=>task.value && taskActionAllowed(task.value,'retry')),canCancel=computed(()=>task.value && taskActionAllowed(task.value,'cancel'))
async function load(){ const value=await ui.run(signal=>b.task(id,signal));if(value){task.value=value;confirmation.value=false} }
async function follow(){
  tracking=new AbortController();following.value=true
  await ui.run(signal=>followTask(async pollSignal=>{ const value=await b.task(id,pollSignal);if(!pollSignal.aborted) task.value=value; return value },AbortSignal.any([signal,tracking!.signal])))
  following.value=false; confirmation.value=false
}
function stop(){tracking?.abort();ui.notice.value=l('cancelled')}
function submit(){const source=task.value;if(!source || !selected.value || !confirmation.value)return
  void action.submit(()=>b.taskActionIntent(source,selected.value!),result=>{
    const reference=ui.context.references.source(source);if(reference)ui.context.references.remember(result.task_id,reference)
    selected.value=undefined;confirmation.value=false
    if(result.task_id===id)void load();else void router.push({name:'release-detail',params:{releaseId:result.task_id}})
  })
}
onMounted(load)
</script>
<template><LiveFrame :title="l('tasks')" :busy="busy" :error="error" :notice="notice"><RouterLink :to="{name:'activity'}">{{ l('back') }}</RouterLink><p>{{ l('taskHint') }}</p><p>{{ l('navigation') }}</p><div class="bar"><button :disabled="busy" @click="load">{{ l('load') }}</button><button :disabled="busy" @click="follow">{{ l('follow') }}</button><button v-if="following" @click="stop">{{ l('stop') }}</button></div>
<template v-if="task"><h2>{{ task.kind }} · {{ task.state }}</h2><code>{{ task.id }} / {{ task.revision }}</code><dl><dt>{{ l('subject') }}</dt><dd><LiveTaskSource :task="task" /></dd><dt>{{ l('created') }}</dt><dd>{{ task.created_at }}</dd><dt>{{ l('deadline') }}</dt><dd>{{ task.deadline }}</dd></dl>
<article v-for="node in task.nodes" :key="node.node_id" class="card"><h3>{{ l('node') }} <RouterLink :to="{name:'node-detail',params:{nodeId:node.node_id}}">{{ node.node_id }}</RouterLink></h3><dl><dt>{{ l('target') }}</dt><dd>{{ node.target_revision }} / <code>{{ node.target_digest }}</code></dd><dt>{{ l('applied') }}</dt><dd>{{ l(node.applied?'checked':'unchecked') }}</dd><dt>{{ l('verified') }}</dt><dd>{{ node.verification }}</dd><dt>{{ l('rollback') }}</dt><dd>{{ node.rollback }}</dd><dt>{{ l('cleanup') }}</dt><dd>{{ node.cleanup }}</dd><dt>{{ l('confirmed') }}</dt><dd>{{ node.confirmed_at ?? l('none') }}</dd></dl><p v-if="node.issue" role="alert">{{ node.issue.code }}</p></article>
<p>{{ l('cleanupHint') }}</p><p>{{ l('actionHint') }}</p><div class="bar"><button :disabled="busy || !canRetry || action.pending.value" @click="selected='retry';confirmation=false">{{ l('retry') }}</button><button :disabled="busy || !canCancel || action.pending.value" @click="selected='cancel';confirmation=false">{{ l('cancelTask') }}</button></div><fieldset v-if="selected" :disabled="busy || action.pending.value"><p>{{ l(selected==='retry'?'retry':'cancelTask') }}: {{ task.id }} / {{ task.revision }}</p><label><input v-model="confirmation" type="checkbox">{{ l('confirmAction') }}</label><button :disabled="!confirmation" @click="submit">{{ l('confirm') }}</button></fieldset><button v-if="action.replayable.value" :disabled="busy" @click="action.replay">{{ l('replay') }}</button></template><p>{{ l('unavailable') }}</p></LiveFrame></template>
