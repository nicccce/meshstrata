<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import type { PinWire, SubscriptionPreviewWire, SubscriptionWire } from '../../data/contracts'
import { useB11, useCursor, useIntent } from '../../data/b11/ui'
import { authorization, createLinkLease, operationTasks, toLocal, toUTC } from '../../data/b11/state'
import { APIError } from '../../data/errors'
import { subscriptionFile } from '../../data/http'
import { pollUntil } from '../../data/operations'
import LiveFrame from './LiveFrame.vue'
import LivePin from './LivePin.vue'
import LivePager from './LivePager.vue'
import LiveSubscriptionUsage from './LiveSubscriptionUsage.vue'
const ui=useB11(), { b,l,date,busy,error,notice }=ui, route=useRoute(), id=String(route.params.subscriptionId)
const sub=shallowRef<SubscriptionWire>(), preview=shallowRef<SubscriptionPreviewWire>(), expiry=ref(''), confirmation=ref(false), kind=ref<'renew'|'reset'|'delete'|'adopt'|'route'>()
const profile=shallowRef<PinWire>(), action=useIntent(ui), original=shallowRef<{ revision:number; tasks:string[] }>()
const selectedRoute=shallowRef<PinWire>(), following=ref(false)
const profiles=useCursor(ui,(cursor,signal)=>b.profiles({cursor,limit:25},signal))
const publishedRoutes=shallowRef<Record<string, PinWire | null>>({})
const routeCheckIncomplete=ref(false)
let routeCheck: AbortController | undefined
let tracking: AbortController | undefined
let activation: AbortController | undefined
const waiting = ref(false)
async function followActivation(initial: SubscriptionWire) {
  if (initial.sync !== 'pending' || initial.route_adoption?.state === 'pending' || authorization(initial) !== 'active') return
  const own = new AbortController()
  activation = own
  waiting.value = true
  const signal = AbortSignal.any([ui.scope.signal, own.signal])
  try {
    const latest = await pollUntil({
      signal, budgetMs:120000, intervalMs:2000, maxAttempts:60,
      query: pollSignal => b.subscription(id,pollSignal),
      done: value => value.sync !== 'pending' || value.revision !== initial.revision || authorization(value) !== 'active',
    })
    if (signal.aborted || sub.value !== initial || latest.revision !== initial.revision) return
    sub.value = latest
    preview.value = undefined
    for (const taskID of operationTasks(latest)) ui.context.references.remember(taskID,{kind:'subscription',id})
    void checkPublishedRoutes(latest)
  } catch (e) {
    if (!signal.aborted) ui.notice.value = l('refreshSync')
  } finally {
    if (activation === own) waiting.value = false
  }
}
watch(error,e=>{if(e?.status===409) confirmation.value=false})
const lease=createLinkLease(ui.scope.signal), manual=ref(false), manualInput=ref<HTMLTextAreaElement>()
let manualTimer: ReturnType<typeof setTimeout> | undefined
function closeLink() { lease.clear(); manual.value=false; if(manualInput.value) manualInput.value.value=''; clearTimeout(manualTimer) }
ui.scope.signal.addEventListener('abort',closeLink,{once:true}); onBeforeUnmount(()=>{activation?.abort();routeCheck?.abort();tracking?.abort();closeLink();lease.dispose()})
const secureOrigin=computed(()=>window.location.protocol==='https:' ? window.location.origin : '')
const visibleAdoption=computed(()=>{
  const value=sub.value, adoption=value?.route_adoption
  if(!value || !adoption) return false
  return adoption.state==='failed' ? value.desired_revision===adoption.from_revision : value.desired_revision===adoption.revision
})
const priorDownloadAvailable=computed(()=>{
  const value=sub.value, adoption=value?.route_adoption
  return !!value && !!adoption && visibleAdoption.value && ['pending','failed'].includes(adoption.state) && adoption.confirmed_available && value.confirmed_revision===adoption.from_revision
})
const canDownload=computed(()=>{
  const value=sub.value, adoption=value?.route_adoption
  return value?.sync==='confirmed' || priorDownloadAvailable.value || !!adoption && adoption.state==='confirmed' && adoption.confirmed_available && value?.confirmed_revision===adoption.revision && value.desired_revision===adoption.revision
})
async function checkPublishedRoutes(value: SubscriptionWire) {
  if(authorization(value)!=='active') return
  const own=new AbortController()
  routeCheck=own
  const signal=AbortSignal.any([ui.scope.signal,own.signal])
  const ids=[...new Set(value.entries.filter(entry=>!entry.revoked_at && Date.parse(entry.expires_at)>Date.now()).map(entry=>entry.route.id))]
  const found: Record<string, PinWire | null> = {}
  let incomplete=false
  for(let offset=0;offset<ids.length;offset+=8) {
    const batch=ids.slice(offset,offset+8)
    const responses=await Promise.allSettled(batch.map(async routeID=>b.route(routeID,signal)))
    if(signal.aborted) return
    responses.forEach((response,index)=>{
      const routeID=batch[index]!
      if(response.status==='fulfilled' && response.value.pin.id===routeID && (!response.value.published || response.value.published.id===routeID)) found[routeID]=response.value.published
      else incomplete=true
    })
  }
  if(!signal.aborted && routeCheck===own && sub.value===value) { publishedRoutes.value=found; routeCheckIncomplete.value=incomplete }
}
async function load() {
  activation?.abort()
  preview.value=undefined; routeCheck?.abort(); publishedRoutes.value={}; routeCheckIncomplete.value=false
  const value=await ui.run(signal=>b.subscription(id,signal))
  if(value) {
    confirmation.value=false; sub.value=value
    for(const taskID of operationTasks(value)) ui.context.references.remember(taskID,{kind:'subscription',id:value.id})
    void checkPublishedRoutes(value)
    void followActivation(value)
  }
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
function renewalBase() {
  return Math.max(Date.now(), Date.parse(sub.value!.expires_at))
}
const invalidRenewal = computed(() => kind.value === 'renew' && !!sub.value && !(Date.parse(expiry.value) > renewalBase()))
function choose(value: typeof kind.value) {
  closeLink()
  if (value === 'renew') expiry.value = toLocal(new Date(renewalBase() + 30*86400000).toISOString())
  kind.value=value
  profile.value=undefined
  confirmation.value=false
  preview.value=undefined
}
function chooseRoute(pin: PinWire) { choose('route'); selectedRoute.value=pin }
async function followAdoption() {
  const revision=sub.value?.route_adoption?.revision
  if(!revision || following.value) return
  tracking=new AbortController(); following.value=true
  const signal=AbortSignal.any([ui.scope.signal,tracking.signal])
  try {
    await pollUntil({ signal, budgetMs:120000, intervalMs:2000, maxAttempts:60,
      query:async pollSignal=>{
        const value=await b.subscription(id,pollSignal), current=sub.value
        if(!pollSignal.aborted && current?.route_adoption?.revision===revision && current.route_adoption.state==='pending' && value.revision>=current.revision) sub.value=value
        return value
      },
      done:value=>!value.route_adoption || value.route_adoption.revision!==revision || value.route_adoption.state!=='pending' || sub.value?.route_adoption?.revision!==revision,
    })
  } catch (e) {
    if(!signal.aborted) ui.error.value=e instanceof APIError ? e : new APIError({code:'REQUEST_FAILED'})
  } finally {
    following.value=false
    if(!signal.aborted && sub.value) void checkPublishedRoutes(sub.value)
  }
}
async function submit() {
  const value=sub.value
  if(!value || !kind.value || !confirmation.value) { ui.error.value=new APIError({code:'CONFIRMATION_REQUIRED'}); return }
  let newExpiry=''
  if(kind.value==='renew') { try { newExpiry=toUTC(expiry.value); if(Date.parse(newExpiry)<=Math.max(Date.now(),Date.parse(value.expires_at))) throw new Error() } catch { ui.notice.value=l('expiryInvalid'); return } }
  const selected=kind.value
  await action.submit(()=> selected==='delete' ? b.deleteIntent(value) : selected==='reset' ? b.resetTokenIntent(value) : selected==='renew' ? b.renewIntent(value,newExpiry) : selected==='route' ? b.routeAdoptionIntent(value,selectedRoute.value!) : b.profileAdoptionIntent(value,profile.value!),result=>{
    if(selected==='delete') original.value={revision:result.revision,tasks:operationTasks(value)}
    sub.value={...value,...result}; kind.value=undefined; confirmation.value=false; void load()
  })
}
async function showPreview() { if(sub.value) preview.value=await ui.run(signal=>b.preview(sub.value!,signal)) }
onMounted(load)
</script>
<template><LiveFrame :title="sub?.name || l('subscriptions')" :busy="busy" :error="error" :notice="notice">
  <div class="bar"><RouterLink :to="{name:'subscriptions'}">{{ l('back') }}</RouterLink><button :disabled="busy" @click="load">{{ l('refresh') }}</button><RouterLink v-if="sub && !sub.revoked_at" :to="{name:'subscription-edit',params:{subscriptionId:id}}">{{ l('edit') }}</RouterLink></div>
  <template v-if="sub"><code>{{ sub.id }} / {{ sub.revision }}</code><dl><dt>{{ l('authorization') }}</dt><dd>{{ l(authorization(sub)) }}</dd><dt>{{ l('expiry') }}</dt><dd>{{ date(sub.expires_at) }}</dd><dt>{{ l('sync') }}</dt><dd>{{ sub.sync }}</dd><dt>{{ l('desired') }}</dt><dd>{{ sub.desired_revision }}</dd><dt>{{ l('confirmed') }}</dt><dd>{{ sub.confirmed_revision ?? l('none') }}</dd><dt>{{ l('profile') }}</dt><dd><LivePin :pin="sub.profile" />
    <RouterLink v-if="!sub.revoked_at" :to="{name:'profile-edit',params:{profileId:sub.profile.id},query:{returnTo:route.path}}">{{ l('editRules') }}</RouterLink>
  </dd></dl>
  <p v-if="waiting" role="status">{{ l('waitingSync') }}</p>
  <p v-if="!secureOrigin">{{ l('copyUnavailable') }}</p>
  <div class="bar"><button :disabled="busy || !secureOrigin || authorization(sub)!=='active' || !canDownload" @click="copy">{{ l('copy') }}</button><button :disabled="busy || !secureOrigin || authorization(sub)!=='active' || !canDownload" @click="download">{{ l('export') }}</button><button :disabled="busy || authorization(sub)!=='active'" @click="showPreview">{{ l('preview') }}</button></div>
  <div v-if="manual" class="card"><p>{{ l('manual') }}</p><textarea :ref="fillManual" readonly :aria-label="l('copy')" autocomplete="off" spellcheck="false" /><button @click="closeLink">{{ l('close') }}</button></div>
  <p>{{ l('fileHelp') }}</p>
  <p v-if="sub.preferences.auto_select" class="muted">{{ l('clientHint') }}</p>
  <article v-if="preview" class="card">
    <div v-for="group in preview.client_groups" :key="group.name">
      <strong>{{ group.name }}</strong> · {{ group.type }}
      <p>{{ group.proxies.join('  /  ') }}</p>
    </div>
    <template v-if="preview.rules">
      <h2>{{ l('generatedRules') }}</h2>
      <pre>{{ preview.rules.join('\n') }}</pre>
    </template>
    <details :open="!preview.rules"><summary>{{ l('previewDetails') }}</summary>
      <pre>{{ JSON.stringify({proxy_labels:preview.proxy_labels,groups:preview.groups,issues:preview.issues},null,2) }}</pre>
    </details>
  </article>
  <article v-if="sub.route_adoption && visibleAdoption" class="card"><h2>{{ l('routeAdoption') }}</h2><p>{{ l(`routeAdoption_${sub.route_adoption.state}`) }}</p><LivePin :pin="sub.route_adoption.route" /><p v-if="priorDownloadAvailable">{{ l('routePreviousAvailable') }}</p><p v-if="sub.route_adoption.task_id"><RouterLink :to="{name:'release-detail',params:{releaseId:sub.route_adoption.task_id}}">{{ l('original') }} · {{ sub.route_adoption.task_id }}</RouterLink></p><button v-if="sub.route_adoption.state==='pending' && !following" :disabled="busy" @click="followAdoption">{{ l('follow') }}</button><button v-if="following" @click="tracking?.abort()">{{ l('stop') }}</button></article>
  <h2>{{ l('entries') }}</h2><p v-if="routeCheckIncomplete">{{ l('routeUpdateCheckIncomplete') }}</p><article v-for="entry in sub.entries" :key="entry.id" class="card"><h3>{{ entry.name }}</h3><dl><dt>ID</dt><dd><code>{{ entry.id }}</code></dd><dt>{{ l('entries') }}</dt><dd><code>{{ entry.identity_id }}</code></dd><dt>{{ l('generation') }}</dt><dd>{{ entry.generation }}</dd><dt>{{ l('routes') }}</dt><dd><LivePin :pin="entry.route" /></dd><dt>{{ l('endpoint') }}</dt><dd>{{ entry.protocol ?? l('none') }} · {{ entry.host ?? l('none') }}:{{ entry.port ?? l('none') }}</dd><dt>{{ l('sync') }}</dt><dd>{{ entry.sync }}</dd><dt>{{ l('cleanup') }}</dt><dd>{{ entry.cleanup }}</dd><dt>{{ l('expiry') }}</dt><dd>{{ date(entry.expires_at) }} · {{ entry.expires_at }}</dd><dt>{{ l('revokedAt') }}</dt><dd>{{ entry.revoked_at ?? l('none') }}</dd></dl><template v-if="publishedRoutes[entry.route.id] && publishedRoutes[entry.route.id]!.revision > entry.route.revision"><p>{{ l('routeUpdateAvailable') }}</p><LivePin :pin="publishedRoutes[entry.route.id]!" /><button v-if="sub.route_adoption !== undefined && !entry.revoked_at && authorization(sub)==='active' && Date.parse(entry.expires_at)>Date.now()" :disabled="busy || action.pending.value || sub.route_adoption?.state==='pending'" @click="chooseRoute(publishedRoutes[entry.route.id]!)">{{ l('routeAdopt') }}</button></template></article>
  <h2 v-if="sub.operations.length">{{ l('operations') }}</h2>
  <p v-if="original">{{ l('deleteHint') }} · {{ original.revision }}</p>
  <article v-for="(op,i) in sub.operations" :key="i" class="card"><code>{{ op.entry_id }} / {{ op.generation }}</code><p>{{ l('state') }}: {{ op.state }} · {{ l('cleanup') }}: {{ op.cleanup }}</p><p v-if="op.task_id">{{ l('original') }}: <RouterLink :to="{name:'release-detail',params:{releaseId:op.task_id}}">{{ op.task_id }}</RouterLink></p><p v-if="op.cleanup_task_id">{{ l('later') }}: <RouterLink :to="{name:'release-detail',params:{releaseId:op.cleanup_task_id}}">{{ op.cleanup_task_id }}</RouterLink></p></article>
  <div v-if="!sub.revoked_at && !action.pending.value" class="bar"><button :disabled="busy" @click="choose('reset')">{{ l('reset') }}</button><button :disabled="busy" @click="choose('renew')">{{ l('renew') }}</button><button :disabled="busy" @click="choose('delete')">{{ l('delete') }}</button><button :disabled="busy" @click="choose('adopt');profiles.load()">{{ l('adopt') }}</button></div>
  <fieldset v-if="kind && !action.pending.value" :disabled="busy"><p>{{ l(kind==='adopt'?'adoptHint':`${kind}Hint`) }}</p><label v-if="kind==='renew'">{{ l('expiry') }}<input v-model="expiry" type="datetime-local" :aria-invalid="invalidRenewal" @input="confirmation=false">
    <span v-if="invalidRenewal" class="field-error">{{ l('expiryInvalid') }}</span>
  </label>
    <template v-if="kind==='adopt'"><article v-for="p in profiles.data.value?.items" :key="p.pin.id" class="card"><button :aria-pressed="profile?.id===p.pin.id && profile.revision===p.pin.revision" @click="profile=p.pin;confirmation=false">{{ l('select') }} {{ p.name }}</button><LivePin :pin="p.pin" /></article><LivePager :page="profiles.number.value" :previous="profiles.previous.value" :next="!!profiles.data.value?.next_cursor" :busy="busy" @next="profiles.next" @previous="profiles.back" @refresh="profiles.refresh" /><LivePin v-if="profile" :pin="profile" /></template><LivePin v-if="kind==='route' && selectedRoute" :pin="selectedRoute" />
    <label><input v-model="confirmation" type="checkbox">{{ l('confirmAction') }}</label><button :disabled="!confirmation || invalidRenewal || (kind==='adopt' && !profile) || (kind==='route' && !selectedRoute)" @click="submit">{{ l('confirm') }}</button>
  </fieldset><button v-if="action.replayable.value" :disabled="busy" @click="action.replay">{{ l('replay') }}</button>
  <LiveSubscriptionUsage :key="sub.id" :subscription="sub" />
  </template>
</LiveFrame></template>
