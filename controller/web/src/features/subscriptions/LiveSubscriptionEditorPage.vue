<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import HelpTip from '../../components/HelpTip.vue'
import EmptyState from '../../components/EmptyState.vue'
import { selectedUDP, dnsExample, dnsLines as lines, hasDomainBusinessDNS, resolverDiagnostic, type Resolver } from './live-form'
import TrafficBadge from '../../components/TrafficBadge.vue'
import TrafficToggle from '../../components/TrafficToggle.vue'
import Icon from '../../components/Icon.vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import type { ClientPreferencesWire, PinWire, RouteWire, SubscriptionWire } from '../../data/contracts'
import { useB11, useCursor, useIntent, useMemoryForm, requireReview } from '../../data/b11/ui'
import { toLocal, toUTC } from '../../data/b11/state'
import { samePin } from '../../data/task-references'
import { APIError } from '../../data/errors'
import LiveFrame from './LiveFrame.vue'
import LivePager from './LivePager.vue'
import LivePin from './LivePin.vue'
import RuleSource from '../rule-profiles/RuleSource.vue'
import { fallbackOf, referencedSets, templates, validateRuleLines } from '../rule-profiles/live-rules'

const ui = useB11(), { b, l, date, busy, error, notice } = ui, route = useRoute(), router = useRouter()
const id = typeof route.params.subscriptionId === 'string' ? route.params.subscriptionId : undefined
const sub = shallowRef<SubscriptionWire>(), revision = ref(0), selected = ref<PinWire[]>([]), profile = shallowRef<PinWire>()
const { t } = useI18n()
const routing = (key: string, args: Record<string, string | number> = {}) => t('features.subscriptions.routing.' + key, args)
const help = (key: string, params: Record<string, string | number> = {}) => t('features.subscriptions.formHelp.' + key, params)
const chosenRoutes = reactive(new Map<string, RouteWire>())
const udpOnly = ref(false)
const checkedUnknown = ref(false)
const routeOptions = ref<HTMLElement>()
const modeOptions = ref<HTMLElement>()
const newRules = ref(templates.split)
const useNewRules = ref(!id)
const created = shallowRef<{ pin: PinWire; name: string; source: string }>()
const advanced = ref(false)
const customize = ref(false)
const expiryPreset = ref<'30' | '90' | '365' | 'custom'>('30')

const rulesError = computed(() => {
  if (!useNewRules.value) return profile.value ? '' : help('profile')
  if (!fallbackOf(newRules.value)) return help('requiredSource')
  if (validateRuleLines(newRules.value).length) return help('rules')
  return referencedSets(newRules.value).size ? routing('useCatalog') : ''
})

const form = reactive({
  name: id ? '' : 'Mihomo',
  expiry: id ? '' : toLocal(new Date(Date.now() + 30 * 86400000).toISOString()),
  ...dnsExample,
})
const conflicted = ref(false)
const routes = useCursor(ui, (cursor, signal) => b.routes({ cursor, limit: 25 }, signal))
const profiles = useCursor(ui, (cursor, signal) => b.profiles({ cursor, limit: 25 }, signal))
const preferences = shallowRef<ClientPreferencesWire>({
  mode: 'system_proxy', ipv6: false, business_udp: false, all_routes_group: true,
  auto_select: true, group_by_exit: false, selections: [], dns: { bootstrap: [], proxy_servers: [], business: [] },
})
const resolvers: Resolver[] = ['bootstrap', 'proxy', 'direct', 'business']

const publishedList = computed(() => routes.data.value?.items.filter(r => r.published) ?? [])
const showBusinessWarning = computed(() => hasDomainBusinessDNS(form.business))
const udp = computed({
  get: () => preferences.value.business_udp,
  set(value: boolean) { preferences.value = { ...preferences.value, business_udp: value } },
})
const modeConflict = computed(() => udp.value && preferences.value.mode !== 'tun')
const activeEntries = computed(() => new Map(sub.value?.entries.filter(e => !e.revoked_at).map(e => [e.route.id, e])))
const selectedByID = computed(() => new Map(selected.value.map(pin => [pin.id, pin])))
function describeRoute(pin: PinWire, item?: RouteWire) {
  const entry = activeEntries.value.get(pin.id)
  return { pin, name: item?.name ?? entry?.name ?? pin.id, udp: selectedUDP(pin, item, entry),
    newer: item?.published && item.published.revision > pin.revision ? item.published.revision : undefined }
}
const choices = computed(() => publishedList.value.map(item => {
  const selectedPin = selectedByID.value.get(item.pin.id)
  // Keep the subscribed revision until the user explicitly adopts an update.
  const pin = selectedPin ?? activeEntries.value.get(item.pin.id)?.route ?? item.published!
  return { ...describeRoute(pin, chosenRoutes.get(pin.id) ?? item), selected: !!selectedPin, item }
}))
const visibleChoices = computed(() => choices.value.filter(c => !udpOnly.value || c.udp === true))
const chosen = computed(() => selected.value.map(pin => describeRoute(pin, chosenRoutes.get(pin.id) ?? publishedList.value.find(r => r.pin.id === pin.id))))
const incompatible = computed(() => chosen.value.filter(c => c.udp === false))
const unknown = computed(() => chosen.value.filter(c => c.udp === undefined))
const unresolved = computed(() => [...incompatible.value, ...unknown.value])
const confirmedChoices = computed(() => udp.value ? chosen.value.filter(c => c.udp === true) : chosen.value)
const udpBlocked = computed(() => modeConflict.value || (udp.value && incompatible.value.length > 0))
const needsUDPCheck = computed(() => udp.value && unknown.value.length > 0)
watch(udp, on => { if (!on) udpOnly.value = false })
watch(publishedList, items => {
  for (const item of items) if (selectedByID.value.has(item.pin.id)) chosenRoutes.set(item.pin.id, item)
})

function setExpiryPreset(preset: '30' | '90' | '365' | 'custom') {
  expiryPreset.value = preset
  if (preset === 'custom') return
  const days = Number(preset)
  form.expiry = toLocal(new Date(Date.now() + days * 86400000).toISOString())
  touched.add('expiry')
}

function selectAllPublished() {
  for (const choice of visibleChoices.value) if (!choice.selected && (!udp.value || choice.udp === true)) toggle(choice.pin, choice.item)
}

function clientPreferences(): ClientPreferencesWire {
  const current = preferences.value
  const ids = new Set(sub.value?.entries.filter(e => !e.revoked_at && selected.value.some(p => samePin(p, e.route))).map(e => e.id))
  return {
    ...current,
    all_routes_group: current.all_routes_group || !!current.auto_select || useNewRules.value,
    selections: current.selections.filter(s => ids.has(s.selected_entry_id)),
    dns: {
      bootstrap: lines(form.bootstrap),
      proxy_servers: lines(form.proxy),
      business: lines(form.business),
      ...(form.direct.trim() ? { direct: lines(form.direct) } : {}),
    },
  }
}

const snapshot = () => ({
  name: form.name, expiry: id ? sub.value?.expires_at : form.expiry, revision: revision.value, routes: selected.value,
  profile: useNewRules.value ? newRules.value : profile.value, preferences: clientPreferences(),
})
const memory = useMemoryForm(snapshot, () => l('leave')), review = requireReview(snapshot), action = useIntent(ui)
const touched = reactive(new Set<string>())
const tried = ref(false)

function fillDNS() { Object.assign(form, dnsExample) }
const expiryValid = () => Date.parse(id ? sub.value?.expires_at ?? '' : form.expiry) > Date.now()
function fieldError(key: 'name' | 'expiry' | Resolver) {
  if (!tried.value && !touched.has(key)) return ''
  if (key === 'name') return form.name.trim() ? '' : help('name')
  if (key === 'expiry') return expiryValid() ? '' : l('expiryInvalid')
  if (key === 'direct' && !form.direct.trim() && id && !sub.value?.preferences.dns.direct) return ''
  const diag = resolverDiagnostic(key, form[key])
  return diag.key ? help(diag.key, { line: diag.line ?? 1 }) : ''
}

watch([selected, udp], () => { checkedUnknown.value = false })
function showConflict() {
  const section = modeConflict.value ? modeOptions.value : routeOptions.value
  section?.focus({ preventScroll: true })
  section?.scrollIntoView({ block: 'start' })
}
async function verifyUDP() {
  const pending = unknown.value
  const checked = await ui.run(async signal => {
    for (let i = 0; i < pending.length; i += 8) {
      const batch = pending.slice(i, i + 8)
      const results = await Promise.all(batch.map(({ pin }) => b.route(pin.id, signal)))
      if (signal.aborted) return false
      for (const item of results) if (selectedByID.value.has(item.pin.id)) chosenRoutes.set(item.pin.id, item)
    }
    return true
  })
  await nextTick()
  if (checked) {
    checkedUnknown.value = true
    showConflict()
  } else if (error.value) {
    document.querySelector('.subscription-editor .problem')?.scrollIntoView({ block: 'center' })
  }
}
function check() {
  tried.value = true
  const dnsError = resolvers.some(key => fieldError(key))
  if (dnsError) advanced.value = true
  if (rulesError.value) customize.value = true
  if (!form.name.trim() || !expiryValid() || !selected.value.length || rulesError.value || dnsError) {
    requestAnimationFrame(() => document.querySelector('.subscription-form .field-error')?.scrollIntoView({ block: 'center' }))
    return
  }
  if (udpBlocked.value || needsUDPCheck.value) { showConflict(); return }
  review.confirm()
  if (!id) save()
  else void nextTick(() => document.querySelector('.subscription-form .summary-card')?.scrollIntoView({ block: 'center' }))
}

const disabled = computed(() => busy.value || action.pending.value || !!sub.value?.revoked_at)
watch(error, e => { if (e?.status === 409) { review.invalidate(); conflicted.value = true } })

function toggle(pin: PinWire, item?: RouteWire) {
  if (selectedByID.value.has(pin.id)) {
    selected.value = selected.value.filter(p => p.id !== pin.id)
    chosenRoutes.delete(pin.id)
  } else if (item) {
    chosenRoutes.set(pin.id, item)
    selected.value = [...selected.value, pin]
  }
}

async function load() {
  if (id) {
    const value = await ui.run(signal => b.subscription(id, signal))
    if (!value) return
    sub.value = value; revision.value = value.revision; form.name = value.name; form.expiry = toLocal(value.expires_at)
    expiryPreset.value = 'custom'
    selected.value = value.entries.filter(e => !e.revoked_at).map(e => e.route); profile.value = value.profile
    // Older configurations omit the mode. Their generated client uses TUN.
    preferences.value = { ...value.preferences, mode: value.preferences.mode || 'tun' }
    form.bootstrap = value.preferences.dns.bootstrap.join('\n')
    form.proxy = value.preferences.dns.proxy_servers.join('\n')
    form.business = value.preferences.dns.business.join('\n')
    form.direct = value.preferences.dns.direct?.join('\n') ?? ''
  }
  memory.markSaved(); await routes.load(); await profiles.load()
}

function chooseProfile(pin: PinWire) { profile.value = pin; useNewRules.value = false }
function selectTemplate(event: Event) {
  const field = event.target as HTMLSelectElement
  const value = field.value
  field.value = template.value
  if (!Object.hasOwn(templates, value)) return
  if (!Object.values(templates).includes(newRules.value) && !window.confirm(routing('replace'))) return
  newRules.value = templates[value as keyof typeof templates]
}
const template = computed(() => Object.keys(templates).find(key => templates[key as keyof typeof templates] === newRules.value) ?? '')

function setAuto(enabled: boolean) {
  const current = preferences.value
  preferences.value = { ...current, auto_select: enabled, selections: enabled ? current.selections.filter(c => c.name !== 'All-Proxies') : current.selections }
}
function selectMode(value: string) {
  if (value === 'tun' || value === 'system_proxy') preferences.value = { ...preferences.value, mode: value }
}

function save() {
  if (udpBlocked.value || needsUDPCheck.value) { review.invalidate(); showConflict(); return }
  if (!review.valid.value || rulesError.value || !selected.value.length) { ui.error.value = new APIError({ code: 'REVIEW_REQUIRED' }); return }
  let expires_at: string
  try { expires_at = id ? sub.value!.expires_at : toUTC(form.expiry); if (Date.parse(expires_at) <= Date.now()) throw new Error() }
  catch { ui.notice.value = l('expiryInvalid'); return }
  const request = { id, revision: revision.value, name: form.name.trim(), expires_at, routes: [...selected.value], preferences: clientPreferences() }
  const source = newRules.value
  const selectedProfile = useNewRules.value ? undefined : profile.value
  void action.submit(() => {
    const reuse = created.value?.name === request.name && created.value.source === source ? created.value.pin : undefined
    let pin = selectedProfile ?? reuse
    const create = pin ? undefined : b.profileIntent({ revision: 0, name: request.name, source, sets: [] })
    let write: ReturnType<typeof b.subscriptionIntent> | undefined
    return {
      async execute(signal: AbortSignal) {
        if (!pin) {
          pin = (await create!.execute(signal)).pin
          created.value = { pin, source, name: request.name }
        }
        write ??= b.subscriptionIntent({ ...request, profile: pin })
        return write.execute(signal)
      },
    }
  }, value => {
    memory.markSaved()
    void router.push({ name: 'subscription-detail', params: { subscriptionId: value.id } })
  })
}
const current = shallowRef<SubscriptionWire>()
async function readCurrent() { current.value = await ui.run(signal => b.subscription(id!, signal)); review.invalidate() }
onMounted(load)
</script>

<template>
  <LiveFrame class="subscription-editor" :title="help(id ? 'edit' : 'create')" :busy="busy" :error="error" :notice="notice">
    <template #actions>
      <RouterLink :to="{ name: 'subscriptions' }">← {{ l('back') }}</RouterLink>
    </template>

    <fieldset class="panel subscription-form" :disabled="disabled || (!!id && !sub)">
      <div class="columns">
        <label>{{ l('name') }}
          <input v-model="form.name" maxlength="100" autocomplete="off" placeholder="Mihomo · 01" @input="touched.add('name')" :aria-invalid="!!fieldError('name')" />
          <span v-if="fieldError('name')" class="field-error">{{ fieldError('name') }}</span>
        </label>
        <div class="expiry">
          <label for="subscription-expiry">{{ l('expiry') }} <HelpTip :text="help('expiry')" /></label>
          <div v-if="!id" class="preset-pills" role="group">
            <button type="button" :class="{ active: expiryPreset === '30' }" @click="setExpiryPreset('30')">{{ l('expiryPreset30') }}</button>
            <button type="button" :class="{ active: expiryPreset === '90' }" @click="setExpiryPreset('90')">{{ l('expiryPreset90') }}</button>
            <button type="button" :class="{ active: expiryPreset === '365' }" @click="setExpiryPreset('365')">{{ l('expiryPreset365') }}</button>
            <button type="button" :class="{ active: expiryPreset === 'custom' }" @click="setExpiryPreset('custom')">{{ l('expiryPresetCustom') }}</button>
          </div>
          <input id="subscription-expiry" v-model="form.expiry" type="datetime-local" :disabled="!!id" @input="expiryPreset = 'custom'; touched.add('expiry')" :aria-invalid="!!fieldError('expiry')" />
          <span v-if="fieldError('expiry')" class="field-error">{{ fieldError('expiry') }}</span>
        </div>
      </div>

      <p v-if="sub" class="muted">{{ l('routeChange') }} {{ l('renewHint') }}</p>
      <section ref="modeOptions" class="mode-options" tabindex="-1" aria-labelledby="mode-title">
        <h2 id="mode-title">{{ routing('mode') }}</h2>
        <div class="mode-grid">
          <label v-for="mode in (['system_proxy', 'tun'] as const)" :key="mode" class="mode-card" :class="{ active: preferences.mode === mode }">
            <input type="radio" name="network-mode" :value="mode" :checked="preferences.mode === mode" @change="selectMode(mode)" />
            <span>
              <strong>{{ routing(mode === 'tun' ? 'tunTitle' : 'systemTitle') }}</strong>
              <small>{{ routing(mode === 'tun' ? 'tunHint' : 'systemHint') }}</small>
            </span>
          </label>
        </div>
        <TrafficToggle v-model="udp" test-id="subscription-business-udp" :title="routing('udp')" :hint="routing(udp ? 'udpHintOn' : 'udpHintOff')">
          <template v-if="modeConflict" #default>
            <div role="alert" class="fix-mode">
              <Icon name="alert" :size="17" />
              <span>{{ routing('udpMode') }}</span>
              <button type="button" data-testid="use-tun" @click="selectMode('tun')">{{ routing('switchTUN') }}</button>
            </div>
          </template>
        </TrafficToggle>
      </section>

      <section ref="routeOptions" class="route-options" tabindex="-1" aria-labelledby="routes-title">
        <div class="section-head">
          <h2 id="routes-title">{{ l('routes') }} <small aria-live="polite">{{ routing('chosenCount', { count: selected.length }) }}</small></h2>
          <div class="route-tools">
            <label v-if="publishedList.length" class="inline-check"><input v-model="udpOnly" type="checkbox" data-testid="udp-filter" />{{ routing('udpOnly') }}</label>
            <button v-if="publishedList.length > 1" type="button" class="text-button"
              :disabled="!visibleChoices.some(c => !c.selected && (!udp || c.udp === true))" @click="selectAllPublished">
              {{ routing(udp || udpOnly ? 'selectUDPPage' : 'selectPage') }}
            </button>
          </div>
        </div>
        <p v-if="tried && !selected.length" class="field-error">{{ help('routes') }}</p>
        <div v-if="confirmedChoices.length" class="chip-list">
          <button v-for="choice in confirmedChoices" :key="choice.pin.id" type="button" class="chip"
            :aria-label="routing('removeRoute', { name: choice.name, revision: choice.pin.revision })" @click="toggle(choice.pin)">
            {{ choice.name }} · r{{ choice.pin.revision }} <span aria-hidden="true">×</span>
          </button>
        </div>
        <div v-if="udp && selected.length" class="compatibility" aria-live="polite" :class="{ attention: unresolved.length }">
          <Icon :name="incompatible.length ? 'alert' : unknown.length ? 'info' : 'check'" :size="17" />
          <div>
            <strong>{{ routing('compatibleCount', { count: confirmedChoices.length, total: selected.length }) }}</strong>
            <p v-if="incompatible.length">{{ routing('incompatible') }}</p>
            <p v-if="unknown.length">
              {{ routing(checkedUnknown ? 'unknownAfter' : 'unknownBefore') }}
              <button type="button" class="text-button" @click="verifyUDP">{{ routing('verifyUDP') }}</button>
            </p>
            <div v-for="c in unresolved" :key="c.pin.id" class="fix-route">
              <span>{{ c.name }} · r{{ c.pin.revision }} · {{ routing(c.udp === false ? 'tcpOnly' : 'udpUnknown') }}</span>
              <button type="button" class="text-button" :aria-label="routing('removeRoute', { name: c.name, revision: c.pin.revision })" @click="toggle(c.pin)">{{ routing('remove') }}</button>
            </div>
            <p v-if="id && unresolved.some(c => c.newer)">
              {{ routing('adoptHint') }}
              <RouterLink :to="{ name: 'subscription-detail', params: { subscriptionId: id } }">{{ routing('viewSubscription') }} →</RouterLink>
            </p>
          </div>
        </div>
        <EmptyState v-if="routes.data.value && !publishedList.length" icon="routes" :title="l('noRoutes')" :body="t('features.routes.emptyBody')">
          <RouterLink class="primary-link" :to="{ name: 'route-new' }">{{ l('goCreateRoute') }}</RouterLink>
        </EmptyState>
        <div v-else-if="publishedList.length && !visibleChoices.length" class="no-matches">
          {{ routing('noUDP') }} <button type="button" class="text-button" @click="udpOnly = false">{{ routing('showAll') }}</button>
        </div>
        <div v-else-if="visibleChoices.length" class="route-choices">
          <div v-for="choice in visibleChoices" :key="choice.pin.id" class="route-row" :class="{ selected: choice.selected }">
            <label class="route-check">
              <input type="checkbox" :checked="choice.selected" @change="toggle(choice.pin, choice.item)" />
              <span class="route-name">{{ choice.name }}<small v-if="choice.newer">{{ routing('pinnedVersion', { current: choice.pin.revision, latest: choice.newer }) }}</small></span>
              <TrafficBadge :udp="choice.udp" />
            </label>
            <LivePin :pin="choice.pin" />
          </div>
        </div>
        <LivePager v-if="routes.previous.value || routes.data.value?.next_cursor" :page="routes.number.value" :previous="routes.previous.value" :next="!!routes.data.value?.next_cursor" :busy="busy" @previous="routes.back" @next="routes.next" @refresh="routes.refresh" />
        <label class="inline-check">
          <input type="checkbox" :checked="preferences.auto_select" @change="setAuto(($event.target as HTMLInputElement).checked)" />
          {{ routing('auto') }}
        </label>
        <p v-if="preferences.auto_select" class="field-hint">{{ routing('autoHelp') }}</p>
      </section>

      <h2>{{ l('profile') }}</h2>
      <div v-if="id || profiles.data.value?.items.length" class="tabs-bar">
        <button type="button" :class="{ active: useNewRules }" :aria-pressed="useNewRules" @click="useNewRules = true">{{ routing('inline') }}</button>
        <button type="button" :class="{ active: !useNewRules }" :aria-pressed="!useNewRules" @click="useNewRules = false">{{ routing('existing') }}</button>
      </div>

      <template v-if="useNewRules">
        <select :aria-label="routing('template')" :value="template" @change="selectTemplate">
          <option v-if="!template" disabled value="">{{ routing('custom') }}</option>
          <option v-for="(_, key) in templates" :key="key" :value="key">{{ routing(key) }}</option>
        </select>
        <p class="muted">{{ routing('inlineHint') }}</p>
        <p v-if="template === 'geo'" class="callout warning">{{ routing('geoHelp') }}</p>
        <details :open="customize" @toggle="customize = ($event.target as HTMLDetailsElement).open">
          <summary>{{ routing('customize') }}</summary>
          <RuleSource v-model="newRules" compact />
        </details>
      </template>
      <template v-else>
        <LivePin v-if="profile && !profiles.data.value?.items.some(p => p.pin.id === profile?.id && p.pin.revision === profile?.revision)" :pin="profile" />
        <article v-for="item in profiles.data.value?.items" :key="item.pin.id" class="card profile-choice">
          <button type="button" :aria-pressed="profile?.id === item.pin.id && profile.revision === item.pin.revision" @click="chooseProfile(item.pin)">{{ item.name }}</button>
          <LivePin :pin="item.pin" />
        </article>
        <LivePager v-if="profiles.previous.value || profiles.data.value?.next_cursor" :page="profiles.number.value" :previous="profiles.previous.value" :next="!!profiles.data.value?.next_cursor" :busy="busy" @previous="profiles.back" @next="profiles.next" @refresh="profiles.refresh" />
      </template>
      <p v-if="tried && rulesError" class="field-error">{{ rulesError }}</p>

      <details :open="advanced" @toggle="advanced = ($event.target as HTMLDetailsElement).open">
        <summary>{{ routing('dnsTitle') }}</summary>
        <p class="muted">{{ help('dnsHelp') }}</p>
        <div class="bar">
          <button type="button" :disabled="resolvers.every(key => form[key] === dnsExample[key])" @click="fillDNS">{{ help('defaults') }}</button>
        </div>
        <div class="columns">
          <label v-for="key in resolvers" :key="key">{{ l(key === 'bootstrap' ? key : key + 'DNS') }} <HelpTip :text="help(key + 'Help')" />
            <textarea v-model="form[key]" :placeholder="dnsExample[key]" :aria-invalid="!!fieldError(key)" spellcheck="false" @input="touched.add(key)" />
            <span v-if="fieldError(key)" class="field-error">{{ fieldError(key) }}</span>
          </label>
        </div>
        <p v-if="showBusinessWarning" class="callout warning">{{ help('businessDomainWarning') }}</p>
      </details>

      <p v-if="!id && resolvers.every(key => form[key] === dnsExample[key])" class="muted">{{ routing('dnsDefault') }}</p>

      <div class="form-submit">
        <span>{{ routing(preferences.mode === 'tun' ? 'tunTitle' : 'systemTitle') }}</span>
        <TrafficBadge v-if="!udpBlocked && (!udp || selected.length)" :udp="udp && unknown.length ? undefined : udp" />
        <button v-if="udpBlocked" type="button" class="text-button" @click="showConflict">{{ routing(modeConflict ? 'fixMode' : 'fixRoutes') }} ↑</button>
        <button v-if="needsUDPCheck && !udpBlocked" type="button" class="primary" @click="verifyUDP">{{ routing('verifyUDP') }}</button>
        <button v-else type="button" class="primary" :disabled="udpBlocked" @click="check">{{ id ? l('review') : routing('generate') }}</button>
      </div>

      <article v-if="id && review.valid.value && !udpBlocked && !needsUDPCheck" class="card summary-card">
        <h3>{{ form.name }}</h3>
        <p class="muted">{{ l('routes') }}: {{ selected.length }} · {{ l('expiry') }}: {{ date(toUTC(form.expiry)) }}</p>
        <p class="muted">{{ routing('mode') }} · {{ routing(preferences.mode === 'tun' ? 'tunTitle' : 'systemTitle') }}</p>
        <p>{{ routing(preferences.business_udp ? 'udpOn' : 'udpOff') }}</p>
        <button type="button" class="primary" @click="save">{{ l('save') }}</button>
      </article>
    </fieldset>

    <button v-if="action.replayable.value" type="button" :disabled="busy" @click="action.replay">{{ l('replay') }}</button>
    <div v-if="id && conflicted" class="panel">
      <button type="button" :disabled="busy" @click="readCurrent">{{ l('readCurrent') }}</button>
      <div v-if="current">
        <p>{{ l('current') }} r{{ current.revision }} <LivePin :pin="current.profile" /></p>
        <button type="button" @click="revision = current.revision; sub = current; form.expiry = toLocal(current.expires_at); review.invalidate(); conflicted = false">{{ l('adoptCurrent') }}</button>
      </div>
    </div>
  </LiveFrame>
</template>

<style scoped>
.subscription-editor { max-width: 960px; margin-inline: auto; }
.subscription-form { display: grid; grid-template-columns: minmax(0, 1fr); gap: 14px; }
.subscription-form .expiry label { margin-bottom: 6px; }
.chip-list .chip { max-width: 100%; overflow-wrap: anywhere; white-space: normal; text-align: left; }
.subscription-form details { margin: 8px 0; padding: 10px 16px; background: #fafafd; border: 1px solid var(--color-border); border-radius: 10px; }
.subscription-form summary { font-weight: 600; }
.subscription-form .bar { margin-top: 8px; }
.section-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
.section-head h2 { margin: 0; }
.section-head small, .mode-card small, .route-name small { font-size: 13px; color: var(--color-muted); font-weight: 400; }
.mode-card small, .route-name small { display: block; margin-top: 3px; }
.section-head small { margin-left: 6px; }
.mode-options, .route-options { scroll-margin: 90px 0; padding-top: 18px; border-top: 1px solid var(--color-border); }
.mode-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 255px), 1fr)); gap: 12px; margin-bottom: 12px; }
.mode-grid label.mode-card, .route-choices label.route-check, .subscription-form label.inline-check {
  display: flex; align-items: center; min-width: 0; gap: 10px; margin: 0; cursor: pointer;
}
.mode-grid label.mode-card { align-items: flex-start; border: 1px solid #dad7e4; border-radius: 12px; padding: 14px 16px; }
.mode-grid label.active { background: var(--tint); color: var(--color-primary); border-color: var(--color-primary); }
.subscription-form input:is([type=radio],[type=checkbox]) { flex: none; margin: 0; }
.mode-grid input[type=radio] { margin-top: 4px; }
.route-options, .route-choices { display: grid; grid-template-columns: minmax(0, 1fr); gap: 12px; }
.route-tools, .fix-mode, .fix-route, .form-submit { display: flex; align-items: center; gap: 6px 12px; flex-wrap: wrap; }
.route-tools, .form-submit { font-size: 13px; }
.route-options .field-hint { margin: -8px 0 0 26px; }
.route-choices { gap: 0; overflow: hidden; border-radius: 10px; border: 1px solid var(--color-border); }
.route-row { display: flex; align-items: center; gap: 0 12px; padding: 0 14px; flex-wrap: wrap; }
.route-row + .route-row { border-top: 1px solid var(--color-border); }
.route-row.selected { background: #faf5fc; }
.route-row:hover { background: #f6f5fa; }
.route-choices label.route-check { flex: 1 1 250px; padding: 12px 0; }
.route-name { margin-right: auto; overflow-wrap: anywhere; }
.route-row :deep(.pin) { max-width: 100%; padding: 5px 0; }
.compatibility { display: flex; gap: 9px; align-items: flex-start; border-radius: 10px; font-size: 13px; background: #e9f8f3; color: #12664f; padding: 12px 14px; }
.compatibility > svg { flex: none; margin-top: 2px; }
.compatibility > div { flex: 1; }
.compatibility.attention, .no-matches { color: #80470a; background: #fff6e7; }
.compatibility p { margin: 4px 0; color: inherit; }
.fix-mode { color: #834b08; }
.fix-mode button { margin-left: auto; }
.fix-route { justify-content: space-between; }
.fix-route button { padding: 2px 6px; min-height: 28px; }
.no-matches { padding: 8px 14px; border-radius: 10px; }
.form-submit { border-top: 1px solid var(--color-border); padding-top: 16px; }
.form-submit button.primary { margin-left: auto; font-size: 14px; }
@media (max-width: 560px) {
  .subscription-form .preset-pills { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
  .preset-pills button { font-size: 13px; padding-inline: 6px; }
  .fix-route button { margin-left: auto; }
  .fix-route span { flex: 1; }
  .form-submit button.primary { width: 100%; }
  .route-row :deep(.pin) { padding: 0 0 10px 26px; }
  .route-choices label.route-check { flex-basis: 100%; padding-bottom: 6px; }
}
.profile-choice { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.preset-pills { margin: 6px 0 8px; }
.summary-card { display: grid; gap: 8px; justify-items: start; }
</style>
