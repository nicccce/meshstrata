<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import type { TaskWire } from '../../data/contracts'
import { useAppContext } from '../../app/context'
const props=defineProps<{task:TaskWire}>(), context=useAppContext()
const target=computed(()=>{ const source=context.references.source(props.task); if(!source) return
  const names={node:['node-detail','nodeId'],route:['route-detail','routeId'],subscription:['subscription-detail','subscriptionId'],profile:['profile-edit','profileId']} as const
  const [name,param]=names[source.kind];return {name,params:{[param]:source.id}}
})
</script>
<template><RouterLink v-if="target" :to="target">{{ task.subject.id }} / {{ task.subject.revision }}</RouterLink><code v-else>{{ task.subject.id }} / {{ task.subject.revision }}</code></template>
