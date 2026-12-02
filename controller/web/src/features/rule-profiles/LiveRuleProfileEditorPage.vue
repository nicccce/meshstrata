<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { createSafeReturnTo } from '../../app/query'
import LiveCatalogEditor from './LiveCatalogEditor.vue'
const route=useRoute(),router=useRouter(), id=ref(typeof route.params.profileId==='string'?route.params.profileId:undefined)
const back=createSafeReturnTo(router.resolve)(route.query.returnTo)
// Keep editor input after creation; do not remount and discard source on a 409.
function saved(value:string) { if(!id.value) { id.value=value; void router.replace({name:'profile-edit',params:{profileId:value},query:back?{returnTo:back}:{}}) } }
</script>
<template><LiveCatalogEditor kind="rule-profiles" :id="id" @saved="saved" @close="router.push(back ?? {name:'rule-profiles'})" /></template>
