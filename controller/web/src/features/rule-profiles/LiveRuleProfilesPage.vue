<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { useB11, useCursor } from '../../data/b11/ui'
import LiveFrame from '../subscriptions/LiveFrame.vue'
import LivePager from '../subscriptions/LivePager.vue'
import LivePin from '../subscriptions/LivePin.vue'
import LiveCatalogEditor from './LiveCatalogEditor.vue'
const ui=useB11(),{b,l,date,busy,error,notice}=ui
const profiles=useCursor(ui,(cursor,signal)=>b.profiles({cursor,limit:25},signal)), sets=useCursor(ui,(cursor,signal)=>b.domainSets({cursor,limit:25},signal))
const editing=ref(false), setID=ref<string>()
function edit(id?:string) {setID.value=id; editing.value=true}
async function reload() {await profiles.load();await sets.load()}
onMounted(reload)
</script>
<template><LiveCatalogEditor v-if="editing" :key="setID??'new'" kind="domain-sets" :id="setID" @saved="id=>{setID=id}" @close="editing=false;reload()" />
<LiveFrame v-else :title="l('profiles')" :busy="busy" :error="error" :notice="notice"><div class="bar"><RouterLink :to="{name:'subscriptions'}">{{ l('subscriptions') }}</RouterLink><RouterLink :to="{name:'profile-new'}">{{ l('create') }} {{ l('profile') }}</RouterLink></div>
<h2>{{ l('profiles') }}</h2><article v-for="p in profiles.data.value?.items" :key="p.pin.id" class="card"><RouterLink :to="{name:'profile-edit',params:{profileId:p.pin.id}}">{{ p.name }}</RouterLink><p><LivePin :pin="p.pin" /></p></article><LivePager :page="profiles.number.value" :previous="profiles.previous.value" :next="!!profiles.data.value?.next_cursor" :busy="busy" @previous="profiles.back" @next="profiles.next" @refresh="profiles.refresh" />
<h2>{{ l('sets') }}</h2><button :disabled="busy" @click="edit()">{{ l('create') }} {{ l('sets') }}</button><article v-for="s in sets.data.value?.items" :key="s.pin.id" class="card"><button :disabled="busy" @click="edit(s.pin.id)">{{ l('edit') }} {{ s.name }}</button><p><LivePin :pin="s.pin" /></p></article><LivePager :page="sets.number.value" :previous="sets.previous.value" :next="!!sets.data.value?.next_cursor" :busy="busy" @previous="sets.back" @next="sets.next" @refresh="sets.refresh" /><p>{{ l('memory') }}</p></LiveFrame></template>
