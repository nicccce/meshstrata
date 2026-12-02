<script setup lang="ts">
import { computed, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import type { ClientPreferencesWire, PinWire, SubscriptionWire } from '../../data/contracts'
import { useB11, useCursor, useIntent, useMemoryForm, requireReview } from '../../data/b11/ui'
import { toLocal, toUTC } from '../../data/b11/state'
import { APIError } from '../../data/errors'
import LiveFrame from './LiveFrame.vue'
import LivePager from './LivePager.vue'
import LivePin from './LivePin.vue'
const ui = useB11(), { b, l, date, busy, error, notice } = ui, route = useRoute(), router = useRouter()
const id = typeof route.params.subscriptionId === 'string' ? route.params.subscriptionId : undefined
const sub = shallowRef<SubscriptionWire>(), revision = ref(0), selected = ref<PinWire[]>([]), profile = shallowRef<PinWire>()
const form = reactive({ name:'', expiry:'', bootstrap:'', proxy:'', business:'' }), defaultConfirmed = ref(false), conflicted = ref(false)
const routes = useCursor(ui,(cursor,signal) => b.routes({ cursor,limit:25 },signal)), profiles = useCursor(ui,(cursor,signal) => b.profiles({ cursor,limit:25 },signal))
const preferences = shallowRef<ClientPreferencesWire>({ mode:'tun', ipv6:false, business_udp:false, all_routes_group:true, group_by_exit:true, selections:[], dns:{ bootstrap:[],proxy_servers:[],business:[] } })
const snapshot = () => ({ ...form,revision:revision.value,routes:selected.value,profile:profile.value,preferences:preferences.value })
const memory = useMemoryForm(snapshot,() => l('leave')), review = requireReview(snapshot), action = useIntent(ui)
const lines = (value: string) => value.split('\n').map(v => v.trim()).filter(Boolean)
const disabled = computed(() => busy.value || action.pending.value || !!sub.value?.revoked_at)
watch(error,e => { if (e?.status === 409) { review.invalidate(); conflicted.value=true } })
function toggle(pin: PinWire, checked: boolean) { selected.value = checked ? [...selected.value,pin] : selected.value.filter(p => p.id !== pin.id) }
async function load() {
  if (id) { const value = await ui.run(signal => b.subscription(id,signal)); if (!value) return
    sub.value=value; revision.value=value.revision; form.name=value.name; form.expiry=toLocal(value.expires_at); selected.value=value.entries.filter(e => !e.revoked_at).map(e => e.route); profile.value=value.profile; preferences.value=value.preferences
    form.bootstrap=value.preferences.dns.bootstrap.join('\n'); form.proxy=value.preferences.dns.proxy_servers.join('\n'); form.business=value.preferences.dns.business.join('\n')
  }
  memory.markSaved(); await routes.load(); await profiles.load()
}
async function createDefault() {
  await action.submit(() => b.defaultProfileIntent(l('defaultName'),defaultConfirmed.value),result => { profile.value=result.pin; preferences.value={...preferences.value,all_routes_group:true}; ui.notice.value=l('saved'); defaultConfirmed.value=false })
}
function save() {
  if (!review.valid.value || !profile.value || !selected.value.length) { ui.error.value=new APIError({ code:'REVIEW_REQUIRED' }); return }
  let expiry: string
  try { expiry=id ? sub.value!.expires_at : toUTC(form.expiry); if (Date.parse(expiry)<=Date.now()) throw new Error() } catch { ui.notice.value=l('expiryInvalid'); return }
  const activeIDs=new Set(sub.value?.entries.filter(e => selected.value.some(p => p.id===e.route.id)).map(e => e.id) ?? [])
  const prefs={ ...preferences.value, selections:preferences.value.selections.filter(s => activeIDs.has(s.selected_entry_id)), dns:{bootstrap:lines(form.bootstrap),proxy_servers:lines(form.proxy),business:lines(form.business)} }
  void action.submit(() => b.subscriptionIntent({ id,revision:revision.value,name:form.name,expires_at:expiry,profile:profile.value!,routes:selected.value,preferences:prefs }),value => { memory.markSaved(); void router.push({name:'subscription-detail',params:{subscriptionId:value.id}}) })
}
const current = shallowRef<SubscriptionWire>()
async function readCurrent() { current.value=await ui.run(signal => b.subscription(id!,signal)); review.invalidate() }
onMounted(load)
</script>
<template><LiveFrame :title="l(id ? 'edit' : 'create')" :busy="busy" :error="error" :notice="notice">
  <RouterLink :to="{name:'subscriptions'}">{{ l('back') }}</RouterLink><p>{{ l('memory') }}</p>
  <fieldset :disabled="disabled"><label>{{ l('name') }}<input v-model="form.name" maxlength="100" autocomplete="off"></label><label>{{ l('expiry') }}<input v-model="form.expiry" type="datetime-local" :disabled="!!id"></label>
  <p v-if="sub">{{ l('routeChange') }} {{ l('renewHint') }}</p><h2>{{ l('routes') }}</h2><p>{{ l('routePin') }}</p>
  <article v-for="pin in selected" :key="pin.id" class="card"><LivePin :pin="pin" /><button @click="toggle(pin,false)">− {{ l('routes') }}</button></article>
  <p v-if="routes.data.value && !routes.data.value.items.some(r=>r.published)">{{ l('noRoutes') }}</p>
  <label v-for="item in routes.data.value?.items.filter(r=>r.published)" :key="item.pin.id"><input type="checkbox" :checked="selected.some(p=>p.id===item.pin.id)" :disabled="selected.some(p=>p.id===item.pin.id)" @change="toggle(item.published!,true)">{{ item.name }} <LivePin :pin="item.published!" /></label>
  <LivePager :page="routes.number.value" :previous="routes.previous.value" :next="!!routes.data.value?.next_cursor" :busy="busy" @previous="routes.back" @next="routes.next" @refresh="routes.refresh" />
  <h2>{{ l('profile') }}</h2><LivePin v-if="profile" :pin="profile" />
  <article v-for="item in profiles.data.value?.items" :key="item.pin.id" class="card"><button @click="profile=item.pin">{{ l('select') }} {{ item.name }}</button><LivePin :pin="item.pin" /></article>
  <LivePager :page="profiles.number.value" :previous="profiles.previous.value" :next="!!profiles.data.value?.next_cursor" :busy="busy" @previous="profiles.back" @next="profiles.next" @refresh="profiles.refresh" />
  <label><input v-model="defaultConfirmed" type="checkbox">{{ l('defaultConfirm') }}</label><button :disabled="!defaultConfirmed" @click="createDefault">{{ l('createDefault') }}</button>
  <h2>{{ l('dns') }}</h2><label>{{ l('bootstrap') }}<textarea v-model="form.bootstrap" spellcheck="false" /></label><label>{{ l('proxyDNS') }}<textarea v-model="form.proxy" spellcheck="false" /></label><label>{{ l('businessDNS') }}<textarea v-model="form.business" spellcheck="false" /></label>
  <p>{{ l('allRoutes') }}: {{ l(preferences.all_routes_group?'checked':'unchecked') }}</p><p>{{ l('tun') }}</p><p>{{ l('safe') }}</p>
  <button :disabled="!form.name.trim() || !profile || !selected.length || !form.expiry" @click="review.confirm">{{ l('review') }}</button>
  <article v-if="review.valid.value" class="card"><p>{{ l('reviewed') }}</p><pre>{{ JSON.stringify(snapshot(),null,2) }}</pre><button @click="save">{{ l('save') }}</button></article></fieldset>
  <button v-if="action.replayable.value" :disabled="busy" @click="action.replay">{{ l('replay') }}</button>
  <div v-if="id && conflicted"><button :disabled="busy" @click="readCurrent">{{ l('readCurrent') }}</button><p v-if="current">{{ l('current') }} {{ current.revision }} <LivePin :pin="current.profile" /><pre>{{ JSON.stringify({name:current.name,expires_at:current.expires_at,routes:current.entries.map(e=>e.route)},null,2) }}</pre><button @click="revision=current.revision;sub=current;form.expiry=toLocal(current.expires_at);review.invalidate();conflicted=false">{{ l('adoptCurrent') }}</button></p></div>
</LiveFrame></template>
