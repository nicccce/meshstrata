<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import type { PinWire, SubscriptionPreviewWire, SubscriptionWire } from '../../data/contracts'
import { useB11, useCursor, useIntent } from '../../data/b11/ui'
import { authorization, createLinkLease, operationTasks, toLocal, toUTC } from '../../data/b11/state'
import { APIError } from '../../data/errors'
import { subscriptionFile } from '../../data/http'
import { pollUntil } from '../../data/operations'
import { samePin } from '../../data/task-references'
import { routeUpdate, type PublishedRoute } from './live-form'
import LiveFrame from './LiveFrame.vue'
import LivePin from './LivePin.vue'
import LivePager from './LivePager.vue'
import LiveSubscriptionUsage from './LiveSubscriptionUsage.vue'
import StatusBadge from '../../components/StatusBadge.vue'
import Icon from '../../components/Icon.vue'
import TrafficBadge from '../../components/TrafficBadge.vue'

const ui = useB11(), { b, l, date, busy, error, notice } = ui, route = useRoute(), id = String(route.params.subscriptionId)
const { t } = useI18n()
const sub = shallowRef<SubscriptionWire>(), preview = shallowRef<SubscriptionPreviewWire>(), expiry = ref(''), confirmation = ref(false), kind = ref<'renew' | 'reset' | 'delete' | 'adopt' | 'route'>()
const profile = shallowRef<PinWire>(), action = useIntent(ui), original = shallowRef<{ revision: number; tasks: string[] }>()
const selectedRoute = shallowRef<PinWire>(), following = ref(false)
const profiles = useCursor(ui, (cursor, signal) => b.profiles({ cursor, limit: 25 }, signal))
const publishedRoutes = shallowRef<Record<string, PublishedRoute>>({})
const entries = computed(() => {
  const value = sub.value
  return value?.entries.map(entry => ({
    entry, update: routeUpdate(entry, publishedRoutes.value[entry.route.id], value.preferences.business_udp),
  })) ?? []
})
const selectedUpdate = computed(() => {
  const pin = selectedRoute.value
  return pin && entries.value.find(({ update }) => update && !update.blocked && samePin(update.pin, pin))
})
const confirmationForm = ref<HTMLFieldSetElement>()
const routeCheckIncomplete = ref(false)
let routeCheck: AbortController | undefined
let tracking: AbortController | undefined
let activation: AbortController | undefined
const waiting = ref(false)

async function followActivation(initial: SubscriptionWire) {
  if (initial.sync !== 'pending' || initial.route_adoption?.state === 'pending' || authorization(initial) !== 'active') return
  const own = new AbortController()
  activation = own
  waiting.value = true
  const signal = AbortSignal.any([ui.scope.signal, own.signal])
  try {
    const latest = await pollUntil({
      signal, budgetMs: 120000, intervalMs: 2000, maxAttempts: 60,
      query: pollSignal => b.subscription(id, pollSignal),
      done: value => value.sync !== 'pending' || value.revision !== initial.revision || authorization(value) !== 'active',
    })
    if (signal.aborted || sub.value !== initial || latest.revision !== initial.revision) return
    sub.value = latest
    preview.value = undefined
    for (const taskID of operationTasks(latest)) ui.context.references.remember(taskID, { kind: 'subscription', id })
    void checkPublishedRoutes(latest)
  } catch {
    if (!signal.aborted) ui.notice.value = l('refreshSync')
  } finally {
    if (activation === own) waiting.value = false
  }
}

watch(error, e => { if (e?.status === 409) confirmation.value = false })
const lease = createLinkLease(ui.scope.signal), manual = ref(false), manualInput = ref<HTMLTextAreaElement>()
let manualTimer: ReturnType<typeof setTimeout> | undefined
function closeLink() { lease.clear(); manual.value = false; if (manualInput.value) manualInput.value.value = ''; clearTimeout(manualTimer) }
ui.scope.signal.addEventListener('abort', closeLink, { once: true })
onBeforeUnmount(() => { activation?.abort(); routeCheck?.abort(); tracking?.abort(); closeLink(); lease.dispose() })

const secureOrigin = computed(() => window.location.protocol === 'https:' ? window.location.origin : '')
const visibleAdoption = computed(() => {
  const value = sub.value, adoption = value?.route_adoption
  if (!value || !adoption) return false
  return adoption.state === 'failed' ? value.desired_revision === adoption.from_revision : value.desired_revision === adoption.revision
})
const priorDownloadAvailable = computed(() => {
  const value = sub.value, adoption = value?.route_adoption
  return !!value && !!adoption && visibleAdoption.value && ['pending', 'failed'].includes(adoption.state) && adoption.confirmed_available && value.confirmed_revision === adoption.from_revision
})
const canDownload = computed(() => {
  const value = sub.value, adoption = value?.route_adoption
  return value?.sync === 'confirmed' || priorDownloadAvailable.value || (!!adoption && adoption.state === 'confirmed' && adoption.confirmed_available && value?.confirmed_revision === adoption.revision && value.desired_revision === adoption.revision)
})

async function checkPublishedRoutes(value: SubscriptionWire) {
  if (authorization(value) !== 'active') return
  const own = new AbortController()
  routeCheck = own
  const signal = AbortSignal.any([ui.scope.signal, own.signal])
  const ids = [...new Set(value.entries.filter(entry => !entry.revoked_at && Date.parse(entry.expires_at) > Date.now()).map(entry => entry.route.id))]
  const found: Record<string, PublishedRoute> = {}
  let incomplete = false
  for (let offset = 0; offset < ids.length; offset += 8) {
    const batch = ids.slice(offset, offset + 8)
    const responses = await Promise.allSettled(batch.map(async routeID => b.route(routeID, signal)))
    if (signal.aborted) return
    responses.forEach((response, index) => {
      const routeID = batch[index]!
      if (response.status === 'fulfilled' && response.value.pin.id === routeID && (!response.value.published || response.value.published.id === routeID)) {
        const { published, published_business_udp } = response.value
        found[routeID] = { published, published_business_udp }
      } else incomplete = true
    })
  }
  if (!signal.aborted && routeCheck === own && sub.value === value) { publishedRoutes.value = found; routeCheckIncomplete.value = incomplete }
}

async function load() {
  activation?.abort()
  preview.value = undefined; routeCheck?.abort(); publishedRoutes.value = {}; routeCheckIncomplete.value = false
  const value = await ui.run(signal => b.subscription(id, signal))
  if (value) {
    confirmation.value = false; sub.value = value
    for (const taskID of operationTasks(value)) ui.context.references.remember(taskID, { kind: 'subscription', id: value.id })
    void checkPublishedRoutes(value)
    void followActivation(value)
  }
}

async function copy() {
  closeLink()
  const result = await ui.run(signal => lease.copy(() => b.copyLink(id, secureOrigin.value, signal), text => navigator.clipboard.writeText(text)))
  if (result === 'copied') ui.notice.value = l('copied')
  if (result === 'manual') { manual.value = true; manualTimer = setTimeout(closeLink, 60000) }
}

async function download() {
  closeLink()
  const file = await ui.run(async signal => {
    const link = await b.copyLink(id, secureOrigin.value, signal)
    return subscriptionFile(secureOrigin.value, link, signal)
  })
  if (!file || ui.scope.signal.aborted) return
  const url = URL.createObjectURL(file), anchor = document.createElement('a')
  anchor.href = url
  anchor.download = 'meshstrata-' + id + '.yaml'
  anchor.click()
  setTimeout(() => URL.revokeObjectURL(url), 10000)
  notice.value = l('fileReady')
}

function fillManual(element: unknown) { if (element instanceof HTMLTextAreaElement) { manualInput.value = element; element.value = lease.value } }
function renewalBase() { return Math.max(Date.now(), Date.parse(sub.value!.expires_at)) }
const invalidRenewal = computed(() => kind.value === 'renew' && !!sub.value && !(Date.parse(expiry.value) > renewalBase()))

function choose(value: typeof kind.value) {
  closeLink()
  if (value === 'renew') expiry.value = toLocal(new Date(renewalBase() + 30 * 86400000).toISOString())
  kind.value = value; profile.value = undefined; confirmation.value = false; preview.value = undefined
}
async function chooseRoute(pin: PinWire) {
  choose('route')
  selectedRoute.value = pin
  await nextTick()
  confirmationForm.value?.focus({ preventScroll: true })
  confirmationForm.value?.scrollIntoView({ block: 'center' })
}

async function followAdoption() {
  const revision = sub.value?.route_adoption?.revision
  if (!revision || following.value) return
  tracking = new AbortController(); following.value = true
  const signal = AbortSignal.any([ui.scope.signal, tracking.signal])
  try {
    await pollUntil({
      signal, budgetMs: 120000, intervalMs: 2000, maxAttempts: 60,
      query: async pollSignal => {
        const value = await b.subscription(id, pollSignal), current = sub.value
        if (!pollSignal.aborted && current?.route_adoption?.revision === revision && current.route_adoption.state === 'pending' && value.revision >= current.revision) sub.value = value
        return value
      },
      done: value => !value.route_adoption || value.route_adoption.revision !== revision || value.route_adoption.state !== 'pending' || sub.value?.route_adoption?.revision !== revision,
    })
  } catch (e) {
    if (!signal.aborted) ui.error.value = e instanceof APIError ? e : new APIError({ code: 'REQUEST_FAILED' })
  } finally {
    following.value = false
    if (!signal.aborted && sub.value) void checkPublishedRoutes(sub.value)
  }
}

async function submit() {
  const value = sub.value
  if (!value || !kind.value || !confirmation.value) { ui.error.value = new APIError({ code: 'CONFIRMATION_REQUIRED' }); return }
  let newExpiry = ''
  if (kind.value === 'renew') {
    try { newExpiry = toUTC(expiry.value); if (Date.parse(newExpiry) <= Math.max(Date.now(), Date.parse(value.expires_at))) throw new Error() }
    catch { ui.notice.value = l('expiryInvalid'); return }
  }
  const selected = kind.value
  if (selected === 'route' && !selectedUpdate.value) return
  await action.submit(
    () => selected === 'delete'
      ? b.deleteIntent(value)
      : selected === 'reset'
        ? b.resetTokenIntent(value)
        : selected === 'renew'
          ? b.renewIntent(value, newExpiry)
          : selected === 'route'
            ? b.routeAdoptionIntent(value, selectedRoute.value!)
            : b.profileAdoptionIntent(value, profile.value!),
    result => {
      if (selected === 'delete') original.value = { revision: result.revision, tasks: operationTasks(value) }
      sub.value = { ...value, ...result }; kind.value = undefined; confirmation.value = false; void load()
    },
  )
}
async function showPreview() { if (sub.value) preview.value = await ui.run(signal => b.preview(sub.value!, signal)) }
onMounted(load)
</script>

<template>
  <LiveFrame :title="sub?.name || l('subscriptions')" :busy="busy" :error="error" :notice="notice">
    <template #actions>
      <RouterLink :to="{ name: 'subscriptions' }">← {{ l('back') }}</RouterLink>
      <button type="button" :disabled="busy" @click="load"><Icon name="refresh" :size="15" /> {{ l('refresh') }}</button>
      <RouterLink v-if="sub && !sub.revoked_at" class="row-action" :to="{ name: 'subscription-edit', params: { subscriptionId: id } }">{{ l('edit') }}</RouterLink>
    </template>

    <template v-if="sub">
      <section class="panel export-hero">
        <div class="hero-top">
          <div class="badges">
            <StatusBadge :status="authorization(sub)" :label="l(authorization(sub))" />
            <StatusBadge :status="sub.sync" />
            <span class="muted">r{{ sub.revision }} ({{ l('expiry') }}: {{ date(sub.expires_at) }})</span>
          </div>
          <div class="profile-meta">
            <LivePin :pin="sub.profile" />
            <RouterLink v-if="!sub.revoked_at" :to="{ name: 'profile-edit', params: { profileId: sub.profile.id }, query: { returnTo: route.path } }">{{ l('editRules') }}</RouterLink>
          </div>
        </div>

        <p v-if="waiting" class="callout info" role="status">{{ l('waitingSync') }}</p>
        <p v-if="!secureOrigin" class="callout warning">{{ l('copyUnavailable') }}</p>

        <div class="bar export-actions">
          <button type="button" class="primary" :disabled="busy || !secureOrigin || authorization(sub) !== 'active' || !canDownload" @click="copy">
            <Icon name="copy" :size="16" /> {{ l('copy') }}
          </button>
          <button type="button" :disabled="busy || !secureOrigin || authorization(sub) !== 'active' || !canDownload" @click="download">
            <Icon name="download" :size="16" /> {{ l('export') }}
          </button>
          <button type="button" :disabled="busy || authorization(sub) !== 'active'" @click="showPreview">
            <Icon name="eye" :size="16" /> {{ l('preview') }}
          </button>
        </div>

        <div v-if="manual" class="card manual-box">
          <p>{{ l('manual') }}</p>
          <textarea :ref="fillManual" readonly :aria-label="l('copy')" autocomplete="off" spellcheck="false" />
          <button type="button" @click="closeLink">{{ l('close') }}</button>
        </div>

        <p class="muted small-note">{{ l('fileHelp') }}</p>
        <div class="badges">
          <strong>{{ t('features.subscriptions.routing.' + (sub.preferences.mode === 'system_proxy' ? 'systemTitle' : 'tunTitle')) }}</strong>
          <TrafficBadge :udp="sub.preferences.business_udp" />
          <span v-if="sub.preferences.business_udp" class="muted">{{ t('features.subscriptions.routing.tunHint') }}</span>
        </div>
        <p v-if="sub.preferences.auto_select" class="muted small-note">{{ l('clientHint') }}</p>

        <details class="advanced-box">
          <summary>{{ l('importGuideTitle') }}</summary>
          <ol class="guide-steps">
            <li>{{ l('importStep1') }}</li>
            <li>{{ l('importStep2') }}</li>
            <li>{{ l('importStep3') }}</li>
          </ol>
        </details>
      </section>

      <article v-if="preview" class="panel">
        <div v-for="group in preview.client_groups" :key="group.name" class="preview-group">
          <strong>{{ group.name }}</strong> · <span class="muted">{{ group.type }}</span>
          <p>{{ group.proxies.join(' / ') }}</p>
        </div>
        <template v-if="preview.rules">
          <h3>{{ l('generatedRules') }}</h3>
          <pre>{{ preview.rules.join('\n') }}</pre>
        </template>
        <details :open="!preview.rules" class="advanced-box">
          <summary>{{ l('previewDetails') }}</summary>
          <pre>{{ JSON.stringify({ proxy_labels: preview.proxy_labels, groups: preview.groups, issues: preview.issues }, null, 2) }}</pre>
        </details>
      </article>

      <article v-if="sub.route_adoption && visibleAdoption" class="panel">
        <h2>{{ l('routeAdoption') }}</h2>
        <p>{{ l(`routeAdoption_${sub.route_adoption.state}`) }}</p>
        <LivePin :pin="sub.route_adoption.route" />
        <p v-if="priorDownloadAvailable" class="muted">{{ l('routePreviousAvailable') }}</p>
        <p v-if="sub.route_adoption.task_id">
          <RouterLink :to="{ name: 'release-detail', params: { releaseId: sub.route_adoption.task_id } }">{{ l('original') }} · {{ sub.route_adoption.task_id }}</RouterLink>
        </p>
        <button v-if="sub.route_adoption.state === 'pending' && !following" type="button" :disabled="busy" @click="followAdoption">{{ l('follow') }}</button>
        <button v-if="following" type="button" @click="tracking?.abort()">{{ l('stop') }}</button>
      </article>

      <section class="panel">
        <h2>{{ l('entries') }}</h2>
        <p v-if="routeCheckIncomplete" class="callout warning">{{ l('routeUpdateCheckIncomplete') }}</p>
        <div class="entries-grid">
          <article v-for="{ entry, update } in entries" :key="entry.id" class="card entry-card">
            <div class="entry-head">
              <h3>{{ entry.name }}</h3>
              <div class="badges">
                <StatusBadge :status="entry.sync" />
                <StatusBadge v-if="entry.revoked_at" status="revoked" :label="l('revoked')" />
              </div>
            </div>
            <div class="badges">
              <strong>{{ entry.protocol ? t('features.routes.protocols.' + entry.protocol) : l('none') }}</strong>
              <TrafficBadge :udp="entry.business_udp" />
              <span class="muted">{{ entry.host ?? l('none') }}:{{ entry.port ?? l('none') }}</span>
            </div>
            <p v-if="entry.business_udp && !sub.preferences.business_udp" class="muted small-note">{{ t('features.subscriptions.routing.clientOff') }}</p>
            <p class="muted">{{ l('expiry') }}: {{ date(entry.expires_at) }}</p>
            <LivePin :pin="entry.route" />
            <div v-if="update && authorization(sub) === 'active' && Date.parse(entry.expires_at) > Date.now()" class="update-banner">
              <div class="badges">
                <strong>{{ l('routeUpdateAvailable') }} · r{{ update.pin.revision }}</strong>
                <TrafficBadge :udp="update.udp" />
              </div>
              <template v-if="update.blocked">
                <p class="small-note">{{ t('features.subscriptions.routing.' + (update.udp === false ? 'updateTCP' : 'updateUnknown')) }}</p>
                <RouterLink v-if="update.udp === false" :to="{ name: 'subscription-edit', params: { subscriptionId: id } }">{{ l('edit') }}</RouterLink>
                <button v-else type="button" :disabled="busy" @click="load">{{ l('refresh') }}</button>
              </template>
              <button v-else-if="sub.route_adoption !== undefined"
                type="button" :disabled="busy || action.pending.value || sub.route_adoption?.state === 'pending'" @click="chooseRoute(update.pin)">
                {{ l('routeAdopt') }}
              </button>
            </div>
            <details class="advanced-box">
              <summary>{{ l('techDetails') }}</summary>
              <p class="pin">ID: {{ entry.id }} · {{ entry.identity_id }} · gen {{ entry.generation }} · {{ l('cleanup') }}: {{ entry.cleanup }}</p>
              <p v-if="entry.revoked_at" class="pin">{{ l('revokedAt') }}: {{ date(entry.revoked_at) }}</p>
            </details>
          </article>
        </div>
      </section>

      <details v-if="sub.operations.length" class="panel advanced-box">
        <summary>{{ l('syncHistory') }} ({{ sub.operations.length }})</summary>
        <p v-if="original" class="muted">{{ l('deleteHint') }} · r{{ original.revision }}</p>
        <div class="ops-list">
          <article v-for="(op, i) in sub.operations" :key="i" class="card">
            <p>{{ t('status.' + op.state) }} · {{ l('cleanup') }}: {{ op.cleanup }}</p>
            <p v-if="op.task_id">{{ l('original') }}: <RouterLink :to="{ name: 'release-detail', params: { releaseId: op.task_id } }">{{ op.task_id }}</RouterLink></p>
            <p v-if="op.cleanup_task_id">{{ l('later') }}: <RouterLink :to="{ name: 'release-detail', params: { releaseId: op.cleanup_task_id } }">{{ op.cleanup_task_id }}</RouterLink></p>
          </article>
        </div>
      </details>

      <section v-if="!sub.revoked_at && !action.pending.value" class="panel">
        <h2>{{ l('lifecycleTitle') }}</h2>
        <div class="bar">
          <button type="button" :disabled="busy" @click="choose('reset')">{{ l('reset') }}</button>
          <button type="button" :disabled="busy" @click="choose('renew')">{{ l('renew') }}</button>
          <button type="button" :disabled="busy" @click="choose('adopt'); profiles.load()">{{ l('adopt') }}</button>
          <button type="button" class="danger-btn" :disabled="busy" @click="choose('delete')">{{ l('delete') }}</button>
        </div>
        <fieldset v-if="kind && !action.pending.value" ref="confirmationForm" tabindex="-1" class="lifecycle-form" :disabled="busy">
          <p class="muted">{{ l(kind === 'adopt' ? 'adoptHint' : `${kind}Hint`) }}</p>
          <label v-if="kind === 'renew'">{{ l('expiry') }}
            <input v-model="expiry" type="datetime-local" :aria-invalid="invalidRenewal" @input="confirmation = false" />
            <span v-if="invalidRenewal" class="field-error">{{ l('expiryInvalid') }}</span>
          </label>
          <template v-if="kind === 'adopt'">
            <article v-for="p in profiles.data.value?.items" :key="p.pin.id" class="card profile-opt">
              <button type="button" :aria-pressed="profile?.id === p.pin.id && profile.revision === p.pin.revision" @click="profile = p.pin; confirmation = false">{{ l('select') }} {{ p.name }}</button>
              <LivePin :pin="p.pin" />
            </article>
            <LivePager v-if="profiles.previous.value || profiles.data.value?.next_cursor" :page="profiles.number.value" :previous="profiles.previous.value" :next="!!profiles.data.value?.next_cursor" :busy="busy" @next="profiles.next" @previous="profiles.back" @refresh="profiles.refresh" />
          </template>
          <template v-if="kind === 'route'">
            <div v-if="selectedUpdate?.update" class="badges">
              <strong>{{ selectedUpdate.entry.name }} · r{{ selectedUpdate.entry.route.revision }} → r{{ selectedUpdate.update.pin.revision }}</strong>
              <TrafficBadge :udp="selectedUpdate.update.udp" />
              <LivePin :pin="selectedUpdate.update.pin" />
            </div>
            <p v-else class="field-error">{{ l('routeUpdateCheckIncomplete') }}</p>
          </template>
          <label class="inline-check"><input v-model="confirmation" type="checkbox" /> {{ l('confirmAction') }}</label>
          <div class="bar">
            <button type="button" class="primary" :disabled="!confirmation || invalidRenewal || (kind === 'adopt' && !profile) || (kind === 'route' && !selectedUpdate)" @click="submit">{{ l('confirm') }}</button>
            <button type="button" @click="kind = undefined">{{ t('common.cancel') }}</button>
          </div>
        </fieldset>
        <button v-if="action.replayable.value" type="button" :disabled="busy" @click="action.replay">{{ l('replay') }}</button>
      </section>

      <LiveSubscriptionUsage :key="sub.id" :subscription="sub" />
    </template>
  </LiveFrame>
</template>

<style scoped>
.export-hero { background: linear-gradient(110deg, #faf7fd 0%, #ffffff 70%); border-color: #dfcce8; display: grid; gap: 14px; }
.hero-top { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; }
.badges, .profile-meta { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.export-actions { display: flex; gap: 10px; flex-wrap: wrap; }
.export-actions button { min-height: 44px; }
.small-note { margin: 0; font-size: 13px; }
.guide-steps { margin: 10px 0 0; padding-left: 20px; display: grid; gap: 6px; font-size: 13px; }
.manual-box { display: grid; gap: 8px; }
.entries-grid { display: grid; gap: 12px; margin-top: 12px; }
.entry-card { display: grid; gap: 6px; }
.entry-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; }
.entry-head h3 { margin: 0; font-size: 15px; }
.update-banner { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px; padding: 10px 12px; border-radius: var(--radius-sm); background: var(--tint); }
.pin { font-family: ui-monospace, monospace; font-size: 12px; overflow-wrap: anywhere; }
.ops-list { display: grid; gap: 10px; margin-top: 12px; }
.lifecycle-form { margin-top: 14px; padding-top: 14px; border: 0; border-top: 1px solid var(--color-border); display: grid; gap: 12px; justify-items: start; }
.inline-check { display: inline-flex; align-items: center; gap: 8px; cursor: pointer; }
.profile-opt { display: flex; align-items: center; justify-content: space-between; gap: 10px; width: 100%; }
.row-action { padding: 6px 12px; border-radius: 9px; background: var(--tint); color: var(--color-primary); font-size: 13px; font-weight: 550; }
.preview-group { padding: 8px 0; border-bottom: 1px solid var(--color-border); }
</style>
