<script setup lang="ts">
import { ref, shallowRef, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { entityLocation } from '../../app/router'
import { createLocation, type NodeLocation } from '../../data/location'
import { pollUntil } from '../../data/operations'
import { useB10Action } from '../routes/live'
import LiveFeedback from '../routes/LiveFeedback.vue'
const props=defineProps<{ids:string[]}>(),a=useB10Action(),{t}=useI18n(),l=(key:string)=>t(`features.nodes.automatic.${key}`)
const api=createLocation({api:a.context.api!,read:a.context.read!,session:a.context.session!,capabilities:a.context.capabilities}),rows=shallowRef<NodeLocation[]>([]),conflicts=ref<string[]>([])
function fill(){if(a.busy.value)return;conflicts.value=[];void a.run(async signal=>{const current=await Promise.all(props.ids.map(id=>api.read(id,signal)));const result=await api.batch(current,signal);if(signal.aborted)return [];conflicts.value=result.items.filter(x=>x.error).map(x=>x.node_id+': '+x.error!.code);const locations=result.items.flatMap(x=>x.location?[x.location]:[]);rows.value=locations;return pollUntil({signal,query:s=>Promise.all(locations.map(v=>api.read(v.node_id,s))),done:values=>{rows.value=values;return values.every(v=>!['queued','pending','not_checked','stale'].includes(v.state))},budgetMs:60000,intervalMs:1500,maxAttempts:40})},v=>{rows.value=v})}
watch(()=>props.ids,()=>{a.cancel();rows.value=[];conflicts.value=[]})
</script>
<template><section class="panel"><h2>{{ l('batch') }}</h2><p>{{ l('batchHelp') }}</p><LiveFeedback :busy="a.busy.value" :error="a.error.value" /><button :disabled="a.busy.value" @click="fill">{{ l('batch') }}</button><button v-if="a.busy.value" @click="a.cancel">{{ l('cancel') }}</button><p v-for="error in conflicts" :key="error" role="alert">{{ error }}</p><ul v-if="rows.length"><li v-for="v in rows" :key="v.node_id"><RouterLink :to="entityLocation('node',v.node_id)">{{ v.node_id }}</RouterLink> · {{ l('states.'+v.state) }} · {{ v.metadata.country }} {{ v.metadata.city }} <span v-if="v.error_code">{{ v.error_code }}</span></li></ul></section></template>
<style scoped>button{min-height:44px;margin:10px}li{overflow-wrap:anywhere;margin:12px 0}p{line-height:1.7}</style>
