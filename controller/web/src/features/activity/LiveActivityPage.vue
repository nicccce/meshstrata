<script setup lang="ts">
import { onMounted } from 'vue'
import { RouterLink } from 'vue-router'
import { useB11, useCursor } from '../../data/b11/ui'
import LiveFrame from '../subscriptions/LiveFrame.vue'
import LivePager from '../subscriptions/LivePager.vue'
import LiveTaskSource from './LiveTaskSource.vue'
const ui=useB11(),{b,l,date,busy,error,notice}=ui, list=useCursor(ui,(cursor,signal)=>b.tasks({cursor,limit:25},signal)),{data,number,previous}=list
onMounted(list.load)
</script>
<template><LiveFrame :title="l('tasks')" :busy="busy" :error="error" :notice="notice"><p>{{ l('taskHint') }}</p><LivePager :page="number" :previous="previous" :next="!!data?.next_cursor" :busy="busy" @previous="list.back" @next="list.next" @refresh="list.refresh" /><p v-if="data && !data.items.length">{{ l('empty') }}</p><article v-for="task in data?.items" :key="task.id" class="card"><h2><RouterLink :to="{name:'release-detail',params:{releaseId:task.id}}">{{ task.kind }} · {{ task.state }}</RouterLink></h2><code>{{ task.id }} / {{ task.revision }}</code><p>{{ l('subject') }}: <LiveTaskSource :task="task" /></p><p>{{ l('created') }}: {{ date(task.created_at) }} · {{ task.created_at }}</p></article><p>{{ l('unavailable') }}</p></LiveFrame></template>
