<script setup lang="ts">
import { ref, shallowRef, watch, computed, onBeforeUnmount } from 'vue'
import { useI18n } from 'vue-i18n'
import type { ArchiveWire, EgressWire, Page, PinWire } from '../../data/contracts'
import { validDialIP } from '../../data/address'
import { samePin } from '../../data/task-references'
import { createCursorPages } from '../../data/operations'
import { APIError } from '../../data/errors'
import { useB10Action, useB10Mutation } from '../routes/live'
import LivePin from '../subscriptions/LivePin.vue'
import { endpointErrors, validName } from '../route-editor/validation'
import LiveFeedback from '../routes/LiveFeedback.vue'

const props = defineProps<{ nodeId: string; dns?: PinWire; readonly?: boolean; disabled?: boolean }>()
const emit = defineEmits<{ selected: [pin: PinWire, isDefault: boolean, title: string]; cleared: []; locked: [locked: boolean] }>()

const { t } = useI18n(), a = useB10Action(), m = useB10Mutation<{ pin: PinWire }>(a)
const archiveMutation = useB10Mutation<ArchiveWire>(a)
const label = (key: string) => t(`features.routes.live.${key}`)

const targetPage = shallowRef<Page<EgressWire>>(), policyPage = shallowRef<Page<EgressWire>>()
const target = shallowRef<EgressWire>(), policy = shallowRef<EgressWire>(), targetPin = shallowRef<PinWire>()
const targetPages = createCursorPages(), policyPages = createCursorPages(), targetPageNumber = ref(1), policyPageNumber = ref(1)

const name = ref('proxy-' + props.nodeId.slice(-6))
const kind = ref<'http' | 'socks5'>('http')
const host = ref('')
const dialIP = ref('')
const port = ref(8080)
const customDialOpen = ref(false)
const useAuth = ref(false), username = ref(''), password = ref(''), credentialUnknown = ref(false)
const formTouched = ref(false), authTouched = ref(false)

const observation = ref(''), archiveResult = ref(''), refs = shallowRef<Page<string>>(), archiveKind = ref<'egress-targets' | 'egress-policies'>(), confirmArchive = ref(false)
const credentialsOpen = ref(false), selectedIsDefault = ref(false), targetIsDefault = ref(false)
const targetNames = ref<Record<string, string>>({})
const creating = ref(false)

const locked = computed(() => props.disabled || a.busy.value || m.unknown.value || credentialUnknown.value || archiveMutation.unknown.value)
watch(() => !!(a.busy.value || m.unknown.value || credentialUnknown.value || archiveMutation.unknown.value), value => emit('locked', value), { immediate: true })
onBeforeUnmount(() => emit('locked', false))

const displayName = (item: EgressWire) => item.name + ' · ' + item.pin.id.slice(-6)
const validPolicy = computed(() => !!policy.value && policy.value.node_id === props.nodeId && !!props.dns && !!policy.value.dns && samePin(policy.value.dns, props.dns))

const hostIsIP = computed(() => validDialIP(host.value.trim()))
watch(host, val => {
  const trimmed = val.trim()
  if (validDialIP(trimmed)) dialIP.value = trimmed
})

const effectiveDialIP = computed(() => hostIsIP.value ? host.value.trim() : dialIP.value.trim())
const errors = computed(() => endpointErrors(host.value.trim(), effectiveDialIP.value, Number(port.value) || 0, 1))
const authMissing = computed(() => useAuth.value && !username.value.trim() && !password.value)
const targetValid = computed(() => validName(name.value) && !Object.values(errors.value).some(Boolean) && !authMissing.value)

watch(kind, (next, previous) => {
  if (next === 'socks5' && port.value === 8080) port.value = 1080
  if (previous === 'socks5' && port.value === 1080) port.value = 8080
})

async function list(resource: 'target' | 'policy', direction = '') {
  const pages = resource === 'target' ? targetPages : policyPages
  const page = resource === 'target' ? targetPage : policyPage
  if (direction === 'next' && page.value) pages.next(page.value)
  if (direction === 'previous') pages.previous()
  if (direction === 'refresh') pages.reset()
  if (resource === 'target') targetPageNumber.value = pages.page
  else policyPageNumber.value = pages.page
  await a.run(
    signal => resource === 'target'
      ? a.service.read.egressTargets({ limit: 25, cursor: pages.cursor }, signal, props.nodeId)
      : a.service.read.egressPolicies({ limit: 25, cursor: pages.cursor }, signal, props.nodeId),
    value => { page.value = value },
  )
}

function chooseTarget(id: string) {
  void a.run(signal => a.service.read.egressTarget(id, signal), value => {
    if (value.node_id !== props.nodeId || !value.target) throw new APIError({ code: 'TARGET_NODE_MISMATCH' })
    if (credentialUnknown.value && targetPin.value && value.pin.revision > targetPin.value.revision) credentialUnknown.value = false
    emit('cleared')
    name.value = value.name
    creating.value = false
    policy.value = undefined
    target.value = value
    targetPin.value = value.pin
    targetIsDefault.value = value.target.type === 'node_default'
    observation.value = ''
    refs.value = undefined
    archiveKind.value = undefined
  })
}

function choosePolicy(id: string) {
  void a.run(async signal => {
    const value = await a.service.read.egressPolicy(id, signal)
    if (value.node_id !== props.nodeId || !value.dns || !props.dns || !samePin(value.dns, props.dns)) throw new APIError({ code: 'POLICY_DNS_MISMATCH' })
    const targets = await Promise.all((value.targets ?? []).map(pin => a.service.read.egressTarget(pin.id, signal)))
    const rule = value.rules?.[0]
    return {
      value,
      targets,
      isDefault: targets.length === 1 && targets[0]?.target?.type === 'node_default' && !!value.targets?.[0] && samePin(targets[0].pin, value.targets[0]) && value.rules?.length === 1 && rule?.destination === 'MATCH' && !!rule.target && samePin(rule.target, targets[0].pin),
    }
  }, result => {
    target.value = undefined; targetPin.value = undefined; creating.value = false
    targetNames.value = Object.fromEntries(result.targets.map(v => [v.pin.id, displayName(v)]))
    policy.value = result.value; selectedIsDefault.value = result.isDefault; refs.value = undefined; archiveKind.value = undefined
    if (!props.readonly && validPolicy.value) {
      emit('selected', result.value.pin, result.isDefault, displayName(result.value))
    } else {
      emit('cleared')
    }
  })
}

async function saveAndUseProxy() {
  formTouched.value = true; authTouched.value = true
  if (!targetValid.value || !props.dns) return
  const trimmedName = name.value.trim()
  const trimmedHost = host.value.trim()
  const input = { node_id: props.nodeId, type: kind.value, interface: '', host: trimmedHost, dial_ip: effectiveDialIP.value, port: Number(port.value), authenticated: false }

  let createdPin: PinWire | undefined
  await m.perform(() => a.service.saveTarget(trimmedName, input), value => {
    createdPin = value.pin; targetPin.value = value.pin; target.value = undefined; targetIsDefault.value = false
  })
  if (!createdPin || a.scope.signal.aborted) return

  if (useAuth.value && (username.value.trim() || password.value)) {
    const u = username.value.trim(), p = password.value
    username.value = ''; password.value = ''; useAuth.value = false
    let credPin: PinWire | undefined
    await a.run(signal => a.service.credentials(createdPin!, u, p, signal), value => { credPin = value.pin; targetPin.value = value.pin })
    if (!credPin || a.scope.signal.aborted) {
      credentialUnknown.value = true
      return
    }
    createdPin = credPin
  }

  const dns = props.dns
  await m.perform(() => a.service.matchPolicy(trimmedName, props.nodeId, dns, createdPin!), value => {
    policy.value = { pin: value.pin, name: trimmedName, node_id: props.nodeId, dns, targets: [createdPin!], rules: [{ destination: 'MATCH', target: createdPin!, no_resolve: false }], verification: 'not_checked' }
    selectedIsDefault.value = false; targetNames.value[createdPin!.id] = trimmedName; creating.value = false
    emit('selected', value.pin, false, trimmedName)
  })
}

function createPolicyFromSelected() {
  const dns = props.dns, pin = targetPin.value, isDefault = targetIsDefault.value
  if (!dns || !pin) return
  void m.perform(() => a.service.matchPolicy(name.value, props.nodeId, dns, pin), value => {
    policy.value = { pin: value.pin, name: name.value, node_id: props.nodeId, dns, targets: [pin], rules: [{ destination: 'MATCH', target: pin, no_resolve: false }], verification: 'not_checked' }
    selectedIsDefault.value = isDefault; targetNames.value[pin.id] = name.value
    if (!props.readonly) emit('selected', value.pin, isDefault, name.value)
  })
}

function observe() {
  const pin = targetPin.value; if (!pin) return
  void a.run(signal => a.service.observeTarget(pin, signal), value => {
    observation.value = `${value.state} · ${value.request_id} · ${value.expires_at}`
  })
}
function checkReferences(resource: 'egress-targets' | 'egress-policies') {
  const pin = resource === 'egress-targets' ? targetPin.value : policy.value?.pin; if (!pin) return
  confirmArchive.value = false; refs.value = undefined
  void a.run(signal => a.service.read.references(resource, pin.id, { limit: 200 }, signal), value => {
    refs.value = value; archiveKind.value = resource
  })
}
function archive() {
  const resource = archiveKind.value, pin = resource === 'egress-targets' ? targetPin.value : policy.value?.pin
  if (!resource || !pin) return
  void archiveMutation.perform(() => a.service.archive(resource, pin), value => {
    emit('cleared'); archiveResult.value = `${value.archived ? label('accepted') : ''} · ${value.cleanup}`
    refs.value = undefined; confirmArchive.value = false
    if (resource === 'egress-targets') { targetPin.value = undefined; target.value = undefined } else policy.value = undefined
  })
}

async function changeCredentials() {
  authTouched.value = true
  const u = username.value.trim(), p = password.value
  if (!target.value?.pin || (!u && !p)) return
  const pin = target.value.pin
  username.value = ''; password.value = ''; credentialsOpen.value = false; authTouched.value = false
  await a.run(signal => a.service.credentials(pin, u, p, signal), value => { targetPin.value = value.pin; target.value = undefined; policy.value = undefined })
  credentialUnknown.value = !targetPin.value || (samePin(targetPin.value, pin) && (!a.error.value || ['unknown_outcome', 'invalid', 'cancelled'].includes(a.error.value.failure)))
}
function clearCredentials() { username.value = ''; password.value = ''; credentialsOpen.value = false; authTouched.value = false }
onBeforeUnmount(clearCredentials)

watch(() => props.nodeId, () => {
  a.cancel()
  clearCredentials()
  target.value = undefined; targetPin.value = undefined; policy.value = undefined
  targetPage.value = undefined; policyPage.value = undefined; refs.value = undefined
  targetPages.reset(); policyPages.reset()
  void list('policy', 'refresh')
}, { immediate: true })
</script>

<template>
  <section class="egress">
    <p class="muted">{{ label('nodeDefaultHelp') }}</p>
    <p v-if="!dns" class="field-error">{{ label('dnsRequired') }}</p>

    <LiveFeedback :busy="a.busy.value" :error="a.error.value" :unknown="m.unknown.value" @replay="m.replay" />
    <LiveFeedback v-if="archiveMutation.unknown.value" :unknown="true" :busy="a.busy.value" @replay="archiveMutation.replay" />
    <p v-if="credentialUnknown" class="field-error" role="alert">{{ label('credentialUnknown') }}</p>

    <div class="actions">
      <button v-if="!readonly" type="button" :class="{ primary: !creating }" :disabled="locked" @click="creating = !creating; targetPin = undefined; policy = undefined; target = undefined; refs = undefined; emit('cleared')">
        {{ label(creating ? 'cancel' : 'newProxy') }}
      </button>
      <button type="button" :disabled="locked" @click="list('policy', 'refresh')">{{ label('loadPolicies') }}</button>
    </div>

    <div v-if="policyPage && !creating" class="list-box">
      <h3>{{ label('policies') }}</h3>
      <p v-if="!policyPage.items.length" class="muted">{{ label('noPolicies') }}</p>
      <div v-else class="pill-buttons">
        <button v-for="item in policyPage.items" :key="item.pin.id" type="button" :class="{ active: policy?.pin.id === item.pin.id }" :disabled="locked" @click="choosePolicy(item.pin.id)">
          {{ displayName(item) }}
        </button>
      </div>
      <div v-if="policyPageNumber > 1 || policyPage.next_cursor" class="actions">
        <button type="button" :disabled="locked || policyPageNumber === 1" @click="list('policy', 'previous')">{{ label('previous') }}</button>
        <button type="button" :disabled="locked || !policyPage.next_cursor" @click="list('policy', 'next')">{{ label('next') }}</button>
      </div>
    </div>

    <form v-if="!readonly && creating" class="proxy-form" @submit.prevent="saveAndUseProxy">
      <p class="muted">{{ label('advancedHelp') }}</p>
      <div class="form-grid">
        <label>{{ label('name') }}
          <input v-model="name" maxlength="128" :disabled="locked" :aria-invalid="!validName(name)" />
          <span v-if="!validName(name)" class="field-error">{{ label('nameFormat') }}</span>
        </label>
        <label>{{ label('targetType') }}
          <select v-model="kind" :disabled="locked">
            <option value="http">HTTP CONNECT</option>
            <option value="socks5">SOCKS5</option>
          </select>
        </label>
        <label>{{ label('host') }}
          <input v-model="host" placeholder="198.51.100.20" :disabled="locked" :aria-invalid="formTouched && errors.host" @blur="formTouched = true" />
          <span v-if="(formTouched || host) && errors.host" class="field-error">{{ label('invalidHost') }}</span>
        </label>
        <label>{{ label('port') }}
          <input v-model.number="port" type="number" min="1" max="65535" :disabled="locked" :aria-invalid="errors.port" />
          <span v-if="errors.port" class="field-error">{{ label('targetPort') }}</span>
        </label>
      </div>

      <p v-if="hostIsIP" class="muted">{{ label('autoFillDial') }}</p>
      <details v-else :open="customDialOpen || (formTouched && errors.dialIP)" class="advanced-box" @toggle="customDialOpen = ($event.target as HTMLDetailsElement).open">
        <summary>{{ label('customDialToggle') }}</summary>
        <label>{{ label('dialIP') }}
          <input v-model="dialIP" placeholder="198.51.100.20" :disabled="locked" :aria-invalid="formTouched && errors.dialIP" @blur="formTouched = true" />
          <span v-if="(formTouched || dialIP) && errors.dialIP" class="field-error">{{ label('invalidIP') }}</span>
        </label>
      </details>

      <label class="inline-check">
        <input v-model="useAuth" type="checkbox" :disabled="locked" />
        {{ label('optionalAuth') }}
      </label>
      <div v-if="useAuth" class="auth-box">
        <p class="muted">{{ label('optionalAuthHint') }}</p>
        <div class="form-grid">
          <label>{{ label('username') }}<input v-model="username" autocomplete="off" :disabled="locked" @blur="authTouched = true" /></label>
          <label>{{ label('password') }}<input v-model="password" type="password" autocomplete="new-password" :disabled="locked" @blur="authTouched = true" /></label>
        </div>
        <p v-if="authTouched && authMissing" class="field-error">{{ label('emptyCredentials') }}</p>
      </div>

      <button type="submit" class="primary" :disabled="locked || !targetValid || !dns">{{ label('saveAndUseProxy') }}</button>
    </form>

    <article v-if="policy" class="card">
      <h3>{{ label('selectedPolicy') }}: {{ policy.name }}</h3>
      <p v-for="(rule, index) in policy.rules" :key="index" class="muted">
        {{ rule.destination === 'MATCH' ? label('allTraffic') : rule.destination }} → {{ rule.target ? (targetNames[rule.target.id] || rule.target.id.slice(-6)) : 'REJECT' }} {{ rule.no_resolve ? label('noResolve') : '' }}
      </p>
      <LivePin :pin="policy.pin" />
      <div v-if="!readonly" class="actions">
        <button type="button" :disabled="locked || !validPolicy" @click="emit('selected', policy.pin, selectedIsDefault, displayName(policy))">{{ label('usePolicy') }}</button>
      </div>
    </article>

    <details class="advanced-box">
      <summary>{{ label('diagnostics') }}</summary>
      <div class="diag-body">
        <div class="actions">
          <button type="button" :disabled="locked" @click="list('target', 'refresh')">{{ label('loadTargets') }}</button>
          <button v-if="!readonly && policy" type="button" :disabled="locked" @click="checkReferences('egress-policies')">{{ label('references') }} / {{ label('archive') }}</button>
        </div>

        <div v-if="targetPage">
          <h4>{{ label('targets') }}</h4>
          <p v-if="!targetPage.items.length" class="muted">{{ label('noTargets') }}</p>
          <div class="pill-buttons">
            <button v-for="item in targetPage.items" :key="item.pin.id" type="button" :disabled="locked" @click="chooseTarget(item.pin.id)">{{ displayName(item) }}</button>
          </div>
          <div v-if="targetPageNumber > 1 || targetPage.next_cursor" class="actions">
            <button type="button" :disabled="locked || targetPageNumber === 1" @click="list('target', 'previous')">{{ label('previous') }}</button>
            <button type="button" :disabled="locked || !targetPage.next_cursor" @click="list('target', 'next')">{{ label('next') }}</button>
          </div>
        </div>

        <article v-if="targetPin" class="card">
          <h4>{{ label('selectedTarget') }} · {{ name }}</h4>
          <LivePin :pin="targetPin" />
          <template v-if="target">
            <p class="muted">{{ target.target?.type }} · {{ label('authenticated') }}: {{ label(String(target.target?.authenticated ?? false)) }} · {{ label('verification') }}: {{ label(target.verification) }}</p>
            <p v-if="target.observation" class="muted">{{ target.observation.scope }} · {{ target.observation.source_ip }} · UDP: {{ label(target.observation.business_udp) }}</p>
          </template>
          <div class="actions">
            <button type="button" :disabled="a.busy.value || m.unknown.value || archiveMutation.unknown.value || disabled" @click="chooseTarget(targetPin.id)">{{ label('refreshTarget') }}</button>
            <button type="button" :disabled="locked" @click="observe">{{ label('observe') }}</button>
            <button v-if="!readonly && !targetIsDefault && !policy" type="button" :disabled="locked || !dns || !validName(name)" @click="createPolicyFromSelected">{{ label('createPolicy') }}</button>
            <button v-if="!readonly" type="button" :disabled="locked" @click="checkReferences('egress-targets')">{{ label('references') }} / {{ label('archive') }}</button>
          </div>
          <p v-if="observation" class="muted">{{ observation }}</p>
          <template v-if="!readonly && target?.target && ['http', 'socks5'].includes(target.target.type)">
            <button type="button" :disabled="locked" @click="credentialsOpen = !credentialsOpen">{{ label('changeCredentials') }}</button>
            <form v-if="credentialsOpen" class="auth-box" @submit.prevent="changeCredentials">
              <p class="muted">{{ label('credentialsHelp') }}</p>
              <label>{{ label('username') }}<input v-model="username" autocomplete="off" /></label>
              <label>{{ label('password') }}<input v-model="password" type="password" autocomplete="new-password" /></label>
              <div class="actions">
                <button type="submit" class="primary" :disabled="locked">{{ label('saveCredentials') }}</button>
                <button type="button" @click="clearCredentials">{{ label('cancel') }}</button>
              </div>
            </form>
          </template>
        </article>

        <div v-if="refs" class="refs-box">
          <p>{{ label('references') }}: {{ refs.items.length }}<span v-if="refs.next_cursor">+</span></p>
          <p v-for="id in refs.items" :key="id" class="pin">{{ id }}</p>
          <p v-if="refs.items.length || refs.next_cursor" class="field-error">{{ label('referenceBlocked') }}</p>
          <template v-else>
            <label class="inline-check"><input v-model="confirmArchive" type="checkbox" /> {{ label('archiveConfirm') }}</label>
            <button type="button" class="danger-btn" :disabled="locked || !confirmArchive || archiveMutation.unknown.value" @click="archive">{{ label('archive') }}</button>
          </template>
        </div>
        <p v-if="archiveResult" class="callout info" role="status">{{ archiveResult }}</p>
      </div>
    </details>
  </section>
</template>

<style scoped>
.egress { display: grid; gap: 12px; min-width: 0; }
.actions, .pill-buttons { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.pill-buttons button.active { background: var(--tint-strong); border-color: var(--color-primary); color: var(--color-primary); font-weight: 600; }
.form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
label:not(.inline-check) { display: grid; gap: 6px; }
.inline-check { display: inline-flex; align-items: center; gap: 8px; cursor: pointer; }
.proxy-form, .diag-body { display: grid; gap: 12px; margin-top: 8px; }
.auth-box { padding: 12px; border: 1px solid var(--color-border); border-radius: var(--radius-sm); background: var(--color-surface-subtle); display: grid; gap: 10px; }
.card { padding: 12px 14px; border: 1px solid var(--color-border); border-radius: var(--radius-sm); background: var(--color-surface-subtle); display: grid; gap: 8px; }
.card h3, .card h4 { margin: 0; font-size: 15px; }
.list-box { display: grid; gap: 8px; }
.list-box h3 { margin: 0; font-size: 14px; }
.pin { overflow-wrap: anywhere; font-family: ui-monospace, monospace; font-size: 12px; }
button { min-height: 40px; white-space: normal; overflow-wrap: anywhere; }
@media (max-width: 680px) { .form-grid { grid-template-columns: 1fr; } }
</style>
