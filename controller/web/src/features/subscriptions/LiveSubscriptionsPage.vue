<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { useB11, useCursor } from '../../data/b11/ui'
import { authorization } from '../../data/b11/state'
import LiveFrame from './LiveFrame.vue'
import LivePager from './LivePager.vue'
import LivePin from './LivePin.vue'
const ui = useB11(), { b, l, date, busy, error, notice } = ui, router = useRouter()
const list = useCursor(ui,(cursor,signal) => b.subscriptions({ cursor,limit: 25 },signal)), { data, number, previous } = list
const knownID = ref('')
const invalidID = computed(() => !!knownID.value && !/^[a-z][a-z0-9_]{0,23}_[0-9a-f]{32}$/.test(knownID.value))
function openKnown() { if (!knownID.value || invalidID.value) return
  void ui.run(async signal => { const sub = await b.subscription(knownID.value,signal); await router.push({ name: 'subscription-detail',params: { subscriptionId: sub.id } }); return true }) }
onMounted(list.load)
</script>
<template><LiveFrame :title="l('subscriptions')" :busy="busy" :error="error" :notice="notice">
  <template #actions>
    <RouterLink class="primary-link" :to="{name:'subscription-new'}">＋ {{ l('newConfig') }}</RouterLink>
  </template>
  <details class="panel">
    <summary>{{ l('knownID') }}</summary>
    <form @submit.prevent="openKnown">
      <label>{{ l('knownID') }}<input v-model.trim="knownID" autocomplete="off" :aria-invalid="invalidID"></label>
      <p v-if="invalidID" class="field-error">{{ l('invalidID') }}</p>
      <button :disabled="busy || !knownID || invalidID">{{ l('load') }}</button>
    </form>
  </details>
  <LivePager :page="number" :previous="previous" :next="!!data?.next_cursor" :busy="busy" @previous="list.back" @next="list.next" @refresh="list.refresh" />
  <p v-if="data && !data.items.length">{{ l('empty') }}</p>
  <article v-for="sub in data?.items" :key="sub.id" class="card"><h2><RouterLink :to="{name:'subscription-detail',params:{subscriptionId:sub.id}}">{{ sub.name }}</RouterLink></h2><code>{{ sub.id }} / {{ sub.revision }}</code><p>{{ l('authorization') }}: {{ l(authorization(sub)) }}</p><p>{{ l('expiry') }}: {{ date(sub.expires_at) }}</p><p>{{ l('sync') }}: {{ sub.sync }}</p><LivePin :pin="sub.profile" /></article>

</LiveFrame></template>
