<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { useB11, useCursor } from '../../data/b11/ui'
import LiveFrame from '../subscriptions/LiveFrame.vue'
import LivePager from '../subscriptions/LivePager.vue'
import LivePin from '../subscriptions/LivePin.vue'
import LiveCatalogEditor from './LiveCatalogEditor.vue'
import EmptyState from '../../components/EmptyState.vue'
import Icon from '../../components/Icon.vue'

const ui = useB11(), { b, l, busy, error, notice } = ui
const profiles = useCursor(ui, (cursor, signal) => b.profiles({ cursor, limit: 25 }, signal))
const sets = useCursor(ui, (cursor, signal) => b.domainSets({ cursor, limit: 25 }, signal))
const tab = ref<'profiles' | 'sets'>('profiles')
const editing = ref(false), setID = ref<string>()

function edit(id?: string) { setID.value = id; editing.value = true }
async function reload() { await profiles.load(); await sets.load() }
onMounted(reload)
</script>
<template>
  <LiveCatalogEditor v-if="editing" :key="setID ?? 'new'" kind="domain-sets" :id="setID" @saved="id => { setID = id }" @close="editing = false; reload()" />
  <LiveFrame v-else :title="l('profiles')" :busy="busy" :error="error" :notice="notice">
    <template #actions>
      <RouterLink :to="{ name: 'subscriptions' }">{{ l('subscriptions') }}</RouterLink>
      <RouterLink v-if="tab === 'profiles'" class="primary-link" :to="{ name: 'profile-new' }"><Icon name="plus" :size="16" /> {{ l('create') }} {{ l('profile') }}</RouterLink>
      <button v-else type="button" class="primary" :disabled="busy" @click="edit()"><Icon name="plus" :size="16" /> {{ l('create') }} {{ l('sets') }}</button>
    </template>

    <div class="tabs-bar" role="tablist">
      <button type="button" role="tab" :class="{ active: tab === 'profiles' }" :aria-selected="tab === 'profiles'" @click="tab = 'profiles'">{{ l('profiles') }}</button>
      <button type="button" role="tab" :class="{ active: tab === 'sets' }" :aria-selected="tab === 'sets'" @click="tab = 'sets'">{{ l('sets') }}</button>
    </div>

    <template v-if="tab === 'profiles'">
      <EmptyState v-if="profiles.data.value && !profiles.data.value.items.length" icon="rule-profiles" :title="l('empty')" :body="l('sets')">
        <RouterLink class="primary-link" :to="{ name: 'profile-new' }"><Icon name="plus" :size="16" /> {{ l('create') }} {{ l('profile') }}</RouterLink>
      </EmptyState>
      <div v-else class="catalog-grid">
        <article v-for="p in profiles.data.value?.items" :key="p.pin.id" class="card item-card">
          <div class="item-head">
            <h2><RouterLink :to="{ name: 'profile-edit', params: { profileId: p.pin.id } }">{{ p.name }}</RouterLink></h2>
            <RouterLink class="row-action" :to="{ name: 'profile-edit', params: { profileId: p.pin.id } }">{{ l('edit') }}</RouterLink>
          </div>
          <LivePin :pin="p.pin" />
        </article>
      </div>
      <LivePager v-if="profiles.previous.value || profiles.data.value?.next_cursor" :page="profiles.number.value" :previous="profiles.previous.value" :next="!!profiles.data.value?.next_cursor" :busy="busy" @previous="profiles.back" @next="profiles.next" @refresh="profiles.refresh" />
    </template>

    <template v-else>
      <EmptyState v-if="sets.data.value && !sets.data.value.items.length" icon="rule-profiles" :title="l('sets')" :body="l('domains')">
        <button type="button" class="primary" :disabled="busy" @click="edit()"><Icon name="plus" :size="16" /> {{ l('create') }} {{ l('sets') }}</button>
      </EmptyState>
      <div v-else class="catalog-grid">
        <article v-for="s in sets.data.value?.items" :key="s.pin.id" class="card item-card">
          <div class="item-head">
            <h2>{{ s.name }}</h2>
            <button type="button" :disabled="busy" @click="edit(s.pin.id)">{{ l('edit') }}</button>
          </div>
          <LivePin :pin="s.pin" />
        </article>
      </div>
      <LivePager v-if="sets.previous.value || sets.data.value?.next_cursor" :page="sets.number.value" :previous="sets.previous.value" :next="!!sets.data.value?.next_cursor" :busy="busy" @previous="sets.back" @next="sets.next" @refresh="sets.refresh" />
    </template>
  </LiveFrame>
</template>
<style scoped>
.tabs-bar { margin-bottom: 18px; }
.catalog-grid { display: grid; gap: 12px; }
.item-card { display: grid; gap: 8px; }
.item-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
.item-head h2 { margin: 0; font-size: 16px; }
.row-action { padding: 6px 12px; border-radius: 9px; background: var(--tint); color: var(--color-primary); font-size: 13px; font-weight: 550; }
.row-action:hover { background: var(--tint-strong); }
</style>
