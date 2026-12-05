<script setup lang="ts">
import { computed, ref, shallowRef, onMounted, onBeforeUnmount } from 'vue'
import { useI18n } from 'vue-i18n'
import { createLocation, type LocationSettings } from '../../data/location'
import { useB10Action } from '../routes/live'
import LiveFeedback from '../routes/LiveFeedback.vue'
const a=useB10Action(),{t}=useI18n(),l=(key:string)=>t(`features.settings.liveLocation.${key}`)
const api=createLocation({api:a.context.api!,read:a.context.read!,session:a.context.session!,capabilities:a.context.capabilities})
const saved=shallowRef<LocationSettings>(),enabled=ref(false),token=ref(''),notice=ref('')
const valid=computed(()=>!token.value||(/^[\x21-\x7e]{1,512}$/.test(token.value)))
function populate(v:LocationSettings){saved.value=v;enabled.value=v.enabled}
function load(){token.value='';notice.value='';void a.run(signal=>api.settings(signal),populate)}
async function save(){if(!saved.value||!valid.value||a.busy.value)return;const input=token.value;token.value='';notice.value='';const result=await a.run(signal=>api.saveSettings(saved.value!.revision,enabled.value,input||undefined,signal),v=>{populate(v);notice.value=l('saved')});if(!result)notice.value=l('reloadAfterError')}
onMounted(load);onBeforeUnmount(()=>{token.value=''})
</script>
<template><section class="panel location-settings"><h1>{{ l('title') }}</h1><p>{{ l('help') }}</p><p>{{ l('privacy') }}</p><LiveFeedback :busy="a.busy.value" :error="a.error.value" /><p role="status">{{ notice }}</p><form v-if="saved" @submit.prevent="save"><p>{{ saved.configured?l('configured'):l('unconfigured') }} · r{{ saved.revision }}</p><label><input v-model="enabled" type="checkbox" /> {{ l('enabled') }}</label><label>{{ l('token') }}<input v-model="token" type="password" autocomplete="new-password" maxlength="512" /></label><p>{{ l('tokenHelp') }}</p><button :disabled="a.busy.value||!valid||(enabled&&!saved.configured&&!token)">{{ l('save') }}</button></form><button :disabled="a.busy.value" @click="load">{{ l('reload') }}</button></section></template>
<style scoped>.location-settings{max-width:850px}label{display:block;margin:16px 0}input[type=password]{display:block;width:100%;box-sizing:border-box;padding:10px;font:inherit}button{min-height:44px;margin:10px 12px 10px 0}p{line-height:1.7;overflow-wrap:anywhere}</style>
