<script setup lang="ts">
import { computed, ref, shallowRef, watch, onBeforeUnmount } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'
import { pageLocation } from '../../app/router'
import { createLocation, type NodeLocation } from '../../data/location'
import { pollUntil } from '../../data/operations'
import { useB10Action } from '../routes/live'
import LiveFeedback from '../routes/LiveFeedback.vue'
const props=defineProps<{nodeId:string;metadataRevision?:number}>(),emit=defineEmits<{metadata:[value:NodeLocation['metadata']]}>()
const a=useB10Action(),{t}=useI18n(),l=(key:string)=>t(`features.nodes.automatic.${key}`),saved=shallowRef<NodeLocation>(),notice=ref('')
const api=createLocation({api:a.context.api!,read:a.context.read!,session:a.context.session!,capabilities:a.context.capabilities})
const blocked=computed(()=>!saved.value||['manual','no_public_ip','disabled'].includes(saved.value.state))
function accept(v:NodeLocation){saved.value=v;emit('metadata',v.metadata)}
async function follow(value:NodeLocation,signal:AbortSignal){if(signal.aborted)return value;accept(value);if(!['queued','pending','not_checked','stale'].includes(value.state))return value;return pollUntil({query:s=>api.read(props.nodeId,s),done:v=>{accept(v);return !['queued','pending','not_checked','stale'].includes(v.state)},signal,budgetMs:60000,intervalMs:1500,maxAttempts:40})}
function load(){notice.value='';void a.run(signal=>api.read(props.nodeId,signal).then(v=>follow(v,signal)),accept)}
function update(){if(a.busy.value||blocked.value||!saved.value)return;notice.value='';void a.run(signal=>api.update(saved.value!,signal).then(v=>follow(v,signal)),accept)}
function cancel(){a.cancel();notice.value=l('cancelled')}
watch(()=>[props.nodeId,props.metadataRevision],load,{immediate:true});onBeforeUnmount(()=>a.cancel())
</script>
<template><section class="panel automatic-location" :aria-label="l('title')"><h2>{{ l('title') }}</h2><p>{{ l('help') }}</p><LiveFeedback :busy="a.busy.value" :error="a.error.value" /><template v-if="saved"><p>{{ l('source') }}: {{ l('sources.'+saved.source) }} · {{ l('states.'+saved.state) }}</p><p>{{ l('address') }}: {{ saved.ip||'—' }} · {{ l('addresses.'+saved.address_source) }}</p><p v-if="saved.checked_at">{{ l('checked') }}: {{ saved.checked_at }} · {{ l('expires') }}: {{ saved.expires_at }}</p><p v-if="saved.error_code" role="alert">{{ saved.error_code }}</p><button :disabled="a.busy.value||blocked" @click="update">{{ l('update') }}</button><RouterLink v-if="saved.state==='disabled'" :to="pageLocation('settings')">{{ l('settings') }}</RouterLink></template><button :disabled="a.busy.value" @click="load">{{ l('reload') }}</button><button v-if="a.busy.value" @click="cancel">{{ l('cancel') }}</button><p role="status">{{ notice }}</p></section></template>
<style scoped>button{min-height:44px;margin:8px 12px 8px 0}p{overflow-wrap:anywhere;line-height:1.7}</style>
