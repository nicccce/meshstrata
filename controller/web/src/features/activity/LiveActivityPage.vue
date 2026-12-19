<script setup lang="ts">
import { computed, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import LiveNodeLogs from './LiveNodeLogs.vue'
import LiveTrafficHistory from './LiveTrafficHistory.vue'
import LiveScripts from './LiveScripts.vue'
import { RouterLink } from 'vue-router'
import { useB11, useCursor } from '../../data/b11/ui'
import LiveFrame from '../subscriptions/LiveFrame.vue'
import LivePager from '../subscriptions/LivePager.vue'
import LiveTaskSource from './LiveTaskSource.vue'
import StatusBadge from '../../components/StatusBadge.vue'
import EmptyState from '../../components/EmptyState.vue'

const ui = useB11(), { b, l, date, busy, error, notice } = ui
const list = useCursor(ui, (cursor, signal) => b.tasks({ cursor, limit: 25 }, signal))
const { data, number, previous } = list
const route = useRoute(), { t, te } = useI18n()
const showingLogs = computed(() => route.query.tab === 'logs')
const showingUsage = computed(() => route.query.tab === 'usage')
const hasScripts = computed(() => ui.context.capabilities.preparation)
const showingScripts = computed(() => hasScripts.value && route.query.tab === 'scripts')
const showingTasks = computed(() => !showingScripts.value && !showingLogs.value && !showingUsage.value)

const taskKindLabel = (kind: string) => {
  const key = `features.activity.kinds.${kind}`
  return te(key) ? t(key) : kind
}
const taskStateLabel = (state: string) => {
  const key = `features.activity.states.${state}`
  return te(key) ? t(key) : state
}

watch(showingTasks, active => {
  if (active && !data.value) void list.load()
}, { immediate: true })
</script>
<template>
  <LiveFrame :title="t('features.activity.ActivityPage.title')" :busy="showingTasks && busy" :error="showingTasks ? error : undefined" :notice="notice">
    <nav class="tabs-bar" :aria-label="t('features.activity.ActivityPage.title')">
      <RouterLink :aria-current="showingTasks ? 'page' : undefined" :to="{ name: 'activity', query: { tab: 'releases' } }">{{ t('features.activity.tabs.releases') }}</RouterLink>
      <RouterLink :aria-current="showingLogs ? 'page' : undefined" :to="{ name: 'activity', query: { tab: 'logs' } }">{{ t('features.activity.tabs.logs') }}</RouterLink>
      <RouterLink :aria-current="showingUsage ? 'page' : undefined" :to="{ name: 'activity', query: { tab: 'usage' } }">{{ t('features.activity.tabs.usage') }}</RouterLink>
      <RouterLink v-if="hasScripts" :aria-current="showingScripts ? 'page' : undefined" :to="{ name: 'activity', query: { tab: 'scripts' } }">{{ t('features.activity.scripts.title') }}</RouterLink>
    </nav>

    <LiveNodeLogs v-if="showingLogs" />
    <LiveTrafficHistory v-else-if="showingUsage" />
    <LiveScripts v-else-if="showingScripts" />
    <template v-else>
      <div class="pager-wrap">
        <LivePager :page="number" :previous="previous" :next="!!data?.next_cursor" :busy="busy" @previous="list.back" @next="list.next" @refresh="list.refresh" />
      </div>
      <EmptyState v-if="data && !data.items.length" icon="activity" :title="t('features.activity.empty')" :body="t('features.activity.emptyHint')" />
      <div v-else class="task-list">
        <article v-for="task in data?.items" :key="task.id" class="card task-card">
          <div class="task-head">
            <h2><RouterLink :to="{ name: 'release-detail', params: { releaseId: task.id } }">{{ taskKindLabel(task.kind) }}</RouterLink></h2>
            <StatusBadge :status="task.state" :label="taskStateLabel(task.state)" />
          </div>
          <p class="muted">{{ l('subject') }}: <LiveTaskSource :task="task" /></p>
          <p class="muted small-meta">{{ l('created') }}: {{ date(task.created_at) }} · r{{ task.revision }}</p>
        </article>
      </div>
    </template>
  </LiveFrame>
</template>
<style scoped>
.tabs-bar { margin-bottom: 18px; }
.tabs-bar a[aria-current="page"] { background: white; color: var(--color-primary); font-weight: 600; box-shadow: 0 1px 4px #1f172712; border-radius: 9px; text-decoration: none; }
.pager-wrap { margin-bottom: 14px; }
.task-list { display: grid; gap: 12px; }
.task-card { display: grid; gap: 6px; }
.task-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
.task-head h2 { margin: 0; font-size: 16px; }
.small-meta { font-size: 13px; margin: 0; }
</style>
