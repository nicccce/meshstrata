<script setup lang="ts">
import { ref, shallowRef, watch, computed, onBeforeUnmount } from 'vue'
import { useI18n } from 'vue-i18n'
import type { EgressWire, Page, PinWire } from '../../data/contracts'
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
const archiveMutation = useB10Mutation<import('../../data/contracts').ArchiveWire>(a)
const label = (key: string) => t(`features.routes.live.${key}`)
const targetPage = shallowRef<Page<EgressWire>>(), policyPage = shallowRef<Page<EgressWire>>()
const target = shallowRef<EgressWire>(), policy = shallowRef<EgressWire>(), targetPin = shallowRef<PinWire>()
const targetPages = createCursorPages(), policyPages = createCursorPages(), targetPageNumber = ref(1), policyPageNumber = ref(1)
const name = ref('proxy-' + props.nodeId.slice(-6)), kind = ref<'http' | 'socks5'>('http'), host = ref(''), dialIP = ref(''), port = ref(8080)
const observation = ref(''), archiveResult = ref(''), refs = shallowRef<Page<string>>(), archiveKind = ref<'egress-targets' | 'egress-policies'>(), confirmArchive = ref(false)
const credentialsOpen = ref(false), username = ref(''), password = ref(''), credentialUnknown = ref(false)
const selectedIsDefault = ref(false), targetIsDefault = ref(false)
const locked = computed(() => props.disabled || a.busy.value || m.unknown.value || credentialUnknown.value || archiveMutation.unknown.value)
watch(() => !!(a.busy.value || m.unknown.value || credentialUnknown.value || archiveMutation.unknown.value),value => emit('locked',value),{ immediate: true })
onBeforeUnmount(() => emit('locked',false))
const displayName = (item: EgressWire) => item.name + ' · ' + item.pin.id.slice(-6)
const targetNames = ref<Record<string,string>>({})
const creating = ref(false)
const validPolicy = computed(() => !!policy.value && policy.value.node_id === props.nodeId && !!props.dns && !!policy.value.dns && samePin(policy.value.dns,props.dns))
async function list(resource: 'target' | 'policy', direction = '') {
  const pages = resource === 'target' ? targetPages : policyPages, page = resource === 'target' ? targetPage : policyPage
  if (direction === 'next' && page.value) pages.next(page.value)
  if (direction === 'previous') pages.previous()
  if (direction === 'refresh') pages.reset()
  if (resource === 'target') targetPageNumber.value = pages.page; else policyPageNumber.value = pages.page
  await a.run(signal => resource === 'target' ? a.service.read.egressTargets({ limit: 25, cursor: pages.cursor },signal,props.nodeId) : a.service.read.egressPolicies({ limit: 25, cursor: pages.cursor },signal,props.nodeId),value => { page.value = value })
}
function chooseTarget(id: string) {
  void a.run(signal => a.service.read.egressTarget(id,signal),value => {
    if (value.node_id !== props.nodeId || !value.target) throw new APIError({ code: 'TARGET_NODE_MISMATCH' })
    if (credentialUnknown.value && targetPin.value && value.pin.revision > targetPin.value.revision) credentialUnknown.value = false
    emit('cleared'); name.value = value.name; creating.value = false
    policy.value = undefined; target.value = value; targetPin.value = value.pin; targetIsDefault.value = value.target.type === 'node_default'
    observation.value = ''; refs.value = undefined; archiveKind.value = undefined
  })
}
function choosePolicy(id: string) {
  void a.run(async signal => {
    const value = await a.service.read.egressPolicy(id,signal)
    if (value.node_id !== props.nodeId || !value.dns || !props.dns || !samePin(value.dns,props.dns)) throw new APIError({ code: 'POLICY_DNS_MISMATCH' })
    const targets = await Promise.all((value.targets ?? []).map(pin => a.service.read.egressTarget(pin.id,signal)))
    const rule = value.rules?.[0]
    return { value, targets, isDefault: targets.length === 1 && targets[0]?.target?.type === 'node_default' && !!value.targets?.[0] && samePin(targets[0].pin,value.targets[0]) && value.rules?.length === 1 && rule?.destination === 'MATCH' && !!rule.target && samePin(rule.target,targets[0].pin) }
  },result => {
    emit('cleared'); target.value = undefined; targetPin.value = undefined; creating.value = false
    targetNames.value = Object.fromEntries(result.targets.map(v => [v.pin.id,displayName(v)]))
    policy.value = result.value; selectedIsDefault.value = result.isDefault; refs.value = undefined; archiveKind.value = undefined })
}
const errors = computed(() => endpointErrors(host.value,dialIP.value,port.value,1))
const targetValid = computed(() => validName(name.value) && !Object.values(errors.value).some(Boolean))
watch(kind, (next,previous) => {
  if (next === 'socks5' && port.value === 8080) port.value = 1080
  if (previous === 'socks5' && port.value === 1080) port.value = 8080
})
function createTarget() {
  if (!targetValid.value) return
  const input = { node_id: props.nodeId, type: kind.value, interface: '', host: host.value, dial_ip: dialIP.value, port: port.value, authenticated: false }
  void m.perform(() => a.service.saveTarget(name.value,input),value => {
    targetPin.value = value.pin; target.value = undefined; policy.value = undefined; targetIsDefault.value = false; creating.value = false; emit('cleared')
  })
}
function createPolicy() {
  const dns = props.dns, pin = targetPin.value, isDefault = targetIsDefault.value
  if (!dns || !pin) return
  void m.perform(() => a.service.matchPolicy(name.value,props.nodeId,dns,pin),value => {
    policy.value = { pin: value.pin, name: name.value, node_id: props.nodeId, dns, targets: [pin], rules: [{ destination: 'MATCH', target: pin, no_resolve: false }], verification: 'not_checked' }
    selectedIsDefault.value = isDefault; targetNames.value[pin.id] = name.value
  })
}
function observe() {
  const pin = targetPin.value; if (!pin) return
  void a.run(signal => a.service.observeTarget(pin,signal),value => { observation.value = `${value.state} · ${value.request_id} · ${value.expires_at}` })
}
function checkReferences(resource: 'egress-targets' | 'egress-policies') {
  const pin = resource === 'egress-targets' ? targetPin.value : policy.value?.pin; if (!pin) return
  confirmArchive.value = false; refs.value = undefined
  void a.run(signal => a.service.read.references(resource,pin.id,{ limit: 200 },signal),value => { refs.value = value; archiveKind.value = resource })
}
function archive() {
  const resource = archiveKind.value, pin = resource === 'egress-targets' ? targetPin.value : policy.value?.pin
  if (!resource || !pin) return
  // Separate slot result has its own shape; archive is retained as an immutable intent too.
  void archiveMutation.perform(() => a.service.archive(resource,pin),value => { emit('cleared'); archiveResult.value = `${value.archived ? label('accepted') : ''} · ${value.cleanup}`; refs.value = undefined; confirmArchive.value = false; if (resource === 'egress-targets') { targetPin.value = undefined; target.value = undefined } else policy.value = undefined })
}

async function changeCredentials() {
  if (!target.value?.pin) return
  const pin = target.value.pin, u = username.value, p = password.value
  username.value = ''; password.value = ''; credentialsOpen.value = false
  await a.run(signal => a.service.credentials(pin,u,p,signal),value => { targetPin.value = value.pin; target.value = undefined; policy.value = undefined })
  credentialUnknown.value = !targetPin.value || samePin(targetPin.value,pin) && (!a.error.value || ['unknown_outcome','invalid','cancelled'].includes(a.error.value.failure))
}
function clearCredentials() { username.value = ''; password.value = ''; credentialsOpen.value = false }
onBeforeUnmount(clearCredentials)
watch(() => props.nodeId,() => { a.cancel(); clearCredentials(); target.value = undefined; targetPin.value = undefined; policy.value = undefined; targetPage.value = undefined; policyPage.value = undefined; refs.value = undefined; targetPages.reset(); policyPages.reset() })
</script>
<template><section class="egress"><p>{{ label('nodeDefaultHelp') }}</p><p v-if="!dns">{{ label('dnsRequired') }}</p><LiveFeedback :busy="a.busy.value" :error="a.error.value" :unknown="m.unknown.value" @replay="m.replay" /><LiveFeedback :unknown="archiveMutation.unknown.value" :busy="a.busy.value" @replay="archiveMutation.replay" /><p v-if="credentialUnknown" role="alert">{{ label('credentialUnknown') }}</p><div class="actions">
    <button :disabled="locked" @click="targetPage=undefined; list('policy','refresh')">{{ label('loadPolicies') }}</button>
    <button :disabled="locked" @click="policyPage=undefined; list('target','refresh')">{{ label('loadTargets') }}</button>
    <button v-if="!readonly" :disabled="locked" @click="creating=!creating; targetPin=undefined; policy=undefined; target=undefined; refs=undefined; emit('cleared')">{{ label(creating ? 'cancel' : 'newProxy') }}</button>
  </div>
  <div v-if="targetPage"><h3>{{ label('targets') }}</h3><p v-if="!targetPage.items.length">{{ label('empty') }}</p><button v-for="item in targetPage.items" :key="item.pin.id" :disabled="locked" @click="chooseTarget(item.pin.id)">{{ displayName(item) }}</button><div v-if="targetPageNumber>1 || targetPage.next_cursor" class="actions"><button :disabled="locked || targetPageNumber === 1" @click="list('target','previous')">{{ label('previous') }}</button><button :disabled="locked || !targetPage.next_cursor" @click="list('target','next')">{{ label('next') }}</button></div></div>
  <div v-if="policyPage"><h3>{{ label('policies') }}</h3><p v-if="!policyPage.items.length">{{ label('empty') }}</p><button v-for="item in policyPage.items" :key="item.pin.id" :disabled="locked" @click="choosePolicy(item.pin.id)">{{ displayName(item) }}</button><div v-if="policyPageNumber>1 || policyPage.next_cursor" class="actions"><button :disabled="locked || policyPageNumber === 1" @click="list('policy','previous')">{{ label('previous') }}</button><button :disabled="locked || !policyPage.next_cursor" @click="list('policy','next')">{{ label('next') }}</button></div></div>
  <template v-if="!readonly && creating"><label>{{ label('name') }}<input v-model="name" maxlength="128" :disabled="locked" :aria-invalid="!validName(name)" /><span v-if="!validName(name)" class="field-error">{{ label('nameFormat') }}</span></label><label>{{ label('targetType') }}<select v-model="kind" :disabled="locked"><option value="http">HTTP CONNECT</option><option value="socks5">SOCKS5</option></select></label><p>{{ label('advancedHelp') }}</p><label>{{ label('host') }}<input v-model="host" :disabled="locked" :aria-invalid="errors.host" /><span v-if="errors.host && host" class="field-error">{{ label('invalidHost') }}</span></label><label>{{ label('dialIP') }}<input v-model="dialIP" :disabled="locked" :aria-invalid="errors.dialIP" /><span v-if="errors.dialIP && dialIP" class="field-error">{{ label('invalidIP') }}</span></label><label>{{ label('port') }}<input v-model.number="port" type="number" min="1" max="65535" :disabled="locked" :aria-invalid="errors.port" /><span v-if="errors.port" class="field-error">{{ label('targetPort') }}</span></label><button class="primary" :disabled="locked || !targetValid" @click="createTarget">{{ label('createTarget') }}</button></template>
  <article v-if="targetPin"><h3>{{ label('selectedTarget') }} · {{ name }}</h3><LivePin :pin="targetPin" /><template v-if="target"><p>{{ target.target?.type }} · {{ label('authenticated') }}: {{ label(String(target.target?.authenticated ?? false)) }}</p><p>{{ label('verification') }}: {{ label(target.verification) }}</p><p v-if="target.observation">{{ target.observation.scope }} · {{ target.observation.observed_at }} → {{ target.observation.expires_at }} · {{ label('current') }}: {{ label(String(target.observation.current)) }} · {{ target.observation.source_ip }} · UDP: {{ label(target.observation.business_udp) }}</p></template><div class="actions"><button :disabled="a.busy.value || m.unknown.value || archiveMutation.unknown.value || disabled" @click="chooseTarget(targetPin.id)">{{ label('refreshTarget') }}</button><button :disabled="locked" @click="observe">{{ label('observe') }}</button><button v-if="!readonly && !targetIsDefault && !policy" :disabled="locked || !dns || !validName(name)" @click="createPolicy">{{ label('createPolicy') }}</button><button v-if="!readonly" :disabled="locked" @click="checkReferences('egress-targets')">{{ label('references') }} / {{ label('archive') }}</button></div><p v-if="targetIsDefault">{{ label('useDefaultHint') }}</p><p v-if="observation">{{ observation }}</p><template v-if="!readonly && target?.target && ['http','socks5'].includes(target.target.type)"><button :disabled="locked" @click="credentialsOpen = !credentialsOpen">{{ label('changeCredentials') }}</button><form v-if="credentialsOpen" @submit.prevent="changeCredentials"><p>{{ label('credentialsHelp') }}</p><label>{{ label('username') }}<input v-model="username" autocomplete="off" /></label><label>{{ label('password') }}<input v-model="password" type="password" autocomplete="new-password" /></label><button :disabled="locked">{{ label('saveCredentials') }}</button><button type="button" @click="clearCredentials">{{ label('cancel') }}</button></form></template></article>
  <article v-if="policy"><h3>{{ label('selectedPolicy') }}: {{ policy.name }}</h3><LivePin :pin="policy.pin" /><p>{{ label('nodeDefault') }}: {{ label(String(selectedIsDefault)) }}</p><p v-for="(rule,index) in policy.rules" :key="index">{{ rule.destination === 'MATCH' ? label('allTraffic') : rule.destination }} → {{ rule.target ? (targetNames[rule.target.id] || rule.target.id.slice(-6)) : 'REJECT' }} {{ rule.no_resolve ? label('noResolve') : '' }}</p><p>{{ label('policyReview') }}</p><button v-if="!readonly" :disabled="locked || !validPolicy" @click="emit('selected',policy.pin,selectedIsDefault,displayName(policy))">{{ label('usePolicy') }}</button><button v-if="!readonly" :disabled="locked" @click="checkReferences('egress-policies')">{{ label('references') }} / {{ label('archive') }}</button></article>
  <div v-if="refs"><p>{{ label('references') }}: {{ refs.items.length }}<span v-if="refs.next_cursor"> +</span></p><p v-for="id in refs.items" :key="id" class="pin">{{ id }}</p><p v-if="refs.items.length || refs.next_cursor">{{ label('referenceBlocked') }}</p><template v-else><label><input v-model="confirmArchive" type="checkbox" />{{ label('archiveConfirm') }}</label><button :disabled="locked || !confirmArchive || archiveMutation.unknown.value" @click="archive">{{ label('archive') }}</button></template></div><p v-if="archiveResult" role="status">{{ archiveResult }}</p></section></template>
<style scoped>.egress{display:grid;gap:12px;min-width:0}.actions{display:flex;gap:8px;flex-wrap:wrap}label{display:grid;gap:6px}button,input,select{max-width:100%;box-sizing:border-box}button{white-space:normal;overflow-wrap:anywhere}input[type=checkbox]{width:24px}.pin{overflow-wrap:anywhere;font-family:monospace}article{border-top:1px solid #ddd;padding-top:12px}form{display:grid;gap:8px}</style>
