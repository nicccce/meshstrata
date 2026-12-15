<script setup lang="ts">
import { computed, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import LiveNodeLogs from './LiveNodeLogs.vue'
import LiveTrafficHistory from './LiveTrafficHistory.vue'
import { RouterLink } from 'vue-router'
import { useB11, useCursor } from '../../data/b11/ui'
import LiveFrame from '../subscriptions/LiveFrame.vue'
import LivePager from '../subscriptions/LivePager.vue'
import LiveTaskSource from './LiveTaskSource.vue'
const ui=useB11(),{b,l,date,busy,error,notice}=ui, list=useCursor(ui,(cursor,signal)=>b.tasks({cursor,limit:25},signal)),{data,number,previous}=list
const route = useRoute(), { t } = useI18n()
const showingLogs = computed(() => route.query.tab === 'logs')
const showingUsage = computed(() => route.query.tab === 'usage')
watch([showingLogs, showingUsage], ([logs, usage]) => { if (!logs && !usage && !data.value) void list.load() }, { immediate: true })
</script>
<template>
  <LiveFrame :title="t('features.activity.ActivityPage.title')" :busy="!showingLogs && !showingUsage && busy" :error="showingLogs || showingUsage ? undefined : error" :notice="notice">
    <nav class="bar" :aria-label="t('features.activity.ActivityPage.title')">
      <RouterLink :aria-current="!showingLogs && !showingUsage ? 'page' : undefined" :to="{name:'activity',query:{tab:'releases'}}">{{ l('tasks') }}</RouterLink>
      <RouterLink :aria-current="showingLogs ? 'page' : undefined" :to="{name:'activity',query:{tab:'logs'}}">{{ t('features.activity.tabs.logs') }}</RouterLink>
      <RouterLink :aria-current="showingUsage ? 'page' : undefined" :to="{name:'activity',query:{tab:'usage'}}">{{ t('features.activity.tabs.usage') }}</RouterLink>
    </nav>
    <LiveNodeLogs v-if="showingLogs" />
    <LiveTrafficHistory v-else-if="showingUsage" />
    <template v-else>
      <p>{{ l('taskHint') }}</p>
      <LivePager :page="number" :previous="previous" :next="!!data?.next_cursor" :busy="busy" @previous="list.back" @next="list.next" @refresh="list.refresh" />
      <p v-if="data && !data.items.length">{{ l('empty') }}</p>
      <article v-for="task in data?.items" :key="task.id" class="card">
        <h2><RouterLink :to="{name:'release-detail',params:{releaseId:task.id}}">{{ task.kind }} · {{ task.state }}</RouterLink></h2>
        <code>{{ task.id }} / {{ task.revision }}</code>
        <p>{{ l('subject') }}: <LiveTaskSource :task="task" /></p>
        <p>{{ l('created') }}: {{ date(task.created_at) }} · {{ task.created_at }}</p>
      </article>
    </template>
  </LiveFrame>
</template>
