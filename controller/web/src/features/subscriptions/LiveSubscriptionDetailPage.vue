<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import type { PinWire, SubscriptionPreviewWire, SubscriptionWire } from '../../data/contracts'
import { useB11, useCursor, useIntent } from '../../data/b11/ui'
import { authorization, createLinkLease, operationTasks, toUTC } from '../../data/b11/state'
import { APIError } from '../../data/errors'
import { subscriptionFile } from '../../data/http'
import LiveFrame from './LiveFrame.vue'
import LivePin from './LivePin.vue'
import LivePager from './LivePager.vue'
import LiveSubscriptionUsage from './LiveSubscriptionUsage.vue'
const ui=useB11(), { b,l,date,busy,error,notice }=ui, route=useRoute(), id=String(route.params.subscriptionId)
const sub=shallowRef<SubscriptionWire>(), preview=shallowRef<SubscriptionPreviewWire>(), expiry=ref(''), confirmation=ref(false), kind=ref<'renew'|'reset'|'delete'|'adopt'>()
const profile=shallowRef<PinWire>(), action=useIntent(ui), original=shallowRef<{ revision:number; tasks:string[] }>()
const profiles=useCursor(ui,(cursor,signal)=>b.profiles({cursor,limit:25},signal))
watch(error,e=>{if(e?.status===409) confirmation.value=false})
const lease=createLinkLease(ui.scope.signal), manual=ref(false), manualInput=ref<HTMLTextAreaElement>()
let manualTimer: ReturnType<typeof setTimeout> | undefined
function closeLink() { lease.clear(); manual.value=false; if(manualInput.value) manualInput.value.value=''; clearTimeout(manualTimer) }
ui.scope.signal.addEventListener('abort',closeLink,{once:true}); onBeforeUnmount(()=>{closeLink();lease.dispose()})
const secureOrigin=computed(()=>window.location.protocol==='https:' ? window.location.origin : '')
async function load() {
  const value=await ui.run(signal=>b.subscription(id,signal))
  if(value) { confirmation.value=false; sub.value=value; for(const taskID of operationTasks(value)) ui.context.references.remember(taskID,{kind:'subscription',id:value.id}) }
}
async function copy() {
  closeLink()
  const result=await ui.run(signal=>lease.copy(()=>b.copyLink(id,secureOrigin.value,signal),text=>navigator.clipboard.writeText(text)))
  if(result==='copied') ui.notice.value=l('copied')
  if(result==='manual') { manual.value=true; manualTimer=setTimeout(closeLink,60000) }
}
async function download() {
  closeLink()
  const file = await ui.run(async signal => {
    const link = await b.copyLink(id,secureOrigin.value,signal)
    return subscriptionFile(secureOrigin.value,link,signal)
  })
  if (!file || ui.scope.signal.aborted) return
  const url = URL.createObjectURL(file), anchor = document.createElement('a')
  anchor.href = url
  anchor.download = 'meshstrata-' + id + '.yaml'
  anchor.click()
  setTimeout(() => URL.revokeObjectURL(url),10000)
  notice.value = l('fileReady')
}
function fillManual(element: unknown) { if(element instanceof HTMLTextAreaElement) { manualInput.value=element; element.value=lease.value } }
function choose(value: typeof kind.value) { closeLink(); kind.value=value; confirmation.value=false; preview.value=undefined }
async function submit() {
  const value=sub.value
  if(!value || !kind.value || !confirmation.value) { ui.error.value=new APIError({code:'CONFIRMATION_REQUIRED'}); return }
  let newExpiry=''
  if(kind.value==='renew') { try { newExpiry=toUTC(expiry.value); if(Date.parse(newExpiry)<=Math.max(Date.now(),Date.parse(value.expires_at))) throw new Error() } catch { ui.notice.value=l('expiryInvalid'); return } }
  const selected=kind.value
  await action.submit(()=> selected==='delete' ? b.deleteIntent(value) : selected==='reset' ? b.resetTokenIntent(value) : selected==='renew' ? b.renewIntent(value,newExpiry) : b.profileAdoptionIntent(value,profile.value!),result=>{
    if(selected==='delete') original.value={revision:result.revision,tasks:operationTasks(value)}
    sub.value={...value,...result}; kind.value=undefined; confirmation.value=false; void load()
  })
}
async function showPreview() { if(sub.value) preview.value=await ui.run(signal=>b.preview(sub.value!,signal)) }
onMounted(load)
</script>
<template><LiveFrame :title="sub?.name || l('subscriptions')" :busy="busy" :error="error" :notice="notice">
  <div class="bar"><RouterLink :to="{name:'subscriptions'}">{{ l('back') }}</RouterLink><button :disabled="busy" @click="load">{{ l('load') }}</button><RouterLink v-if="sub && !sub.revoked_at" :to="{name:'subscription-edit',params:{subscriptionId:id}}">{{ l('edit') }}</RouterLink></div>
  <template v-if="sub"><code>{{ sub.id }} / {{ sub.revision }}</code><dl><dt>{{ l('authorization') }}</dt><dd>{{ l(authorization(sub)) }}</dd><dt>{{ l('expiry') }}</dt><dd>{{ date(sub.expires_at) }} · {{ sub.expires_at }}</dd><dt>{{ l('sync') }}</dt><dd>{{ sub.sync }}</dd><dt>{{ l('desired') }}</dt><dd>{{ sub.desired_revision }}</dd><dt>{{ l('confirmed') }}</dt><dd>{{ sub.confirmed_revision ?? l('none') }}</dd><dt>{{ l('profile') }}</dt><dd><LivePin :pin="sub.profile" /></dd></dl>
  <p>{{ l('origin') }}</p><p v-if="!secureOrigin">{{ l('copyUnavailable') }}</p>
  <div class="bar"><button :disabled="busy || !secureOrigin || authorization(sub)!=='active'" @click="copy">{{ l('copy') }}</button><button :disabled="busy || !secureOrigin || authorization(sub)!=='active' || sub.sync!=='confirmed'" @click="download">{{ l('export') }}</button><button :disabled="busy || authorization(sub)!=='active'" @click="showPreview">{{ l('preview') }}</button></div>
  <div v-if="manual" class="card"><p>{{ l('manual') }}</p><textarea :ref="fillManual" readonly :aria-label="l('copy')" autocomplete="off" spellcheck="false" /><button @click="closeLink">{{ l('close') }}</button></div>
  <p>{{ l('fileHelp') }}</p>
  <article v-if="preview" class="card"><h2>{{ l('preview') }}</h2><pre>{{ JSON.stringify(preview,null,2) }}</pre></article>
  <h2>{{ l('entries') }}</h2><article v-for="entry in sub.entries" :key="entry.id" class="card"><h3>{{ entry.name }}</h3><dl><dt>ID</dt><dd><code>{{ entry.id }}</code></dd><dt>{{ l('entries') }}</dt><dd><code>{{ entry.identity_id }}</code></dd><dt>{{ l('generation') }}</dt><dd>{{ entry.generation }}</dd><dt>{{ l('routes') }}</dt><dd><LivePin :pin="entry.route" /></dd><dt>{{ l('endpoint') }}</dt><dd>{{ entry.protocol ?? l('none') }} · {{ entry.host ?? l('none') }}:{{ entry.port ?? l('none') }}</dd><dt>{{ l('sync') }}</dt><dd>{{ entry.sync }}</dd><dt>{{ l('cleanup') }}</dt><dd>{{ entry.cleanup }}</dd><dt>{{ l('expiry') }}</dt><dd>{{ date(entry.expires_at) }} · {{ entry.expires_at }}</dd><dt>{{ l('revokedAt') }}</dt><dd>{{ entry.revoked_at ?? l('none') }}</dd></dl></article>
  <p>{{ l('cleanupHint') }}</p><h2>{{ l('operations') }}</h2>
  <p v-if="original">{{ l('deleteHint') }} · {{ original.revision }}</p>
  <article v-for="(op,i) in sub.operations" :key="i" class="card"><code>{{ op.entry_id }} / {{ op.generation }}</code><p>{{ l('state') }}: {{ op.state }} · {{ l('cleanup') }}: {{ op.cleanup }}</p><p v-if="op.task_id">{{ l('original') }}: <RouterLink :to="{name:'release-detail',params:{releaseId:op.task_id}}">{{ op.task_id }}</RouterLink></p><p v-if="op.cleanup_task_id">{{ l('later') }}: <RouterLink :to="{name:'release-detail',params:{releaseId:op.cleanup_task_id}}">{{ op.cleanup_task_id }}</RouterLink></p></article>
  <div v-if="!sub.revoked_at && !action.pending.value" class="bar"><button :disabled="busy" @click="choose('reset')">{{ l('reset') }}</button><button :disabled="busy" @click="choose('renew')">{{ l('renew') }}</button><button :disabled="busy" @click="choose('delete')">{{ l('delete') }}</button><button :disabled="busy" @click="choose('adopt');profiles.load()">{{ l('adopt') }}</button></div>
  <fieldset v-if="kind && !action.pending.value" :disabled="busy"><p>{{ l(kind==='adopt'?'adoptHint':`${kind}Hint`) }}</p><label v-if="kind==='renew'">{{ l('expiry') }}<input v-model="expiry" type="datetime-local"></label>
    <template v-if="kind==='adopt'"><article v-for="p in profiles.data.value?.items" :key="p.pin.id" class="card"><button @click="profile=p.pin">{{ l('select') }} {{ p.name }}</button><LivePin :pin="p.pin" /></article><LivePager :page="profiles.number.value" :previous="profiles.previous.value" :next="!!profiles.data.value?.next_cursor" :busy="busy" @next="profiles.next" @previous="profiles.back" @refresh="profiles.refresh" /><LivePin v-if="profile" :pin="profile" /></template>
    <label><input v-model="confirmation" type="checkbox">{{ l('confirmAction') }}</label><button :disabled="!confirmation || (kind==='adopt' && !profile)" @click="submit">{{ l('confirm') }}</button>
  </fieldset><button v-if="action.replayable.value" :disabled="busy" @click="action.replay">{{ l('replay') }}</button>
  <LiveSubscriptionUsage :key="sub.id" :subscription="sub" />
  <p>{{ l('unavailable') }}</p></template>
</LiveFrame></template>
