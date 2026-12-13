<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { useDialog } from 'naive-ui'
import { useI18n } from 'vue-i18n'
import type { HopWire, NodeSummary, Page, PinWire, RouteWire, RouteReviewWire } from '../../data/contracts'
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
import LiveEgressPanel from '../egress/LiveEgressPanel.vue'
interface SocketChoice { pin: PinWire; protocol: HopWire['endpoint']['protocol']; port: number; names: string[]; shortIDs: string[]; leaf?: string }
interface HopForm { nodeId: string; config?: PinWire; dns?: PinWire; host: string; port: number; protocol: HopWire['endpoint']['protocol']; cipher: string; sni: string; publicKey: string; shortID: string; leaf?: string; dialIP: string; sockets: SocketChoice[]; prepared?: boolean; preparationRevision?: number; dnsDescription?: string; ready?: PreparedRealityHop; readyRequired?: boolean; readyUntil?: number; destinationApproval?: string }
const route = useRoute(), router = useRouter(), dialog = useDialog(), { t } = useI18n(), a = useB10Action()
const readyNodes = createPreparedRoute({ api: a.context.api!, read: a.context.read!, session: a.context.session!, get capabilities() { return a.context.capabilities } })
const clock = ref(Date.now())
let clockTimer: ReturnType<typeof setInterval> | undefined
onMounted(() => { clockTimer = setInterval(() => { clock.value = Date.now() },1000) })
onBeforeUnmount(() => clearInterval(clockTimer))
const destination = (row: HopForm) => JSON.stringify([row.host,row.dialIP])
const destinationChanged = (row: HopForm) => !!row.ready && (row.host !== row.ready.endpoint.host || row.dialIP !== row.ready.dial_ip)
const readyExpired = (row: HopForm) => !!row.readyRequired && (!row.prepared || !row.readyUntil || row.readyUntil <= clock.value)
const save = useB10Mutation<RouteWire>(a), publish = useB10Mutation<import('../../data/contracts').TaskAcceptedWire>(a)
const label = (key: string) => t(`features.routes.live.${key}`)
const routeId = computed(() => typeof route.params.routeId === 'string' ? route.params.routeId : undefined)
const name = ref(''), hops = ref<HopForm[]>([]), egress = shallowRef<PinWire>(), isDefault = ref(true), businessUDP = ref(false)
const saved = shallowRef<RouteWire>(), review = shallowRef<RouteReviewWire>(), taskId = ref(''), published = shallowRef<PinWire | null>(), initial = ref(''), loaded = ref(false)
const nodes = shallowRef<Page<NodeSummary>>(), nodePages = createCursorPages(), nodePageNumber = ref(1), egressLocked = ref(false), discard = ref(false)
const reviewState = createReviewState()
const locked = computed(() => a.busy.value || save.unknown.value || publish.unknown.value || egressLocked.value)
const blankHop = (): HopForm => ({ nodeId: '', host: '', port: 0, protocol: 'vless', cipher: '', sni: '', publicKey: '', shortID: '', dialIP: '', sockets: [], readyRequired: true })
const formSnapshot = () => JSON.stringify({ name: name.value, hops: hops.value.map(({ readyUntil,...row }) => row), egress: egress.value, isDefault: isDefault.value, businessUDP: businessUDP.value })
const dirty = computed(() => loaded.value && formSnapshot() !== initial.value)
const input = computed<RouteInput | undefined>(() => {
  if (!name.value.trim() || !egress.value || !hops.value.length || new Set(hops.value.map(h => h.nodeId)).size !== hops.value.length || hops.value.some(h => readyExpired(h) || destinationChanged(h) && h.destinationApproval !== destination(h) || !h.config || !h.dns || !h.host || !h.dialIP || (h.protocol === 'vless' && (!/^[A-Za-z0-9_-]{43}$/.test(h.publicKey) || !h.sni || !/^(?:[a-fA-F0-9]{2}){1,8}$/.test(h.shortID))))) return undefined
  return { name: name.value, egress: egress.value, egress_is_default: isDefault.value, business_udp: businessUDP.value, hops: hops.value.map(h => ({ node_id: h.nodeId, node_config: h.config!, dns: h.dns!, endpoint: { host: h.host, port: h.port, protocol: h.protocol, cipher: h.cipher, server_name: h.sni, reality_public_key: h.publicKey, short_id: h.shortID, ...(h.leaf ? { tls_leaf_sha256: h.leaf } : {}) }, dial_ip: h.dialIP })) }
})
const canPublish = computed(() => !!input.value && !!saved.value && !!review.value && reviewState.canPublish(input.value,saved.value.pin))
const unchangedSaved = computed(() => !!input.value && !!saved.value && fingerprint(input.value) === fingerprint(routeInput(saved.value)))
function fromHop(h: HopWire): HopForm { return { nodeId: h.node_id, config: h.node_config, dns: h.dns, host: h.endpoint.host, port: h.endpoint.port, protocol: h.endpoint.protocol, cipher: h.endpoint.cipher, sni: h.endpoint.server_name, publicKey: h.endpoint.reality_public_key, shortID: h.endpoint.short_id, leaf: h.endpoint.tls_leaf_sha256, dialIP: h.dial_ip, sockets: [] } }
function populate(value: RouteWire) {
  const v = routeInput(value)
  name.value = v.name; hops.value = v.hops.map(fromHop); egress.value = v.egress; isDefault.value = v.egress_is_default; businessUDP.value = v.business_udp; saved.value = value; published.value = value.published; review.value = undefined
  reviewState.saved(v,value); initial.value = formSnapshot(); loaded.value = true
}
function load() {
  review.value = undefined; reviewState.invalidate(); loaded.value = false
  if (!routeId.value) { name.value = ''; hops.value = [blankHop(),blankHop()]; egress.value = undefined; saved.value = undefined; initial.value = formSnapshot(); loaded.value = true; return }
  void a.run(signal => a.service.read.route(routeId.value!,signal),populate)
}
watch(routeId,load,{ immediate: true })
watch(formSnapshot,() => { review.value = undefined; reviewState.invalidate() },{ flush: 'sync' })
function selectPath(direct: boolean) {
  if (direct && hops.value.length === 2) hops.value.splice(0,1)
  else if (!direct && hops.value.length === 1) hops.value.unshift(blankHop())
  review.value = undefined
}
function loadNodes(direction = '') {
  if (direction === 'next' && nodes.value) nodePages.next(nodes.value)
  if (direction === 'previous') nodePages.previous()
  nodePageNumber.value = nodePages.page
  void a.run(signal => a.service.read.nodes({ limit: 25, cursor: nodePages.cursor },signal),value => { nodes.value = value })
}
function preparation(row: HopForm) {
  row.prepared = false; review.value = undefined; reviewState.invalidate()
  const nodeId = row.nodeId
  void a.run(signal => readyNodes.read(nodeId,signal),value => {
    if (row.nodeId !== nodeId) return
    const { hop,preparation: p,expiresAt } = value
    if (hops.value.at(-1) === row && row.dns && !samePin(row.dns,hop.dns)) egress.value = undefined
    Object.assign(row,fromHop(preparedHop(hop)),{ ready: hop, readyRequired: true, readyUntil: expiresAt, prepared: true, preparationRevision: hop.node_revision, destinationApproval: undefined,
      sockets: p.sockets.map(s => ({ pin: s.pin, protocol: s.protocol, port: s.spec.requested_port, names: s.spec.server_names, shortIDs: s.spec.short_ids, leaf: s.spec.tls_leaf_sha256 })), dnsDescription: [...p.dns.bootstrap,...p.dns.resolvers].join(' · ') })
  })
}
function changeNode(row: HopForm, id: string) { Object.assign(row,blankHop(),{ nodeId: id, ready: undefined, prepared: false, readyUntil: undefined, preparationRevision: undefined, dnsDescription: undefined, destinationApproval: undefined }); egress.value = undefined; review.value = undefined; if (id) preparation(row) }
function changeSocket(row: HopForm, id: string) {
  const socket = row.sockets.find(s => s.pin.id === id); if (!socket) return
  row.readyRequired = true; row.ready = undefined; row.prepared = false; row.config = socket.pin; row.protocol = socket.protocol; row.port = socket.port; row.sni = socket.names[0] ?? ''; row.shortID = socket.shortIDs[0] ?? ''; row.leaf = socket.leaf; row.publicKey = ''; row.cipher = socket.protocol === 'ss2022' ? '2022-blake3-aes-128-gcm' : ''
}
// Integration entry for Q1's reviewed public choices. Selection order is explicit ingress then exit.
function applyPrepared(choices: DualRealityChoices) {
  const value = dualRealityInput(name.value,choices)
  hops.value = value.hops.map((hop,index) => ({ ...fromHop(hop), readyRequired: true, ready: index === 0 ? choices.ingress : choices.exit, prepared: false })); egress.value = value.egress; isDefault.value = value.egress_is_default; businessUDP.value = false
}
defineExpose({ applyPrepared })
async function checkPrepared() {
  const selected = hops.value.filter(h => h.readyRequired)
  const result = await a.run(async signal => {
    for (const row of selected) {
      const value = await readyNodes.read(row.nodeId,signal).catch(error => { row.prepared = false; throw error })
      if (!row.ready || !samePreparedHop(row.ready,value.hop)) { row.prepared = false; throw new APIError({ code: 'PREPARATION_STALE' }) }
      row.readyUntil = value.expiresAt
      if (!row.config || !row.dns || !samePin(row.config,value.hop.socket) || !samePin(row.dns,value.hop.dns) || row.publicKey !== value.hop.endpoint.reality_public_key || row.sni !== value.hop.endpoint.server_name || row.shortID !== value.hop.endpoint.short_id) throw new APIError({ code: 'PREPARATION_STALE' })
    }
    return true
  })
  if (!result) { review.value = undefined; reviewState.invalidate() }
  return result
}
async function saveDraft() {
  if (!await checkPrepared()) return
  const value = input.value; if (!value) return
  review.value = undefined; reviewState.invalidate()
  void save.perform(() => a.service.saveRoute(value,saved.value?.pin),result => {
    saved.value = result; reviewState.saved(value,result); published.value = result.published; initial.value = formSnapshot()
  })
}
async function validate() {
  if (!await checkPrepared()) return
  const value = input.value, pin = saved.value?.pin; if (!value || !pin || !unchangedSaved.value) return
  review.value = undefined; reviewState.invalidate()
  void a.run(signal => a.service.review(pin,signal),result => { if (!input.value) throw new APIError({ code: 'REVIEW_STALE' }); reviewState.accept(input.value,result); review.value = result })
}
async function publishDraft() {
  if (!await checkPrepared()) return
  const pin = saved.value?.pin; if (!pin || !canPublish.value) return
  void publish.perform(() => a.service.publish(pin,new Date(Date.now() + 120000).toISOString()),result => { taskId.value = result.task_id; a.context.references.remember(result.task_id,{ kind: 'route', id: pin.id }); review.value = undefined; reviewState.invalidate() })
}
function rereadPublished() { if (a.busy.value || save.unknown.value || publish.unknown.value || egressLocked.value) return; const id = saved.value?.pin.id; if (id) void a.run(signal => a.service.read.route(id,signal),value => { published.value = value.published; if (saved.value && !samePin(saved.value.pin,value.pin)) { review.value = undefined; reviewState.invalidate() } }) }
function back() { const returnTo = createSafeReturnTo(router.resolve)(route.query.returnTo); if (returnTo) { void router.push(returnTo); return }; const id = routeId.value ?? saved.value?.pin.id; void router.push(id ? { name: 'route-detail', params: { routeId: id } } : { name: 'routes' }) }
onBeforeRouteLeave(() => {
  if (discard.value || (!dirty.value && !save.unknown.value && !publish.unknown.value && !egressLocked.value)) return true
  return new Promise<boolean>(resolve => { dialog.warning({ title: label('leaveTitle'), content: label('memoryDraft'), positiveText: label('discard'), negativeText: label('stay'), onPositiveClick: () => { discard.value = true; resolve(true) }, onNegativeClick: () => resolve(false), onClose: () => resolve(false), onMaskClick: () => resolve(false) }) })
})
</script>
<template><div class="editor"><header><button @click="back">← {{ label('back') }}</button><h1>{{ label('editor') }}</h1></header><p>{{ label('memoryDraft') }}</p><p>{{ label('fixedPath') }}</p><LiveFeedback :busy="a.busy.value" :error="a.error.value" :unknown="save.unknown.value" @replay="save.replay" /><LiveFeedback :busy="a.busy.value" :unknown="publish.unknown.value" @replay="publish.replay" /><button v-if="!loaded" :disabled="locked" @click="load">{{ label('refresh') }}</button>
<template v-if="loaded"><fieldset :disabled="locked"><label>{{ label('name') }}<input v-model="name" maxlength="128" /></label><p>{{ label('readyHelp') }}</p><div v-if="hops.length <= 2" class="actions">
<button :aria-pressed="hops.length===1" @click="selectPath(true)">{{ label('directPath') }}</button>
<button :aria-pressed="hops.length===2" @click="selectPath(false)">{{ label('chainPath') }}</button>
</div><div class="actions"><button @click="loadNodes()">{{ label('loadNodes') }}</button><button :disabled="nodePageNumber === 1" @click="loadNodes('previous')">{{ label('previous') }}</button><span>{{ label('page') }} {{ nodePageNumber }}</span><button :disabled="!nodes?.next_cursor" @click="loadNodes('next')">{{ label('next') }}</button></div><p v-if="nodes && !nodes.items.length">{{ label('empty') }}</p><article v-for="(row,index) in hops" :key="index" class="panel"><h2>{{ label('hop') }} {{ index + 1 }} · {{ hops.length === 1 ? label('directPath') : index === 0 ? label('ingress') : index === hops.length - 1 ? label('exit') : label('relay') }}</h2><label>{{ label('node') }}<select :value="row.nodeId" @change="changeNode(row,($event.target as HTMLSelectElement).value)"><option value="">{{ label('selectNode') }}</option><option v-if="row.nodeId && !nodes?.items.some(n => n.id === row.nodeId)" :value="row.nodeId">{{ row.nodeId }}</option><option v-for="node in nodes?.items" :key="node.id" :value="node.id" :disabled="node.mode !== 'direct'">{{ node.name }} · {{ t(`status.${node.control}`) }} · {{ label(node.verification) }}</option></select></label><label>{{ label('knownNode') }}<input :value="row.nodeId" @change="changeNode(row,($event.target as HTMLInputElement).value)" /></label><button :disabled="!row.nodeId" @click="preparation(row)">{{ label('loadReady') }}</button><p v-if="row.preparationRevision">{{ label('preparation') }} r{{ row.preparationRevision }} · {{ label('observationCurrent') }}: {{ label(String(row.prepared && !readyExpired(row))) }}</p><p>{{ row.dnsDescription }}</p><p v-if="readyExpired(row)" role="alert">{{ label('readyStale') }}</p><label>{{ label('socket') }}<select :disabled="!!row.ready" :value="row.config?.id ?? ''" @change="changeSocket(row,($event.target as HTMLSelectElement).value)"><option value="">{{ label('selectSocket') }}</option><option v-if="row.config && !row.sockets.some(s => samePin(s.pin,row.config!))" :value="row.config.id">{{ row.config.id }} · r{{ row.config.revision }}</option><option v-for="socket in row.sockets" :key="socket.pin.id" :value="socket.pin.id">{{ socket.protocol }} · r{{ socket.pin.revision }} · {{ socket.pin.id }}</option></select></label><p v-if="row.config" class="pin">{{ label('socketPin') }}: {{ row.config.id }} · r{{ row.config.revision }} · {{ row.config.digest }}</p><p v-if="row.dns" class="pin">DNS: {{ row.dns.id }} · r{{ row.dns.revision }} · {{ row.dns.digest }}</p><p>{{ label('protocol') }}: {{ row.protocol }} <span v-if="row.protocol === 'vless'">· REALITY · XTLS Vision</span></p><label>{{ label('host') }}<input v-model="row.host" /></label><label>{{ label('dialIP') }}<input v-model="row.dialIP" /></label><label v-if="destinationChanged(row)"><input type="checkbox" :checked="row.destinationApproval === destination(row)" @change="row.destinationApproval = ($event.target as HTMLInputElement).checked ? destination(row) : undefined" />{{ label('destinationConfirm') }}</label><label>{{ label('portPool') }}<input v-model.number="row.port" type="number" min="0" max="65535" /></label><template v-if="row.protocol === 'vless'"><p>{{ label('publicMaterial') }}</p><label>{{ label('publicKey') }}<input v-model="row.publicKey" :readonly="!!row.ready" autocomplete="off" /></label><label>{{ label('serverName') }}<input v-model="row.sni" :readonly="!!row.ready" /></label><label>{{ label('shortID') }}<input v-model="row.shortID" :readonly="!!row.ready" /></label></template><template v-else><label>{{ label('serverName') }}<input v-model="row.sni" :readonly="!!row.ready" /></label><label v-if="row.protocol === 'ss2022'">{{ label('cipher') }}<input v-model="row.cipher" /></label></template><div class="actions"><button :disabled="index === 0" @click="hops.splice(index - 1,2,row,hops[index - 1]!); egress = undefined">↑ {{ label('move') }}</button><button :disabled="hops.length <= 1" @click="hops.splice(index,1); egress = undefined">{{ label('removeHop') }}</button></div></article><button :disabled="hops.length >= 8" @click="hops.push(blankHop()); egress = undefined">{{ label('addHop') }}</button><p v-if="businessUDP">{{ label('existingUDP') }}</p><button v-if="businessUDP" @click="businessUDP = false">{{ label('disableUDP') }}</button><p>{{ label('noMeasurement') }}</p></fieldset>
<LiveEgressPanel v-if="hops.at(-1)?.nodeId" :key="hops.at(-1)!.nodeId" :node-id="hops.at(-1)!.nodeId" :dns="hops.at(-1)?.dns" :disabled="a.busy.value || save.unknown.value || publish.unknown.value" @locked="egressLocked = $event" @selected="(pin,value) => { egress = pin; isDefault = value }" /><section class="panel"><p v-if="egress" class="pin">{{ label('selectedPolicy') }}: {{ egress.id }} · r{{ egress.revision }} · {{ egress.digest }}</p><p v-else>{{ label('policyRequired') }}</p><p v-if="!input">{{ label('missingFields') }}</p><p v-if="saved">{{ label('savedDraft') }}: {{ saved.pin.id }} · r{{ saved.pin.revision }} · {{ saved.pin.digest }}</p><div class="actions"><button :disabled="locked || !input" @click="saveDraft">{{ label('saveDraft') }}</button><button :disabled="locked || !unchangedSaved" @click="validate">{{ label('validate') }}</button><button :disabled="locked || !canPublish" @click="publishDraft">{{ label('publish') }}</button></div><div v-if="review"><h2>{{ label('review') }}</h2><p>{{ label('reviewWarning') }}</p><p>{{ label('blocking') }}: {{ review.blocking.length }} · {{ label('warnings') }}: {{ review.warnings.length }}</p><p v-for="(issue,index) in [...review.blocking,...review.warnings]" :key="index">{{ issue.path }} · {{ issue.code }} · {{ issue.line }}:{{ issue.column }}</p><p>{{ review.nodes.join(' → ') }}</p></div><p>{{ label('published') }}: {{ published ? `r${published.revision} · ${published.digest}` : label('unpublished') }}</p><button :disabled="locked || !saved" @click="rereadPublished">{{ label('rereadPublished') }}</button></section><LiveTask v-if="taskId && saved" :task-id="taskId" :route-id="saved.pin.id" @refreshed="rereadPublished" /></template></div></template>
<style scoped>button[aria-pressed=true]{background:#12665a;color:white;border-color:#12665a}.editor{display:grid;gap:16px;min-width:0}.actions{display:flex;flex-wrap:wrap;align-items:center;gap:8px}fieldset{border:0;padding:0;display:grid;gap:14px;min-width:0}label{display:grid;gap:6px;margin:10px 0}input,select,button{min-height:44px;max-width:100%;box-sizing:border-box}input,select{width:100%}button{white-space:normal}.pin{font-family:monospace;overflow-wrap:anywhere}.panel{min-width:0}h2{font-size:18px}@media(min-width:800px){article.panel{display:grid;grid-template-columns:1fr 1fr;gap:8px 18px}article.panel>h2,article.panel>p,article.panel>.actions{grid-column:1/-1}}</style>
