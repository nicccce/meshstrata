<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { useB11, useCursor } from '../../data/b11/ui'
import { authorization } from '../../data/b11/state'
import LiveFrame from './LiveFrame.vue'
import LivePager from './LivePager.vue'
import LivePin from './LivePin.vue'
import StatusBadge from '../../components/StatusBadge.vue'
import EmptyState from '../../components/EmptyState.vue'
import Icon from '../../components/Icon.vue'

const ui = useB11(), { b, l, date, busy, error, notice } = ui, router = useRouter()
const list = useCursor(ui, (cursor, signal) => b.subscriptions({ cursor, limit: 25 }, signal))
const { data, number, previous } = list
const search = ref('')
const knownID = ref('')
const invalidID = computed(() => !!knownID.value && !/^[a-z][a-z0-9_]{0,23}_[0-9a-f]{32}$/.test(knownID.value))

const filteredItems = computed(() => {
  const items = data.value?.items ?? []
  const q = search.value.trim().toLowerCase()
  if (!q) return items
  return items.filter(s => s.name.toLowerCase().includes(q) || s.id.toLowerCase().includes(q))
})

function openKnown() {
  if (!knownID.value || invalidID.value) return
  void ui.run(async signal => {
    const sub = await b.subscription(knownID.value, signal)
    await router.push({ name: 'subscription-detail', params: { subscriptionId: sub.id } })
    return true
  })
}
onMounted(list.load)
</script>
<template>
  <LiveFrame :title="l('subscriptions')" :busy="busy" :error="error" :notice="notice">
    <template #actions>
      <RouterLink class="primary-link" :to="{ name: 'subscription-new' }"><Icon name="plus" :size="16" /> {{ l('newConfig') }}</RouterLink>
    </template>

    <section class="panel">
      <div class="toolbar">
        <input v-model="search" type="search" :placeholder="l('searchPlaceholder')" :aria-label="l('searchPlaceholder')" />
        <LivePager :page="number" :previous="previous" :next="!!data?.next_cursor" :busy="busy" @previous="list.back" @next="list.next" @refresh="list.refresh" />
      </div>

      <EmptyState v-if="data && !data.items.length" icon="subscriptions" :title="l('empty')" :body="l('emptyHint')">
        <RouterLink class="primary-link" :to="{ name: 'subscription-new' }"><Icon name="plus" :size="16" /> {{ l('newConfig') }}</RouterLink>
      </EmptyState>
      <p v-else-if="data && !filteredItems.length" class="muted">{{ l('empty') }}</p>
      <div v-else class="sub-list">
        <article v-for="sub in filteredItems" :key="sub.id" class="sub-row">
          <div class="sub-main">
            <h2><RouterLink :to="{ name: 'subscription-detail', params: { subscriptionId: sub.id } }">{{ sub.name }}</RouterLink></h2>
            <div class="sub-meta muted">
              <span>{{ l('expiry') }}: {{ date(sub.expires_at) }}</span>
              <span>r{{ sub.revision }}</span>
            </div>
          </div>
          <div class="sub-badges">
            <StatusBadge :status="authorization(sub)" :label="l(authorization(sub))" />
            <StatusBadge :status="sub.sync" />
            <LivePin :pin="sub.profile" />
            <RouterLink class="row-action" :to="{ name: 'subscription-detail', params: { subscriptionId: sub.id } }">{{ l('view') }}</RouterLink>
          </div>
        </article>
      </div>
    </section>

    <details class="panel advanced-box">
      <summary>{{ l('knownID') }}</summary>
      <form class="lookup-form" @submit.prevent="openKnown">
        <label>{{ l('knownID') }}
          <input v-model.trim="knownID" autocomplete="off" placeholder="sub_..." :aria-invalid="invalidID" />
        </label>
        <p v-if="invalidID" class="field-error">{{ l('invalidID') }}</p>
        <button type="submit" :disabled="busy || !knownID || invalidID">{{ l('load') }}</button>
      </form>
    </details>
  </LiveFrame>
</template>
<style scoped>
.toolbar { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 14px; }
.toolbar input { flex: 1; min-width: 180px; max-width: 340px; }
.sub-list { display: grid; }
.sub-row { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px 18px; padding: 16px 0; border-top: 1px solid var(--color-border); }
.sub-main h2 { margin: 0 0 4px; font-size: 16px; }
.sub-meta { display: flex; gap: 12px; flex-wrap: wrap; font-size: 13px; }
.sub-badges { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.row-action { padding: 6px 12px; border-radius: 9px; background: var(--tint); color: var(--color-primary); font-size: 13px; font-weight: 550; }
.row-action:hover { background: var(--tint-strong); }
.lookup-form { display: grid; gap: 10px; margin-top: 12px; justify-items: start; }
.lookup-form label { width: min(440px, 100%); }
</style>
