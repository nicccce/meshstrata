<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { useDialog } from 'naive-ui'
import { useI18n } from 'vue-i18n'
import type { HopWire, NodeSummary, Page, PinWire, RouteWire, RouteReviewWire, PinnedSocketWire } from '../../data/contracts'
import { type RouteInput, fingerprint, routeInput, dualRealityInput, preparedHop } from '../../data/b10'
import { createPreparedRoute, samePreparedHop } from '../../data/prepared-route'
import type { PreparedRealityHop, DualRealityChoices } from '../../data/quick-setup'
import { createReviewState } from '../../data/b10/state'
import { createSafeReturnTo } from '../../app/query'
import { createCursorPages } from '../../data/operations'
import { samePin } from '../../data/task-references'
import { APIError } from '../../data/errors'
import { useB10Action, useB10Mutation } from '../routes/live'
import LiveFeedback from '../routes/LiveFeedback.vue'
import LiveTask from '../routes/LiveTask.vue'
import HelpTip from '../../components/HelpTip.vue'
import TrafficToggle from '../../components/TrafficToggle.vue'
import TrafficBadge from '../../components/TrafficBadge.vue'
import Icon from '../../components/Icon.vue'
import LivePin from '../subscriptions/LivePin.vue'
import { endpointErrors, protocolFieldErrors, validProtocol, validName, socketTransport, ssPoolIssue } from './validation'
import LiveEgressPanel from '../egress/LiveEgressPanel.vue'
import { listenerPorts, transportName } from '../nodes/listener'

type SocketChoice = PinnedSocketWire
interface HopForm { nodeId: string; config?: PinWire; dns?: PinWire; host: string; port: number; protocol: HopWire['endpoint']['protocol']; cipher: string; sni: string; publicKey: string; shortID: string; leaf?: string; dialIP: string; sockets: SocketChoice[]; prepared?: boolean; preparationRevision?: number; dnsDescription?: string; ready?: PreparedRealityHop; readyRequired?: boolean; readyUntil?: number; destinationApproval?: string }

const ss2022Ciphers = [
  '2022-blake3-aes-128-gcm',
  '2022-blake3-aes-256-gcm',
  '2022-blake3-chacha20-poly1305',
]

const route = useRoute(), router = useRouter(), dialog = useDialog(), { t } = useI18n(), a = useB10Action()
const readyNodes = createPreparedRoute({ api: a.context.api!, read: a.context.read!, session: a.context.session!, get capabilities() { return a.context.capabilities } })
const clock = ref(Date.now())
let clockTimer: ReturnType<typeof setInterval> | undefined
onMounted(() => { clockTimer = setInterval(() => { clock.value = Date.now() }, 1000) })
onBeforeUnmount(() => clearInterval(clockTimer))

const destination = (row: HopForm) => JSON.stringify([row.host, row.dialIP])
const destinationChanged = (row: HopForm) => !!row.ready && (row.host !== row.ready.endpoint.host || row.dialIP !== row.ready.dial_ip)
const readyExpired = (row: HopForm) => !!row.readyRequired && (!row.prepared || !row.readyUntil || row.readyUntil <= clock.value)
const ensure = useB10Mutation<{ pin: PinWire }>(a)
const running = ref(false), custom = ref(false), manualName = ref(false), selectedName = ref('')
const nodeNames = ref<Record<string, string>>({})
const nodeName = (id: string) => nodeNames.value[id] || id.slice(-8)
const save = useB10Mutation<RouteWire>(a), publish = useB10Mutation<import('../../data/contracts').TaskAcceptedWire>(a)
const label = (key: string, args: Record<string, string | number> = {}) => t(`features.routes.live.${key}`, args)
const routeId = computed(() => typeof route.params.routeId === 'string' ? route.params.routeId : undefined)
const name = ref(''), hops = ref<HopForm[]>([]), egress = shallowRef<PinWire>(), isDefault = ref(true), businessUDP = ref(false)
const saved = shallowRef<RouteWire>(), review = shallowRef<RouteReviewWire>(), taskId = ref(''), published = shallowRef<PinWire | null>(), initial = ref(''), loaded = ref(false)
const nodes = shallowRef<Page<NodeSummary>>(), nodePages = createCursorPages(), nodePageNumber = ref(1), egressLocked = ref(false), discard = ref(false)
const reviewState = createReviewState()
const writing = computed(() => running.value || a.busy.value || ensure.unknown.value || save.unknown.value || publish.unknown.value)
const locked = computed(() => writing.value || egressLocked.value)

const blankHop = (): HopForm => ({ nodeId: '', host: '', port: 0, protocol: 'vless', cipher: '', sni: '', publicKey: '', shortID: '', dialIP: '', sockets: [], readyRequired: true })
const formSnapshot = () => JSON.stringify({ name: name.value, hops: hops.value.map(({ readyUntil, sockets, ready, readyRequired, prepared, preparationRevision, dnsDescription, ...row }) => row), custom: custom.value, egress: egress.value, isDefault: isDefault.value, businessUDP: businessUDP.value })
const dirty = computed(() => loaded.value && formSnapshot() !== initial.value)

const normalizePort = (row: HopForm) => {
  const n = Number(row.port)
  row.port = Number.isFinite(n) && n >= 0 ? Math.trunc(n) : 0
}
const errors = (row: HopForm) => endpointErrors(row.host, row.dialIP, Number(row.port) || 0)
const protoErrors = (row: HopForm) => protocolFieldErrors(row)
const tlsProtocol = (row: HopForm) => row.protocol !== 'ss2022' && row.protocol !== 'vless'
const hopHasDetailsError = (row: HopForm) =>
  Object.values(errors(row)).some(Boolean)
  || (!tlsProtocol(row) && !validProtocol(row))
  || (destinationChanged(row) && row.destinationApproval !== destination(row))

const duplicate = (row: HopForm) => hops.value.some(other => other !== row && row.nodeId && row.nodeId === other.nodeId)
const validID = (value: string) => /^node_[0-9a-f]{32}$/.test(value)
const exit = computed(() => hops.value.at(-1))

const role = (index: number) => label(hops.value.length === 1 ? 'node' : index === 0 ? 'ingress' : index === hops.value.length - 1 ? 'exit' : 'relay')
const pathText = computed(() => hops.value.map((h, i) => h.nodeId ? nodeName(h.nodeId) : role(i)).join(' → '))

const poolIssue = (row: HopForm) => ssPoolIssue(row, row.sockets, businessUDP.value)
const needsPoolRefresh = (row: HopForm) => row.protocol === 'ss2022' && !!saved.value && !row.sockets.length && saved.value.business_udp !== businessUDP.value
const poolErrors = computed(() => hops.value.filter(row => poolIssue(row) || needsPoolRefresh(row)))
const udpExitConflict = computed(() => businessUDP.value && !isDefault.value)
const expiredRows = computed(() => hops.value.filter(row => row.prepared && readyExpired(row)))
const socketID = (p: PinWire) => p.id + '/' + p.revision + '/' + p.digest
const chosenSocket = (row: HopForm) => row.sockets.find(s => row.config && samePin(s.pin, row.config))
function socketLabel(socket: SocketChoice, row: HopForm) {
  const range = listenerPorts(socket)
  const duplicate = row.sockets.some(s => s !== socket && s.protocol === socket.protocol &&
    s.spec.transport === socket.spec.transport && listenerPorts(s) === range)
  const protocol = socket.protocol === 'ss2022' ? 'SS2022' : socket.protocol === 'vless' ? 'VLESS' : t('features.routes.protocols.' + socket.protocol)
  return [protocol, transportName(socket.spec.transport).replaceAll(' ', ''), range, duplicate ? socket.pin.id.slice(-6) + ' · r' + socket.pin.revision : ''].filter(Boolean).join(' · ')
}
const outerTransport = (row: HopForm) => transportName(chosenSocket(row)?.spec.transport ?? socketTransport(row.protocol, businessUDP.value))

const canSave = computed(() => !udpExitConflict.value && !poolErrors.value.length && !expiredRows.value.length && validName(name.value) && (!custom.value || !!egress.value) && !!hops.value.length && hops.value.every(h =>
  !!h.nodeId && !duplicate(h) && (!h.readyRequired || h.prepared) && !!h.config && !!h.dns &&
  (!destinationChanged(h) || h.destinationApproval === destination(h)) &&
  !Object.values(errors(h)).some(Boolean) && validProtocol(h)))

const readinessHint = computed(() => {
  if (hops.value.some(h => !h.nodeId)) return label('readinessMissingNode')
  if (expiredRows.value.length) return label('refreshNamed', { nodes: expiredRows.value.map(h => nodeName(h.nodeId)).join(' / ') })
  if (poolErrors.value.length) return label('adjustNamed', { nodes: poolErrors.value.map(h => nodeName(h.nodeId)).join(' / ') })
  if (udpExitConflict.value) return ''
  if (hops.value.some(h => !h.config || !h.dns || (h.readyRequired && !h.prepared))) return label('readinessNodeNotReady')
  if (hops.value.some(h => tlsProtocol(h) && !h.sni)) return label('enterTLSName')
  if (custom.value && !egress.value) return label('readinessSelectPolicy')
  if (!canSave.value) return label('missingFields')
  return ''
})

const input = computed<RouteInput | undefined>(() => {
  if (!canSave.value || !egress.value || hops.value.some(readyExpired)) return undefined
  return {
    name: name.value,
    egress: egress.value,
    egress_is_default: isDefault.value,
    business_udp: businessUDP.value,
    hops: hops.value.map(h => ({
      node_id: h.nodeId,
      node_config: h.config!,
      dns: h.dns!,
      endpoint: {
        host: h.host,
        port: Number(h.port) || 0,
        protocol: h.protocol,
        cipher: h.cipher,
        server_name: h.sni,
        reality_public_key: h.publicKey,
        short_id: h.shortID,
        ...(h.leaf ? { tls_leaf_sha256: h.leaf } : {}),
      },
      dial_ip: h.dialIP,
    })),
  }
})
const canPublish = computed(() => !!input.value && !!saved.value && !!review.value && reviewState.canPublish(input.value, saved.value.pin))
const unchangedSaved = computed(() => !!input.value && !!saved.value && fingerprint(input.value) === fingerprint(routeInput(saved.value)))

function fromHop(h: HopWire): HopForm {
  return { nodeId: h.node_id, config: h.node_config, dns: h.dns, host: h.endpoint.host, port: h.endpoint.port, protocol: h.endpoint.protocol, cipher: h.endpoint.cipher, sni: h.endpoint.server_name, publicKey: h.endpoint.reality_public_key, shortID: h.endpoint.short_id, leaf: h.endpoint.tls_leaf_sha256, dialIP: h.dial_ip, sockets: [] }
}
function populate(value: RouteWire) {
  const v = routeInput(value)
  manualName.value = true; custom.value = !v.egress_is_default; selectedName.value = v.egress.id.slice(-8)
  name.value = v.name; hops.value = v.hops.map(fromHop); egress.value = v.egress; isDefault.value = v.egress_is_default; businessUDP.value = v.business_udp; saved.value = value; published.value = value.published; review.value = undefined
  reviewState.saved(v, value); initial.value = formSnapshot(); loaded.value = true
}
function load() {
  review.value = undefined; reviewState.invalidate(); loaded.value = false
  taskId.value = ''; businessUDP.value = false; setExitMode(false); published.value = undefined
  if (!routeId.value) {
    manualName.value = false; name.value = 'route-01'; hops.value = [blankHop()]; egress.value = undefined; saved.value = undefined; initial.value = formSnapshot(); loaded.value = true; loadNodes(); return
  }
  void a.run(signal => a.service.read.route(routeId.value!, signal), populate).then(value => {
    if (!value || a.scope.signal.aborted) return
    loadNodes()
  })
}
watch(routeId, load, { immediate: true })
watch(formSnapshot, () => { review.value = undefined; reviewState.invalidate() }, { flush: 'sync' })

function setExitMode(useCustom: boolean) {
  custom.value = useCustom; egress.value = undefined; isDefault.value = !useCustom; selectedName.value = ''
}
function editPath(edit: () => void) {
  const before = exit.value
  edit()
  if (before !== exit.value) setExitMode(false)
}
function selectPath(direct: boolean) {
  editPath(() => {
    if (direct && hops.value.length === 2) hops.value.pop()
    else if (!direct && hops.value.length === 1) hops.value.push(blankHop())
  })
}
function moveUp(index: number) {
  editPath(() => hops.value.splice(index - 1, 2, hops.value[index]!, hops.value[index - 1]!))
}
watch(pathText, () => {
  if (manualName.value || saved.value) return
  const auto = hops.value.filter(h => h.nodeId).map(h => nodeName(h.nodeId)).join(' → ')
  name.value = validName(auto) ? auto : 'route-01'
})

function loadNodes(direction = '') {
  if (direction === 'next' && nodes.value) nodePages.next(nodes.value)
  if (direction === 'previous') nodePages.previous()
  nodePageNumber.value = nodePages.page
  void a.run(signal => a.service.read.nodes({ limit: 25, cursor: nodePages.cursor }, signal), value => {
    nodes.value = value
    for (const n of value.items) nodeNames.value[n.id] = n.name
  })
}
function preparation(row: HopForm) {
  row.prepared = false; review.value = undefined; reviewState.invalidate()
  const nodeId = row.nodeId
  void a.run(signal => readyNodes.read(nodeId, signal), value => {
    if (row.nodeId !== nodeId) return
    const { hop, preparation: p, expiresAt } = value
    nodeNames.value[nodeId] = value.name
    if (hops.value.at(-1) === row && row.dns && !samePin(row.dns, p.dns.pin)) setExitMode(false)
    const selected = p.sockets.find(s => row.config && samePin(s.pin, row.config))
    const unchanged = hop && row.ready && samePreparedHop(row.ready, hop)
    if (hop) {
      if (!unchanged) Object.assign(row, fromHop(preparedHop(hop)))
    } else {
      row.dns = p.dns.pin
      if (!selected) row.host = row.dialIP = value.address
    }
    Object.assign(row, {
      ready: hop,
      readyRequired: true,
      readyUntil: expiresAt,
      prepared: true,
      preparationRevision: p.revision,
      destinationApproval: unchanged ? row.destinationApproval : undefined,
      sockets: p.sockets,
      dnsDescription: [...p.dns.bootstrap, ...p.dns.resolvers].join(' · '),
    })
    if (!hop && !selected) {
      const first = p.sockets.find(s => s.protocol === p.sockets[0]?.protocol && s.spec.transport === socketTransport(s.protocol, businessUDP.value)) ?? p.sockets[0]!
      changeSocket(row, socketID(first.pin))
    }
  })
}
function changeNode(row: HopForm, id: string) {
  Object.assign(row, blankHop(), { nodeId: id, config: undefined, dns: undefined, leaf: undefined, ready: undefined, prepared: false, readyUntil: undefined, preparationRevision: undefined, dnsDescription: undefined, destinationApproval: undefined })
  if (exit.value === row) setExitMode(false)
  review.value = undefined
  if (validID(id) && !duplicate(row)) preparation(row)
}
function changeSocket(row: HopForm, id: string) {
  const socket = row.sockets.find(s => socketID(s.pin) === id)
  if (!socket || row.ready) return
  const { spec } = socket
  const keepSNI = tlsProtocol(row) && socket.protocol !== 'ss2022' && socket.protocol !== 'vless' && !!row.leaf && row.leaf === spec.tls_leaf_sha256
  row.sni = keepSNI ? row.sni : spec.server_names[0] ?? ''
  row.cipher = socket.protocol === 'ss2022' ? row.cipher || ss2022Ciphers[0]! : ''
  row.config = socket.pin; row.protocol = socket.protocol; row.port = spec.requested_port
  row.shortID = spec.short_ids[0] ?? ''; row.leaf = spec.tls_leaf_sha256; row.publicKey = ''
}
function switchPool(row: HopForm) {
  const pools = poolIssue(row)?.options
  if (pools?.length === 1) changeSocket(row, socketID(pools[0]!.pin))
}
function applyPrepared(choices: DualRealityChoices) {
  const value = dualRealityInput(name.value, choices)
  hops.value = value.hops.map((hop, index) => ({ ...fromHop(hop), readyRequired: true, ready: index === 0 ? choices.ingress : choices.exit, prepared: false }))
  egress.value = value.egress; isDefault.value = value.egress_is_default; businessUDP.value = value.business_udp
}
defineExpose({ applyPrepared })

async function checkPrepared() {
  const selected = hops.value.filter(h => h.readyRequired || h.protocol === 'ss2022')
  const result = await a.run(async signal => {
    for (const row of selected) {
      const value = await readyNodes.read(row.nodeId, signal).catch(error => { row.prepared = false; throw error })
      if (row.protocol === 'ss2022' &&
          !value.preparation.sockets.some(s => row.config && samePin(row.config, s.pin) && s.protocol === 'ss2022' && s.spec.transport === (businessUDP.value ? 'tcp_udp' : 'tcp'))) {
        throw new APIError({ code: 'PREPARATION_STALE' })
      }
      if (!row.ready && !value.hop && row.config && row.dns &&
          (!row.readyRequired || value.preparation.revision === row.preparationRevision) && samePin(row.dns, value.preparation.dns.pin) &&
          value.preparation.sockets.some(socket => samePin(row.config!, socket.pin) && socket.protocol === row.protocol)) {
        row.readyUntil = value.expiresAt
        continue
      }
      if (!row.ready || !value.hop || !samePreparedHop(row.ready, value.hop)) { row.prepared = false; throw new APIError({ code: 'PREPARATION_STALE' }) }
      row.readyUntil = value.expiresAt
      if (!row.config || !row.dns || !samePin(row.config, value.hop.socket) || !samePin(row.dns, value.hop.dns) || row.publicKey !== value.hop.endpoint.reality_public_key || row.sni !== value.hop.endpoint.server_name || row.shortID !== value.hop.endpoint.short_id) {
        throw new APIError({ code: 'PREPARATION_STALE' })
      }
    }
    return true
  })
  if (!result) { review.value = undefined; reviewState.invalidate() }
  return result
}
async function saveDraft() {
  const last = exit.value
  if (!last?.dns || !canSave.value) return
  if (!egress.value && !custom.value) {
    const dns = last.dns
    await ensure.perform(() => a.service.defaultPolicy(last.nodeId, dns), result => { egress.value = result.pin; isDefault.value = true })
  }
  const value = input.value
  if (!value || a.scope.signal.aborted) return
  if (unchangedSaved.value) return true
  review.value = undefined; reviewState.invalidate()
  let ok = false
  await save.perform(() => a.service.saveRoute(value, saved.value?.pin), result => {
    saved.value = result; reviewState.saved(value, result); published.value = result.published; initial.value = formSnapshot()
    taskId.value = ''; ok = true
  })
  return ok
}
async function validate() {
  const pin = saved.value?.pin
  if (!pin || !unchangedSaved.value) return
  review.value = undefined; reviewState.invalidate()
  return a.run(signal => a.service.review(pin, signal), result => {
    if (!input.value) throw new APIError({ code: 'REVIEW_STALE' })
    reviewState.accept(input.value, result); review.value = result
  })
}
async function submit(action: 'save' | 'review' | 'publish') {
  if (locked.value || !canSave.value) return
  running.value = true
  try {
    if (!await checkPrepared() || a.scope.signal.aborted) return
    if (!await saveDraft() || action === 'save' || a.scope.signal.aborted) return
    if (action === 'review' || !canPublish.value) {
      const result = await validate()
      if (action === 'review' || !result || result.blocking.length || result.warnings.length) return
    }
    const pin = saved.value?.pin
    if (!pin || !canPublish.value || a.scope.signal.aborted || taskId.value) return
    await publish.perform(() => a.service.publish(pin, new Date(Date.now() + 120000).toISOString()), result => {
      taskId.value = result.task_id
      a.context.references.remember(result.task_id, { kind: 'route', id: pin.id })
      review.value = undefined; reviewState.invalidate()
    })
  } finally { running.value = false }
}
function rereadPublished() {
  if (locked.value) return
  const id = saved.value?.pin.id
  if (id) void a.run(signal => a.service.read.route(id, signal), value => {
    published.value = value.published
    if (saved.value && !samePin(saved.value.pin, value.pin)) { review.value = undefined; reviewState.invalidate() }
  })
}
function back() {
  const returnTo = createSafeReturnTo(router.resolve)(route.query.returnTo)
  if (returnTo) { void router.push(returnTo); return }
  const id = routeId.value ?? saved.value?.pin.id
  void router.push(id ? { name: 'route-detail', params: { routeId: id } } : { name: 'routes' })
}
onBeforeRouteLeave(() => {
  if (running.value) return false
  if (discard.value || (!dirty.value && !ensure.unknown.value && !save.unknown.value && !publish.unknown.value && !egressLocked.value)) return true
  return new Promise<boolean>(resolve => {
    dialog.warning({
      title: label('leaveTitle'), content: label('memoryDraft'),
      positiveText: label('discard'), negativeText: label('stay'),
      onPositiveClick: () => { discard.value = true; resolve(true) },
      onNegativeClick: () => resolve(false), onClose: () => resolve(false), onMaskClick: () => resolve(false),
    })
  })
})
</script>

<template>
  <div class="editor">
    <header class="page-heading">
      <h1>{{ label(routeId ? 'editor' : 'create') }}</h1>
      <button type="button" class="text-button" @click="back">← {{ label('back') }}</button>
    </header>

    <LiveFeedback :busy="a.busy.value" :error="a.error.value" :unknown="save.unknown.value" @replay="save.replay" />
    <LiveFeedback v-if="ensure.unknown.value" :busy="a.busy.value" :unknown="true" @replay="ensure.replay" />
    <LiveFeedback v-if="publish.unknown.value" :busy="a.busy.value" :unknown="true" @replay="publish.replay" />

    <div v-if="a.error.value?.problem.code === 'PREPARATION_NOT_READY' && exit?.nodeId" class="callout warning">
      <span>{{ label('nodePrepareHint') }}</span>
      <RouterLink :to="{ name: 'node-detail', params: { nodeId: exit.nodeId } }">{{ label('goToNode') }}</RouterLink>
    </div>

    <button v-if="!loaded" type="button" :disabled="locked" @click="load">{{ label('refresh') }}</button>
    <template v-else>
      <fieldset :disabled="locked">
        <section class="panel basics">
          <label>{{ label('routeName') }}
            <input v-model="name" :placeholder="label('routeNamePlaceholder')" maxlength="128" :aria-invalid="!validName(name)" @input="manualName = true" />
            <span v-if="!validName(name)" class="field-error">{{ label('nameFormat') }}</span>
          </label>
          <div v-if="hops.length <= 2" class="path-picker">
            <span class="path-label">{{ label('path') }} <HelpTip :text="label('readyHelp')" /></span>
            <div class="actions">
              <button type="button" data-testid="route-direct" :aria-pressed="hops.length === 1" @click="selectPath(true)">{{ label('directPath') }}</button>
              <button type="button" data-testid="route-chain" :aria-pressed="hops.length === 2" @click="selectPath(false)">{{ label('chainPath') }}</button>
            </div>
          </div>
        </section>

        <section class="panel">
          <div class="toolbar">
            <h2>{{ hops.length > 1 ? pathText : label('accessNode') }}</h2>
            <button type="button" class="text-button" @click="loadNodes()">{{ label('loadNodes') }}</button>
            <template v-if="nodePageNumber > 1 || nodes?.next_cursor">
              <button type="button" :disabled="nodePageNumber === 1" @click="loadNodes('previous')">{{ label('previous') }}</button>
              <span class="muted">{{ label('page') }} {{ nodePageNumber }}</span>
              <button type="button" :disabled="!nodes?.next_cursor" @click="loadNodes('next')">{{ label('next') }}</button>
            </template>
          </div>
          <p v-if="hops.length > 1" class="muted">{{ label('flowHint') }}</p>
          <p v-if="nodes && !nodes.items.length"><RouterLink :to="{ name: 'node-new' }">{{ t('features.nodes.live.add') }} →</RouterLink></p>

          <div class="hop-list" :class="{ pair: hops.length === 2 }">
            <article v-for="(row, index) in hops" :key="index">
              <label>
                <span><b v-if="hops.length > 1" class="step">{{ index + 1 }}</b>{{ role(index) }}</span>
                <select data-testid="route-node" :value="row.nodeId" @change="changeNode(row, ($event.target as HTMLSelectElement).value)">
                  <option value="">{{ label('selectNode') }}</option>
                  <option v-if="row.nodeId && !nodes?.items.some(n => n.id === row.nodeId)" :value="row.nodeId">{{ nodeName(row.nodeId) }}</option>
                  <option v-for="node in nodes?.items" :key="node.id" :value="node.id" :disabled="node.mode !== 'direct' || hops.some(h => h !== row && h.nodeId === node.id)">
                    {{ node.name }} · {{ node.mode !== 'direct' ? label('reverseUnavailable') : t('status.' + node.control) }}
                  </option>
                </select>
              </label>

              <details v-if="nodePageNumber > 1 || nodes?.next_cursor">
                <summary>{{ label('knownNode') }}</summary>
                <input :aria-label="label('knownNode')" :value="row.nodeId" @change="changeNode(row, ($event.target as HTMLInputElement).value.trim())" />
              </details>

              <p v-if="row.nodeId && !validID(row.nodeId)" class="field-error">{{ label('nodeIDFormat') }}</p>
              <p v-else-if="duplicate(row)" class="field-error">{{ label('duplicateNode') }}</p>
              <template v-else-if="row.nodeId">
                <div class="toolbar meta">
                  <span v-if="row.config">{{ label(index === 0 ? 'accessProtocol' : 'hopProtocol') }}　<strong>{{ t('features.routes.protocols.' + row.protocol) }}</strong> <HelpTip :text="label('selectProtocolHint')" /></span>
                  <span v-if="row.config">{{ label('port') }}　{{ row.port || label('autoPort') }}</span>
                  <button type="button" class="text-button" @click="preparation(row)">{{ label('loadReady') }}</button>
                  <RouterLink :to="{ name: 'node-detail', params: { nodeId: row.nodeId } }">{{ t('features.node-detail.NodeDetailPage.title') }}</RouterLink>
                </div>

                <p v-if="!a.busy.value && readyExpired(row)" class="field-error" role="alert">
                  {{ label(row.prepared ? 'readyStale' : 'readinessNodeNotReady') }}
                  <RouterLink :to="{ name: 'node-detail', params: { nodeId: row.nodeId } }">{{ label('goToNode') }}</RouterLink>
                </p>

                <template v-if="row.config">
                  <label v-if="row.sockets.length && !row.ready">{{ label('poolLabel') }}
                    <select data-testid="route-socket" :value="socketID(row.config)" :aria-invalid="!!poolIssue(row)" @change="changeSocket(row, ($event.target as HTMLSelectElement).value)">
                      <option v-for="socket in row.sockets" :key="socketID(socket.pin)" :value="socketID(socket.pin)">{{ socketLabel(socket, row) }}</option>
                    </select>
                  </label>
                  <div v-if="needsPoolRefresh(row) || poolIssue(row)" class="pool-fix" role="alert">
                    <span>{{ label(businessUDP ? 'needBoth' : 'needTCP') }}</span>
                    <button v-if="needsPoolRefresh(row)" type="button" @click="preparation(row)">{{ label('readPools') }}</button>
                    <button v-else-if="poolIssue(row)?.options.length === 1" type="button" data-testid="route-switch-pool" @click="switchPool(row)">{{ label('switchPool', { transport: businessUDP ? 'TCP + UDP' : 'TCP' }) }}</button>
                    <span v-else>{{ label(poolIssue(row)?.options.length ? 'choosePool' : 'preparePool') }}</span>
                  </div>
                  <p v-else class="transport-note">
                    <Icon name="info" :size="15" />
                    <span>{{ label('allowPort', { transport: outerTransport(row) }) }} {{ outerTransport(row) === 'UDP' && !businessUDP ? label('outerOnly') : '' }}</span>
                  </p>
                  <label v-if="tlsProtocol(row)">{{ label('tlsName') }}
                    <input v-model.trim="row.sni" data-testid="route-tls-name" autocomplete="off" spellcheck="false" placeholder="edge.example.com" :aria-invalid="!!row.sni && protoErrors(row).sni" />
                    <span :class="row.sni && protoErrors(row).sni ? 'field-error' : 'field-hint'">{{ label(row.sni && protoErrors(row).sni ? 'invalidTLSName' : 'tlsHint') }}</span>
                  </label>
                  <details :open="hopHasDetailsError(row)">
                    <summary>{{ label('advanced') }}</summary>
                    <div class="fields">
                      <label>{{ label('host') }}
                        <input v-model.trim="row.host" :aria-invalid="errors(row).host" />
                        <span v-if="errors(row).host" class="field-error">{{ label('invalidHost') }}</span>
                      </label>
                      <label><span>{{ label('dialIP') }} <HelpTip :text="label('dialHelp')" /></span>
                        <input v-model.trim="row.dialIP" :aria-invalid="errors(row).dialIP" />
                        <span v-if="errors(row).dialIP" class="field-error">{{ label('invalidIP') }}</span>
                      </label>
                      <label>{{ label(chosenSocket(row)?.spec.requested_port ? 'fixedPort' : 'portPool') }}
                        <input v-model.number="row.port" type="number" min="0" max="65535" :readonly="!!chosenSocket(row)?.spec.requested_port" :aria-invalid="errors(row).port" @blur="normalizePort(row)" />
                        <span v-if="errors(row).port" class="field-error">{{ label('invalidPort') }}</span>
                      </label>
                    </div>

                    <label v-if="destinationChanged(row)" class="check">
                      <input type="checkbox" :checked="row.destinationApproval === destination(row)" @change="row.destinationApproval = ($event.target as HTMLInputElement).checked ? destination(row) : undefined" />
                      {{ label('destinationConfirm') }}
                    </label>

                    <label v-if="row.protocol === 'vless'">
                      <span>{{ label('serverName') }} <HelpTip :text="label('sniHelp')" /></span>
                      <input v-model.trim="row.sni" :readonly="!!row.ready" :aria-invalid="protoErrors(row).sni" />
                      <span v-if="protoErrors(row).sni" class="field-error">{{ label('invalidSni') }}</span>
                    </label>
                    <template v-if="row.protocol === 'vless'">
                      <label>{{ label('publicKey') }}
                        <input v-model.trim="row.publicKey" :readonly="!!row.ready" autocomplete="off" :aria-invalid="protoErrors(row).publicKey" />
                        <span v-if="protoErrors(row).publicKey" class="field-error">{{ label('invalidPublicKey') }}</span>
                      </label>
                      <label>{{ label('shortID') }}
                        <input v-model.trim="row.shortID" :readonly="!!row.ready" :aria-invalid="protoErrors(row).shortID" />
                        <span v-if="protoErrors(row).shortID" class="field-error">{{ label('invalidShortId') }}</span>
                      </label>
                    </template>
                    <label v-if="row.protocol === 'ss2022'">{{ label('cipher') }}
                      <select v-model="row.cipher" :aria-invalid="protoErrors(row).cipher">
                        <option v-for="c in ss2022Ciphers" :key="c" :value="c">{{ c }}</option>
                      </select>
                      <span v-if="protoErrors(row).cipher" class="field-error">{{ label('invalidCipher') }}</span>
                    </label>

                    <p>{{ label('socketPin') }} <LivePin :pin="row.config" /></p>
                    <p v-if="row.dns">DNS <LivePin :pin="row.dns" /> {{ row.dnsDescription }}</p>
                  </details>
                  <p v-if="hopHasDetailsError(row)" class="field-error">{{ label('checkAdvanced') }}</p>
                </template>
              </template>

              <div v-if="index || hops.length > 2" class="actions">
                <button v-if="index" type="button" class="text-button" data-testid="route-move-up" @click="moveUp(index)">
                  {{ hops.length === 2 ? '⇄' : '↑' }} {{ label(hops.length === 2 ? 'swap' : 'move') }}
                </button>
                <button v-if="hops.length > 2" type="button" class="text-button" @click="editPath(() => hops.splice(index, 1))">{{ label('removeHop') }}</button>
              </div>
            </article>
          </div>

          <button v-if="hops.length >= 2" type="button" data-testid="route-add-hop" :disabled="hops.length >= 8" @click="hops.splice(hops.length - 1, 0, blankHop())">＋ {{ label('addHop') }}</button>
          <TrafficToggle v-model="businessUDP" test-id="route-business-udp" :title="label('businessUDP')" :hint="label(businessUDP ? 'udpOnHint' : 'udpOffHint')">
            <template v-if="businessUDP" #default>
              <details class="probe-help"><summary>{{ label('probeCheck') }}</summary>{{ label('udpHelp') }}</details>
            </template>
          </TrafficToggle>
        </section>
      </fieldset>

      <section class="panel finish">
        <h2>{{ label('exitMode') }}</h2>
        <p v-if="!exit?.dns" class="muted">{{ label('waitingExit') }}</p>
        <template v-else>
          <select :aria-label="label('exitMode')" :disabled="locked" :value="custom ? 'custom' : 'default'" @change="setExitMode(($event.target as HTMLSelectElement).value === 'custom')">
            <option value="default">{{ label('defaultExit') }} · {{ nodeName(exit.nodeId) }}</option>
            <option value="custom">{{ label('customExit') }}</option>
          </select>
          <LiveEgressPanel v-if="custom" :key="exit.nodeId + exit.dns.digest" :node-id="exit.nodeId" :dns="exit.dns"
            :disabled="writing" @cleared="egress = undefined; selectedName = ''" @locked="egressLocked = $event" @selected="(pin, value, title) => { egress = pin; isDefault = value; selectedName = title }" />
          <p v-if="custom" :class="egress ? 'callout success' : 'field-error'">
            {{ egress ? `${label('selectedPolicy')} · ${selectedName}` : label('policyRequired') }}
          </p>
        </template>

        <div v-if="udpExitConflict" class="pool-fix" role="alert">
          <span>{{ label('udpDefault') }}</span>
          <button type="button" :disabled="locked" @click="setExitMode(false)">{{ label('restoreDefault') }}</button>
          <button type="button" :disabled="locked" @click="businessUDP = false">{{ label('disableUDP') }}</button>
        </div>
        <div v-if="!udpExitConflict && !poolErrors.length && hops.every(row => row.config)" class="traffic-summary">
          <span>{{ label('applicationTraffic') }}</span>
          <TrafficBadge :udp="businessUDP" />
          <span class="protocol-chain">{{ hops.map(row => t('features.routes.protocols.' + row.protocol)).join(' → ') }}</span>
        </div>
        <div v-if="review && (review.blocking.length || review.warnings.length)" role="alert" class="callout warning">
          <div>
            <strong>{{ label('review') }}</strong>
            <p v-for="(issue, index) in [...review.blocking, ...review.warnings]" :key="index" class="field-error">
              {{ issue.code === 'EGRESS_NOT_CHECKED' ? label('uncheckedExit') : issue.path }} · {{ issue.code }}
            </p>
          </div>
        </div>
        <p v-else-if="review" class="callout success">{{ label('reviewOk') }}</p>

        <p v-if="taskId && unchangedSaved" class="callout info" role="status">{{ label('submitted') }}</p>
        <div v-else-if="readinessHint" class="actions muted">
          <span>{{ readinessHint }}</span>
          <button v-if="expiredRows[0]" type="button" class="text-button" :disabled="locked" @click="preparation(expiredRows[0])">
            {{ label('loadReady') }} · {{ nodeName(expiredRows[0].nodeId) }}
          </button>
        </div>

        <div class="actions">
          <button type="button" class="primary" data-testid="route-submit" :disabled="locked || !canSave || (!!taskId && unchangedSaved)" @click="submit('publish')">
            {{ label(canPublish && review?.warnings.length ? 'confirmPublish' : saved ? 'savePublish' : 'createPublish') }}
          </button>
          <button type="button" data-testid="route-save" :disabled="locked || !canSave || unchangedSaved" @click="submit('save')">{{ label('saveDraft') }}</button>
          <button v-if="saved && unchangedSaved && !taskId" type="button" class="text-button" :disabled="locked" @click="submit('review')">{{ label('validate') }}</button>
        </div>

        <p v-if="saved && unchangedSaved && !taskId" class="muted" role="status">{{ label('savedDraft') }} <LivePin :pin="saved.pin" /></p>
        <div v-if="saved" class="actions published-bar">
          <span v-if="published">{{ label('published') }} <LivePin :pin="published" /></span>
          <span v-else class="muted">{{ label('unpublished') }}</span>
          <button type="button" class="text-button" :disabled="locked" @click="rereadPublished">{{ label('rereadPublished') }}</button>
        </div>
      </section>

      <LiveTask v-if="taskId && saved" :task-id="taskId" :route-id="saved.pin.id" @refreshed="rereadPublished" />
    </template>
  </div>
</template>

<style scoped>
.editor { max-width: 960px; margin: 0 auto; }
.pool-fix, .transport-note, .traffic-summary { display: flex; gap: 8px; align-items: center; font-size: 13px; margin: 0 0 12px; }
.pool-fix { flex-wrap: wrap; color: #834b08; background: #fff6e7; border-radius: 10px; padding: 12px; }
.pool-fix button { min-height: 32px; padding: 5px 10px; }
.transport-note { align-items: flex-start; }
.transport-note svg { flex: none; margin-top: 3px; }
.traffic-summary { flex-wrap: wrap; margin: 0; border-top: 1px solid var(--color-border); padding-top: 14px; }
.protocol-chain { margin-left: auto; color: var(--color-muted); }
.probe-help summary { padding: 0; }
.probe-help[open] summary { margin-bottom: 6px; }
.hop-list + button { margin-bottom: 14px; }
.step { display: inline-grid; place-items: center; width: 22px; height: 22px; border-radius: 50%; margin-right: 8px; background: var(--color-primary); color: white; font-size: 12px; }
.meta strong { color: var(--color-primary); }
.toolbar h2 { overflow-wrap: anywhere; }
.actions { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
button[aria-pressed=true] { background: var(--color-primary); color: white; border-color: var(--color-primary); }
.basics { display: flex; gap: 16px 26px; align-items: flex-start; flex-wrap: wrap; }
.basics label { flex: 1 1 280px; margin-bottom: 0; }
.path-picker { display: grid; gap: 8px; }
.path-label { font-weight: 550; font-size: 14px; }
.hop-list { display: grid; gap: 12px 24px; }
.hop-list article { min-width: 0; padding: 14px 0 10px; }
article details { margin: 8px 0; }
article summary { padding: 6px 0; }
article .actions { margin-top: 8px; }
.toolbar.meta { font-size: 13px; gap: 6px 12px; margin: 6px 0; }
.finish { display: grid; gap: 12px; }
.finish h2 { font-size: 16px; margin: 0; }
.published-bar { margin-top: 4px; }
@media (min-width: 1080px) {
  .pair { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
article details input, article details select { margin-top: 6px; }
fieldset { border: 0; padding: 0; margin: 0; }
.toolbar { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.toolbar h2 { margin: 0 auto 0 0; }
article { border-top: 1px solid var(--color-border); padding: 16px 0; margin-top: 12px; }
label:not(.check) { display: grid; gap: 6px; margin-bottom: 14px; min-width: 0; }
input:not([type=checkbox]), select { width: 100%; }
.fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 220px), 1fr)); gap: 12px; margin-top: 14px; }
summary { font-size: 13px; color: var(--color-primary); }
</style>
