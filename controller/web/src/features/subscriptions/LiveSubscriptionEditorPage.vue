<script setup lang="ts">
import { computed, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import HelpTip from '../../components/HelpTip.vue'
import EmptyState from '../../components/EmptyState.vue'
import { dnsExample, dnsLines as lines, hasDomainBusinessDNS, resolverDiagnostic, type Resolver } from './live-form'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import type { ClientPreferencesWire, PinWire, SubscriptionWire } from '../../data/contracts'
import { useB11, useCursor, useIntent, useMemoryForm, requireReview } from '../../data/b11/ui'
import { toLocal, toUTC } from '../../data/b11/state'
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
const routing = (key: string) => t('features.subscriptions.routing.' + key)
const help = (key: string, params: Record<string, string | number> = {}) => t('features.subscriptions.formHelp.' + key, params)
const labels = new Map<string, string>()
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

function setExpiryPreset(preset: '30' | '90' | '365' | 'custom') {
  expiryPreset.value = preset
  if (preset === 'custom') return
  const days = Number(preset)
  form.expiry = toLocal(new Date(Date.now() + days * 86400000).toISOString())
  touched.add('expiry')
}

function selectAllPublished() {
  for (const item of publishedList.value) {
    const pin = item.published!
    labels.set(pin.id, item.name)
    if (!selected.value.some(p => p.id === pin.id)) {
      selected.value = [...selected.value, pin]
    }
  }
}

function clientPreferences(): ClientPreferencesWire {
  const current = preferences.value
  const ids = new Set(sub.value?.entries.filter(e => selected.value.some(p => p.id === e.route.id)).map(e => e.id))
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

function check() {
  tried.value = true
  const dnsError = resolvers.some(key => fieldError(key))
  if (dnsError) advanced.value = true
  if (rulesError.value) customize.value = true
  if (!form.name.trim() || !expiryValid() || !selected.value.length || rulesError.value || dnsError) {
    requestAnimationFrame(() => document.querySelector('.subscription-form .field-error')?.scrollIntoView({ block: 'center' }))
    return
  }
  review.confirm()
  if (!id) save()
}

const disabled = computed(() => busy.value || action.pending.value || !!sub.value?.revoked_at)
watch(error, e => { if (e?.status === 409) { review.invalidate(); conflicted.value = true } })

function toggle(pin: PinWire, name: string) {
  labels.set(pin.id, name)
  selected.value = selected.value.some(p => p.id === pin.id) ? selected.value.filter(p => p.id !== pin.id) : [...selected.value, pin]
}

async function load() {
  if (id) {
    const value = await ui.run(signal => b.subscription(id, signal))
    if (!value) return
    sub.value = value; revision.value = value.revision; form.name = value.name; form.expiry = toLocal(value.expires_at)
    expiryPreset.value = 'custom'
    selected.value = value.entries.filter(e => !e.revoked_at).map(e => e.route); profile.value = value.profile; preferences.value = value.preferences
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
  <LiveFrame :title="help(id ? 'edit' : 'create')" :busy="busy" :error="error" :notice="notice">
    <template #actions>
      <RouterLink :to="{ name: 'subscriptions' }">← {{ l('back') }}</RouterLink>
    </template>

    <fieldset class="panel subscription-form" :disabled="disabled || (!!id && !sub)">
      <div class="columns">
        <label>{{ l('name') }}
          <input v-model="form.name" maxlength="100" autocomplete="off" placeholder="Mihomo · 01" @input="touched.add('name')" :aria-invalid="!!fieldError('name')" />
          <span v-if="fieldError('name')" class="field-error">{{ fieldError('name') }}</span>
        </label>
        <div>
          <label>{{ l('expiry') }} <HelpTip :text="help('expiry')" />
            <div v-if="!id" class="preset-pills" role="group">
              <button type="button" :class="{ active: expiryPreset === '30' }" @click="setExpiryPreset('30')">{{ l('expiryPreset30') }}</button>
              <button type="button" :class="{ active: expiryPreset === '90' }" @click="setExpiryPreset('90')">{{ l('expiryPreset90') }}</button>
              <button type="button" :class="{ active: expiryPreset === '365' }" @click="setExpiryPreset('365')">{{ l('expiryPreset365') }}</button>
              <button type="button" :class="{ active: expiryPreset === 'custom' }" @click="setExpiryPreset('custom')">{{ l('expiryPresetCustom') }}</button>
            </div>
            <input v-model="form.expiry" type="datetime-local" :disabled="!!id" @input="expiryPreset = 'custom'; touched.add('expiry')" :aria-invalid="!!fieldError('expiry')" />
            <span v-if="fieldError('expiry')" class="field-error">{{ fieldError('expiry') }}</span>
          </label>
        </div>
      </div>

      <p v-if="sub" class="muted">{{ l('routeChange') }} {{ l('renewHint') }}</p>
      <div class="section-head">
        <h2>{{ l('routes') }}</h2>
        <button v-if="publishedList.length > 1" type="button" @click="selectAllPublished">{{ l('selectAllRoutes') }}</button>
      </div>
      <p v-if="tried && !selected.length" class="field-error">{{ help('routes') }}</p>

      <div v-if="selected.length" class="chip-list">
        <button v-for="pin in selected" :key="pin.id" type="button" class="chip" @click="toggle(pin, labels.get(pin.id) ?? sub?.entries.find(e => e.route.id === pin.id)?.name ?? pin.id)">
          {{ labels.get(pin.id) ?? sub?.entries.find(e => e.route.id === pin.id)?.name ?? pin.id }} · r{{ pin.revision }} ×
        </button>
      </div>

      <EmptyState v-if="routes.data.value && !publishedList.length" icon="routes" :title="l('noRoutes')" :body="t('features.routes.emptyBody')">
        <RouterLink class="primary-link" :to="{ name: 'route-new' }">{{ l('goCreateRoute') }}</RouterLink>
      </EmptyState>
      <label v-for="item in publishedList" :key="item.pin.id" class="route-check">
        <input type="checkbox" :checked="selected.some(p => p.id === item.pin.id)" @change="toggle(item.published!, item.name)" />
        <span>{{ item.name }}</span>
        <LivePin :pin="item.published!" />
      </label>
      <LivePager v-if="routes.previous.value || routes.data.value?.next_cursor" :page="routes.number.value" :previous="routes.previous.value" :next="!!routes.data.value?.next_cursor" :busy="busy" @previous="routes.back" @next="routes.next" @refresh="routes.refresh" />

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

      <h2>{{ routing('mode') }}</h2>
      <label class="inline-check">
        <input type="checkbox" :checked="preferences.auto_select" @change="setAuto(($event.target as HTMLInputElement).checked)" />
        {{ routing('auto') }}
      </label>
      <p v-if="preferences.auto_select" class="muted">{{ routing('autoHelp') }}</p>
      <select :aria-label="routing('mode')" :value="preferences.mode" @change="selectMode(($event.target as HTMLSelectElement).value)">
        <option value="tun">{{ routing('tun') }}</option>
        <option value="system_proxy">{{ routing('system') }}</option>
      </select>
      <p class="muted">{{ routing('coverage') }}</p>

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

      <button type="button" class="primary" @click="check">{{ id ? l('review') : routing('generate') }}</button>

      <article v-if="id && review.valid.value" class="card summary-card">
        <h3>{{ form.name }}</h3>
        <p class="muted">{{ l('routes') }}: {{ selected.length }} · {{ l('expiry') }}: {{ date(toUTC(form.expiry)) }}</p>
        <p class="muted">{{ routing('mode') }}: {{ preferences.mode === 'tun' ? routing('tun') : routing('system') }}</p>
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
.subscription-form { border: 0; display: grid; gap: 14px; }
.subscription-form details { margin: 8px 0; padding: 14px 16px; background: var(--color-surface-subtle); border: 1px solid var(--color-border); border-radius: var(--radius-md); }
.subscription-form summary { font-weight: 600; }
.subscription-form .bar { margin-top: 8px; }
.section-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
.section-head h2 { margin: 0; }
.route-check, .inline-check { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; cursor: pointer; padding: 8px 0; }
.profile-choice { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.preset-pills { margin: 6px 0 8px; }
.summary-card { display: grid; gap: 8px; justify-items: start; }
</style>
