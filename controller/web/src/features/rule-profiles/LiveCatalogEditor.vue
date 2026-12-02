<script setup lang="ts">
import { onMounted, reactive, ref, shallowRef, watch } from 'vue'
import type { CatalogWire, PinWire } from '../../data/contracts'
import type { CatalogKind } from '../../data/b11'
import { useB11, useCursor, useIntent, useMemoryForm, requireReview } from '../../data/b11/ui'
import LiveFrame from '../subscriptions/LiveFrame.vue'
import LivePin from '../subscriptions/LivePin.vue'
import LivePager from '../subscriptions/LivePager.vue'
import { RouterLink } from 'vue-router'
const props=defineProps<{kind:CatalogKind;id?:string}>(), emit=defineEmits<{saved:[id:string];close:[]}>()
const ui=useB11(), {b,l,date,busy,error,notice}=ui, item=shallowRef<CatalogWire>(), current=shallowRef<CatalogWire>(), revision=ref(0)
const form=reactive({name:'',source:'',domains:''}), sets=ref<PinWire[]>([]), confirmed=ref(false), archived=ref(false), conflicted=ref(false)
const snapshot=()=>({...form,sets:sets.value,revision:revision.value}), memory=useMemoryForm(snapshot,()=>l('leave')), review=requireReview(snapshot), action=useIntent(ui)
const choices=useCursor(ui,(cursor,signal)=>b.domainSets({cursor,limit:25},signal)), references=useCursor(ui,(cursor,signal)=>b.references(props.kind,props.id!,{cursor,limit:25},signal))
watch(error,e=>{if(e?.status===409) {review.invalidate();conflicted.value=true}})
async function load() {
  if(props.id) { const result=await ui.run(signal=>b.catalog(props.kind,props.id!,signal)); if(!result) return
    item.value=result; revision.value=result.pin.revision; form.name=result.name; form.source=result.source??''; form.domains=(result.domains??[]).join('\n'); sets.value=result.sets??[]
  }
  memory.markSaved(); if(props.kind==='rule-profiles') await choices.load(); if(props.id) await references.load()
}
function save() {
  if(!review.valid.value) return
  if(props.kind==='rule-profiles') void action.submit(()=>b.profileIntent({id:props.id,revision:revision.value,name:form.name,source:form.source,sets:sets.value}),done)
  else void action.submit(()=>b.domainSetIntent({id:props.id,revision:revision.value,name:form.name,domains:form.domains.split('\n').map(v=>v.trim()).filter(Boolean)}),done)
}
function done(result:{pin:PinWire}) { revision.value=result.pin.revision; item.value={pin:result.pin,name:form.name}; memory.markSaved(); ui.notice.value=l('saved'); review.invalidate(); emit('saved',result.pin.id) }
function add(pin:PinWire) { if(!sets.value.some(p=>p.id===pin.id)) sets.value=[...sets.value,pin] }
async function readCurrent() { current.value=await ui.run(signal=>b.catalog(props.kind,props.id!,signal));review.invalidate() }
function archive() { if(item.value && confirmed.value) void action.submit(()=>b.archiveIntent(props.kind,item.value!),()=>{archived.value=true; memory.markSaved();emit('saved',props.id!);ui.notice.value=l('saved')}) }
function close(){if(!memory.dirty.value || window.confirm(l('leave')))emit('close')}
onMounted(load)
</script>
<template><LiveFrame :title="l(kind==='rule-profiles'?'profile':'sets')" :busy="busy" :error="error" :notice="notice">
  <p>{{ l('memory') }}</p><p>{{ l('validation') }}</p><LivePin v-if="item" :pin="item.pin" />
  <fieldset :disabled="busy || action.pending.value || archived"><label>{{ l('name') }}<input v-model="form.name" maxlength="100" autocomplete="off"></label>
  <template v-if="kind==='rule-profiles'"><label>{{ l('source') }}<textarea v-model="form.source" spellcheck="false" autocomplete="off" rows="12" /></label><h2>{{ l('sets') }}</h2>
    <article v-for="pin in sets" :key="pin.id" class="card"><LivePin :pin="pin" /><button @click="sets=sets.filter(p=>p.id!==pin.id)">− {{ l('sets') }}</button></article>
    <article v-for="set in choices.data.value?.items" :key="set.pin.id" class="card"><button :disabled="sets.some(p=>p.id===set.pin.id)" @click="add(set.pin)">{{ l('select') }} {{ set.name }}</button><LivePin :pin="set.pin" /></article>
    <LivePager :page="choices.number.value" :previous="choices.previous.value" :next="!!choices.data.value?.next_cursor" :busy="busy" @next="choices.next" @previous="choices.back" @refresh="choices.refresh" />
  </template><label v-else>{{ l('domains') }}<textarea v-model="form.domains" spellcheck="false" autocomplete="off" rows="10" /></label>
  <button :disabled="!form.name.trim()" @click="review.confirm">{{ l('review') }}</button><article v-if="review.valid.value" class="card"><p>{{ l('reviewed') }}</p><pre>{{ JSON.stringify(snapshot(),null,2) }}</pre><button @click="save">{{ l('save') }}</button></article></fieldset>
  <button v-if="action.replayable.value" :disabled="busy" @click="action.replay">{{ l('replay') }}</button>
  <div v-if="id && conflicted"><button :disabled="busy" @click="readCurrent">{{ l('readCurrent') }}</button><article v-if="current" class="card"><LivePin :pin="current.pin" /><pre>{{ current.source ?? current.domains?.join('\n') }}</pre><button @click="revision=current.pin.revision;item=current;review.invalidate();conflicted=false">{{ l('adoptCurrent') }}</button></article></div>
  <section v-if="id"><h2>{{ l('references') }}</h2><article v-for="target in references.data.value?.items" :key="target" class="card"><RouterLink :to="kind==='rule-profiles'?{name:'subscription-detail',params:{subscriptionId:target}}:{name:'profile-edit',params:{profileId:target}}">{{ target }}</RouterLink></article><LivePager :page="references.number.value" :previous="references.previous.value" :next="!!references.data.value?.next_cursor" :busy="busy" @next="references.next" @previous="references.back" @refresh="references.refresh" />
  <p>{{ l('archiveHint') }}</p><label><input v-model="confirmed" type="checkbox">{{ l('confirmAction') }}</label><button :disabled="!confirmed || busy || action.pending.value || archived" @click="archive">{{ l('archive') }}</button></section>
  <button @click="close">{{ l('back') }}</button>
</LiveFrame></template>
