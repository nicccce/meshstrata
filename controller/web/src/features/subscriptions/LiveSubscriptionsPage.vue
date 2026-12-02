<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { useB11, useCursor } from '../../data/b11/ui'
import { authorization } from '../../data/b11/state'
import LiveFrame from './LiveFrame.vue'
import LivePager from './LivePager.vue'
import LivePin from './LivePin.vue'
const ui = useB11(), { b, l, date, busy, error, notice } = ui, router = useRouter()
const list = useCursor(ui,(cursor,signal) => b.subscriptions({ cursor,limit: 25 },signal)), { data, number, previous } = list
const knownID = ref('')
function openKnown() { void ui.run(async signal => { const sub = await b.subscription(knownID.value,signal); await router.push({ name: 'subscription-detail',params: { subscriptionId: sub.id } }); return true }) }
onMounted(list.load)
</script>
<template><LiveFrame :title="l('subscriptions')" :busy="busy" :error="error" :notice="notice">
  <div class="bar"><RouterLink :to="{name:'subscription-new'}">{{ l('create') }}</RouterLink><RouterLink :to="{name:'rule-profiles'}">{{ l('profiles') }}</RouterLink></div>
  <label>{{ l('knownID') }}<input v-model="knownID" autocomplete="off"></label><button :disabled="busy || !knownID" @click="openKnown">{{ l('load') }}</button>
  <LivePager :page="number" :previous="previous" :next="!!data?.next_cursor" :busy="busy" @previous="list.back" @next="list.next" @refresh="list.refresh" />
  <p v-if="data && !data.items.length">{{ l('empty') }}</p>
  <article v-for="sub in data?.items" :key="sub.id" class="card"><h2><RouterLink :to="{name:'subscription-detail',params:{subscriptionId:sub.id}}">{{ sub.name }}</RouterLink></h2><code>{{ sub.id }} / {{ sub.revision }}</code><p>{{ l('authorization') }}: {{ l(authorization(sub)) }}</p><p>{{ l('expiry') }}: {{ date(sub.expires_at) }} · {{ sub.expires_at }}</p><p>{{ l('sync') }}: {{ sub.sync }}</p><LivePin :pin="sub.profile" /></article>
  <p>{{ l('cleanupHint') }}</p><p>{{ l('unavailable') }}</p>
</LiveFrame></template>
