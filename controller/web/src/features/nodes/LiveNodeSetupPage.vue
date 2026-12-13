<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter, RouterLink } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { pageLocation, entityLocation } from '../../app/router'
import { livePageAvailable } from '../../app/access'
import type { NodeSummary, Page, EnrollmentStatusWire } from '../../data/contracts'
import { createQuickSetup, decodeSetupChoices, type SetupChoices, type SetupPlanWire, type SetupStatusWire } from '../../data/quick-setup'
import { createNodeSetup, leaveEnrollment, takeEnrollment, type EnrollmentMaterial } from '../../data/node-setup'
import { onlineCommand, onlineEndpointValid, installerCommand, installerInput, installerPlatformSupported, splitEntries, type InstallerOptions } from '../../data/installer'
import { newMutation } from '../../data/mutation'
import { samePin } from '../../data/task-references'
import { pollUntil } from '../../data/operations'
import { readyPublicHop } from '../../data/prepared-route'
import { APIError } from '../../data/errors'
import { useB10Action, useB10Mutation } from '../routes/live'
import LiveFeedback from '../routes/LiveFeedback.vue'
import LiveNodeMetadata from './LiveNodeMetadata.vue'
import LiveNodeResources from './LiveNodeResources.vue'
const route = useRoute(), router = useRouter(), { t } = useI18n(), a = useB10Action()
const services = { api: a.context.api!, read: a.context.read!, session: a.context.session!, get capabilities() { return a.context.capabilities } }
const quick = createQuickSetup(services), nodesAPI = createNodeSetup(services)
const l = (key: string) => t(`features.nodes.live.${key}`)
const nodeId = computed(() => typeof route.params.nodeId === 'string' ? route.params.nodeId : '')
const node = shallowRef<NodeSummary>(), status = shallowRef<SetupStatusWire>(), enrollment = shallowRef<EnrollmentStatusWire>(), material = shallowRef<EnrollmentMaterial>(), plan = shallowRef<SetupPlanWire>()
const core = ref(false), discovered = ref(false), choicesApproved = ref(false), reportApproved = ref(false), trustApproved = ref(false), inputApproved = ref(false), reuseIdentity = ref(false), reveal = ref(false), notice = ref('')
const creation = reactive({ name: '', control: '', proxy: '' })
const form = reactive({ listen: '', advertised: '', requested: 0, first: 0, last: 0, destination: '', names: '', bootstrap: '', resolvers: '', canary: '', canaryPort: 0, next: [] as string[] })
const knownNodes = shallowRef<Page<NodeSummary>>()
const install = reactive<InstallerOptions>({ system: 'systemd', controller: '', trustKey: '/media/trusted/release.pub', trustHash: '', installerHash: '', caFile: '/media/trusted/controller-ca.pem', caFingerprint: '', apiEndpoint: '', inputFile: '/secure/node-setup.input', protectEndpoints: [], protectNetworks: [], protectInterfaces: [] })
const onlineAPI = ref(/^\d+\.\d+\.\d+\.\d+$/.test(location.hostname) ? location.hostname + ':' + (location.port || '443') : '')
const approvedOnline = ref(false)
const manualOnline = shallowRef<{ line: string; expires: number }>()
const protection = reactive({ endpoints: '', networks: '', interfaces: '' })
const planMutation = useB10Mutation<SetupPlanWire>(a), applyMutation = useB10Mutation<SetupStatusWire>(a)
const credentialUnknown = ref(false)
let pendingCredential: { kind: 'create'; input: typeof creation; mutation: ReturnType<typeof newMutation> } | { kind: 'issue'; node: NodeSummary; mutation: ReturnType<typeof newMutation> } | undefined
const locked = computed(() => a.busy.value || planMutation.unknown.value || applyMutation.unknown.value || credentialUnknown.value)
const now = ref(Date.now()); let timer: ReturnType<typeof setInterval> | undefined
const activePlan = computed(() => !!plan.value && !!status.value?.plan && samePin(plan.value.plan,status.value.plan) && plan.value.node_revision === node.value?.revision && Date.parse(plan.value.expires_at) > now.value && !['stale','failed','ready','observing'].includes(status.value.state))
const currentReady = computed(() => {
  const s = status.value, n = node.value
  if (!s || !n || s.node_revision !== n.revision) return false
  try { readyPublicHop(s,n.id,now.value); return true } catch { return false }
})
const reportIdentity = computed(() => JSON.stringify([status.value?.node_revision,status.value?.plan,status.value?.report,status.value?.candidate,status.value?.state]))
const choices = computed<SetupChoices | undefined>(() => { try { return decodeSetupChoices({ protocol: 'vless', listen_address: form.listen, advertise_host: form.advertised, requested_port: form.requested, pool_first: form.first, pool_last: form.last, reality_destination: form.destination, server_names: splitEntries(form.names), dns: { bootstrap: splitEntries(form.bootstrap), resolvers: splitEntries(form.resolvers), ipv6: false }, canary: { host: form.canary, port: form.canaryPort }, allowed_next_nodes: form.next }) } catch { return undefined } })
const choicesValid = computed(() => choices.value !== undefined)
const platformSupported = computed(() => installerPlatformSupported(install.system,{ pool_first: form.first }))
const command = computed(() => { if (!platformSupported.value) return ''; if (material.value && install.caFingerprint !== material.value.ca_fingerprint) return ''; try { return installerCommand({ ...install, protectEndpoints: splitEntries(protection.endpoints), protectNetworks: splitEntries(protection.networks), protectInterfaces: splitEntries(protection.interfaces) }) } catch { return '' } })
const tokenUsable = computed(() => !!material.value && Date.parse(material.value.expires_at) > now.value)
const planMatchesForm = computed(() => !!plan.value && !!choices.value && JSON.stringify(plan.value.choices) === JSON.stringify(choices.value))
const canInput = computed(() => platformSupported.value && !!plan.value && installerPlatformSupported(install.system,plan.value.choices) && planMatchesForm.value && activePlan.value && trustApproved.value && inputApproved.value && !!command.value && (reuseIdentity.value || tokenUsable.value))
const canInstall = computed(() => location.protocol === 'https:' && activePlan.value && planMatchesForm.value && platformSupported.value && status.value?.state === 'awaiting_report' && onlineEndpointValid(onlineAPI.value) && approvedOnline.value)
watch([onlineAPI,plan,() => install.system],() => { approvedOnline.value = false })
watch([canInstall,now],() => {
  if (!canInstall.value || (manualOnline.value && manualOnline.value.expires <= now.value)) manualOnline.value = undefined
})
a.scope.signal.addEventListener('abort',() => { manualOnline.value = undefined },{ once: true })
async function copyOnline() {
  if (!node.value || !plan.value || !canInstall.value || locked.value) return
  const n = node.value, pin = plan.value.plan, system = install.system
  notice.value = ''
  manualOnline.value = undefined
  await a.run(async signal => {
    const result = await nodesAPI.ticket(n,pin,onlineAPI.value,signal)
    if (signal.aborted || !canInstall.value || Date.parse(result.expires_at) <= Date.now()) return
    const line = onlineCommand(location.origin,result.ticket,result.sha256,system)
    try { await navigator.clipboard.writeText(line) }
    catch {
      if (signal.aborted) return
      manualOnline.value = { line, expires: Date.parse(result.expires_at) }
      notice.value = l('onlineFailed')
      return
    }
    if (signal.aborted) return
    notice.value = l('onlineCopied') + ' ' + new Date(result.expires_at).toLocaleTimeString()
  })
}
const canApply = computed(() => status.value?.state === 'reported' && !!status.value.plan && !!status.value.report && status.value.node_revision === node.value?.revision && Date.parse(status.value.expires_at!) > now.value && reportApproved.value)
const canObserve = computed(() => !!node.value && !!status.value?.candidate && ['observing','ready','failed'].includes(status.value.state))
watch(() => JSON.stringify(form),() => { choicesApproved.value = false })
watch(() => JSON.stringify([install,protection]),() => { trustApproved.value = false; inputApproved.value = false })
watch(reportIdentity,() => { reportApproved.value = false })
watch(() => node.value?.revision,() => { choicesApproved.value = false })
watch(() => install.system,() => { choicesApproved.value = false })
watch(reuseIdentity,() => { inputApproved.value = false; reveal.value = false })
function acceptMaterial(value: EnrollmentMaterial) { material.value = value; install.controller = value.controller_url; reveal.value = false; reuseIdentity.value = false }
function load() {
  notice.value = ''; reportApproved.value = false; core.value = false
  if (!nodeId.value) return
  const id = nodeId.value
  void a.run(async signal => {
    const n = await services.read.node(id,signal)
    const e = await services.read.enrollment(id,signal)
    if (!a.context.capabilities.preparation || n.mode !== 'direct') return { n,e,s: undefined }
    const capability = await quick.discover(signal)
    if (capability.instance_id !== a.context.instanceID || !capability.api.nodes || !capability.api.preparation) throw new APIError({ code: 'CAPABILITY_UNAVAILABLE' })
    const s = n.mode === 'direct' ? await quick.status(id,signal) : undefined
    return { n,e,s }
  },({ n,e,s }) => { node.value = n; enrollment.value = e; status.value = s; core.value = !!s; discovered.value = true; if (!form.advertised) form.advertised = n.address || ''; const handoff = takeEnrollment(services,id); if (handoff) acceptMaterial(handoff) })
}
async function credential(kind: 'create' | 'issue', replay = false) {
  if (a.busy.value || (!replay && locked.value)) return
  if (!replay) pendingCredential = kind === 'create' ? { kind, input: { ...creation }, mutation: newMutation(0) } : node.value ? { kind, node: node.value, mutation: newMutation(node.value.revision) } : undefined
  const pending = pendingCredential; if (!pending) return
  await a.run(signal => pending.kind === 'create' ? nodesAPI.create(pending.input.name,pending.input.control,pending.input.proxy,pending.mutation,signal) : nodesAPI.issue(pending.node,pending.mutation,signal),value => {
    credentialUnknown.value = false; pendingCredential = undefined
    if (pending.kind === 'create') { leaveEnrollment(services,value); void router.replace(entityLocation('node',value.node_id)) }
    else { acceptMaterial(value); plan.value = undefined; load() }
  })
  if (pendingCredential) credentialUnknown.value = !a.error.value || ['OUTCOME_UNKNOWN','REQUEST_CANCELLED','STALE_RESPONSE','INVALID_API_RESPONSE'].includes(a.error.value.problem.code)
}
async function generate() {
  const approved = choices.value
  if (!node.value || !choicesApproved.value || !approved || !platformSupported.value || locked.value) return
  const original = node.value
  const fresh = await a.run(signal => services.read.node(original.id,signal))
  if (!fresh) return
  if (fresh.revision !== original.revision) { node.value = fresh; choicesApproved.value = false; notice.value = l('revisionChanged'); return }
  await planMutation.perform(() => quick.planIntent(original.id,approved,newMutation(original.revision),a.scope.signal),value => { plan.value = value; reportApproved.value = false; load() })
}
function apply() {
  const s = status.value, n = node.value
  if (!s?.plan || !s.report || !n || !canApply.value || locked.value) return
  void applyMutation.perform(() => quick.applyIntent(n.id,s.plan!,s.report!,newMutation(n.revision),a.scope.signal),value => { status.value = value; node.value = { ...n,revision: value.node_revision }; reportApproved.value = false; material.value = undefined; reveal.value = false })
}
function waitForReport() {
  if (!node.value || locked.value) return
  const id = node.value.id
  void a.run(signal => pollUntil({ signal, budgetMs: 60000, intervalMs: 1500, maxAttempts: 40, query: s => quick.status(id,s), done: s => !['awaiting_install','awaiting_report'].includes(s.state) }),value => { status.value = value; load() })
}
function observe() {
  const n = node.value, currentPlan = status.value?.plan
  if (!n || !currentPlan || locked.value || !canObserve.value) return
  void a.run(async signal => {
    try { await nodesAPI.observe(n,signal) }
    catch (error) {
      // BUSY means an observation is already pending. Follow its server status;
      // do not repeat the write or treat admission as readiness.
      if (!(error instanceof APIError && error.status === 409 && error.problem.code === 'OBSERVATION_BUSY')) throw error
    }
    return pollUntil({ signal, budgetMs: 60000, intervalMs: 1500, maxAttempts: 40,
      query: async s => {
        const value = await quick.status(n.id,s)
        if (value.state !== 'stale' && (value.node_revision !== n.revision || !value.plan || !samePin(value.plan,currentPlan))) {
          status.value = undefined
          throw new APIError({ code: 'SETUP_PLAN_STALE' },409)
        }
        return value
      },
      done: value => {
        if (value.state === 'stale' || value.state === 'failed') return true
        try { readyPublicHop(value,n.id); return true } catch { return false }
      },
    })
  },value => { status.value = value })
}
function loadNext() { void a.run(signal => services.read.nodes({ limit: 200 },signal),v => { knownNodes.value = v }) }
async function copyCommand() { notice.value = ''; try { await navigator.clipboard.writeText(command.value); notice.value = l('copied') } catch { notice.value = l('copyFailed') } }
function downloadInput() {
  if (!canInput.value || !plan.value) return
  try {
    const text = installerInput(plan.value,reuseIdentity.value ? '' : material.value!.token)
    const url = URL.createObjectURL(new Blob([text],{ type: 'application/json' })), link = document.createElement('a')
    link.href = url; link.download = 'node-setup.input'; link.click(); setTimeout(() => URL.revokeObjectURL(url),1000)
    notice.value = l('downloaded'); reveal.value = false
  } catch { notice.value = l('inputUnavailable') }
}
function clearSecret() { material.value = undefined; reveal.value = false; pendingCredential = undefined; credentialUnknown.value = false }
onMounted(() => { load(); timer = setInterval(() => { now.value = Date.now(); if (material.value && Date.parse(material.value.expires_at) <= now.value) { material.value = undefined; reveal.value = false } },1000) })
a.scope.signal.addEventListener('abort',clearSecret,{ once: true })
onBeforeUnmount(() => { clearInterval(timer); clearSecret() })
</script>

<template>
<div class="setup">
<header>
<RouterLink :to="pageLocation('nodes')">← {{ l('back') }}</RouterLink>
<h1>{{ nodeId ? node?.name || l('setup') : l('add') }}</h1>
<p>{{ l('goal') }}</p>
</header>
<LiveFeedback :busy="a.busy.value" :error="a.error.value" :unknown="planMutation.unknown.value" @replay="planMutation.replay" />
<LiveFeedback :unknown="applyMutation.unknown.value" :busy="a.busy.value" @replay="applyMutation.replay" />
<p v-if="notice" role="status">{{ notice }}</p>
<p v-if="credentialUnknown" role="alert">{{ l('credentialUnknown') }} <button :disabled="a.busy.value" @click="credential(pendingCredential?.kind || 'create',true)">{{ l('replayCredential') }}</button>
</p>
<form v-if="!nodeId" class="panel" @submit.prevent="credential('create')">
<h2>{{ l('basics') }}</h2>
<p>{{ l('directOnly') }}</p>
<fieldset :disabled="locked">
<label>{{ l('name') }}<input v-model="creation.name" required maxlength="128" />
</label>
<label>{{ l('controlAddress') }}<input v-model="creation.control" required maxlength="255" />
</label>
<label>{{ l('address') }}<input v-model="creation.proxy" required maxlength="255" />
</label>
<button type="submit" :disabled="!creation.name.trim() || !creation.control || !creation.proxy">{{ l('create') }}</button>
</fieldset>
</form>
<template v-else>
<LiveNodeResources :key="nodeId+'-resources'" :node-id="nodeId" />
<LiveNodeMetadata :key="nodeId" :node-id="nodeId" />
<div class="actions">
<button :disabled="locked" @click="load">{{ l('refresh') }}</button>
<button v-if="a.busy.value" @click="a.cancel">{{ l('stop') }}</button>
</div>
<p v-if="node">{{ node.id }} · {{ l('revision') }} r{{ node.revision }} · {{ t(`status.${node.control}`) }}<br>{{ l('enrollment') }}: {{ enrollment?.state }}</p>
<p>{{ l('recovery') }}</p>
<p v-if="!core">{{ discovered && node?.mode !== 'direct' ? l('directOnly') : l('coreUnavailable') }}</p>
<template v-if="node && core">
<section class="panel">
<h2>{{ l('status') }}: {{ l(`states.${status?.state || 'unplanned'}`) }}</h2>
<p>{{ l('stages') }}</p>
<p v-if="status?.issue" role="alert">{{ status.issue.code }}</p>
<p v-if="status?.state === 'stale'" role="alert">{{ l('stale') }}</p>
<p v-if="status?.state === 'ready' && !currentReady" role="alert">{{ l('readyExpired') }}</p>
<p v-if="status?.plan" class="pin">{{ l('planPin') }}: {{ status.plan.id }} · r{{ status.plan.revision }} · {{ status.plan.digest }}<br>{{ l('expires') }} {{ status.expires_at }}</p>
<details v-if="plan">
<summary>{{ l('approvedPlan') }}</summary>
<p>{{ l('listen') }}: {{ plan.choices.listen_address }} · {{ l('advertised') }}: {{ plan.choices.advertise_host }}</p>
<p>{{ l('requested') }}: {{ plan.choices.requested_port }} · {{ plan.choices.pool_first }}–{{ plan.choices.pool_last }}</p>
<p>{{ l('destination') }}: {{ plan.choices.reality_destination }} · {{ plan.choices.server_names.join(', ') }}</p>
<p>{{ l('bootstrap') }}: {{ plan.choices.dns.bootstrap.join(', ') }}<br>{{ l('resolvers') }}: {{ plan.choices.dns.resolvers.join(', ') }}</p>
<p>{{ l('canary') }}: {{ plan.choices.canary.host }}:{{ plan.choices.canary.port }}</p>
<p>{{ l('nextNodes') }}: {{ plan.choices.allowed_next_nodes.join(', ') || '—' }}</p>
</details>
<p v-if="status?.report" class="pin">{{ l('reportPin') }}: {{ status.report.id }} · r{{ status.report.revision }} · {{ status.report.digest }}</p>
<button :disabled="locked || !status || !['awaiting_install','awaiting_report'].includes(status.state)" @click="waitForReport">{{ l('wait') }}</button>
</section>
<section class="panel">
<h2>{{ l('choices') }}</h2>
<p>{{ l('policyHelp') }}</p>
<label>{{ l('system') }}<select v-model="install.system" :aria-label="l('system')" :disabled="locked">
<option value="systemd">Ubuntu / systemd</option>
<option value="openrc">Alpine / OpenRC</option>
</select>
</label>
<p>{{ l('openrcPorts') }}</p>
<p v-if="install.system === 'openrc' && !platformSupported" role="alert">{{ l('openrcUnsupported') }}</p>
<fieldset :disabled="locked">
<div class="grid">
<label>{{ l('listen') }}<input v-model="form.listen" placeholder="0.0.0.0" maxlength="15" />
</label>
<label>{{ l('advertised') }}<input v-model="form.advertised" maxlength="15" />
</label>
<label>{{ l('first') }}<input v-model.number="form.first" type="number" :min="install.system === 'openrc' ? 1024 : 1" max="65535" />
</label>
<label>{{ l('last') }}<input v-model.number="form.last" type="number" min="1" max="65535" />
</label>
<label>{{ l('requested') }}<input v-model.number="form.requested" type="number" min="0" max="65535" />
</label>
<label>{{ l('destination') }}<input v-model="form.destination" maxlength="64" />
</label>
<label>{{ l('names') }}<textarea v-model="form.names" maxlength="2048" />
</label>
<label>{{ l('bootstrap') }}<textarea v-model="form.bootstrap" maxlength="2048" />
</label>
<label>{{ l('resolvers') }}<textarea v-model="form.resolvers" maxlength="2048" />
</label>
<label>{{ l('canary') }}<input v-model="form.canary" maxlength="15" />
</label>
<label>{{ l('canaryPort') }}<input v-model.number="form.canaryPort" type="number" min="1" max="65535" />
</label>
</div>
<button @click="loadNext">{{ l('loadNext') }}</button>
<p v-if="knownNodes?.next_cursor">{{ l('nodeLimit') }}</p>
<label>{{ l('nextNodes') }}<select v-model="form.next" :aria-label="l('nextNodes')" multiple size="4">
<option v-for="n in knownNodes?.items.filter(n => n.id !== nodeId && n.mode === 'direct')" :key="n.id" :value="n.id">{{ n.name }} · {{ n.id }}</option>
</select>
</label>
<p>{{ l('fixed') }}</p>
<label class="check">
<input v-model="choicesApproved" type="checkbox" />{{ l('approveChoices') }} r{{ node.revision }}</label>
<button :disabled="!choicesApproved || !choicesValid || !platformSupported" @click="generate">{{ l('generate') }}</button>
</fieldset>
</section>
<section class="panel">
<h2>{{ l('onlineTitle') }}</h2>
<p>{{ l('onlineHelp') }}</p>
<fieldset :disabled="locked">
<label>{{ l('onlineEndpoint') }}<input v-model.trim="onlineAPI" placeholder="192.0.2.1:8443" maxlength="21" /></label>
<p v-if="!activePlan || !planMatchesForm">{{ l('planRequired') }}</p>
<label class="check"><input type="checkbox" v-model="approvedOnline"/>{{ l('onlineApprove') }}</label>
<button class="online" :disabled="!canInstall" @click="copyOnline">{{ l('onlineCopy') }}</button>
<button :disabled="!status || !['awaiting_install','awaiting_report'].includes(status.state)" @click="waitForReport">{{ l('waitOnline') }}</button>
<label v-if="manualOnline">{{ l('onlineManual') }}<textarea :value="manualOnline.line" readonly autocomplete="off" spellcheck="false" @focus="($event.target as HTMLTextAreaElement).select()" /></label>
</fieldset>
</section>
<section class="panel">
<h2>{{ l('install') }}</h2>
<p>{{ l('packageHelp') }}</p>
<p>{{ l('secretHelp') }}</p>
<p>{{ l('servicePaths') }}</p>
<fieldset :disabled="locked">
<div class="grid">

<label>{{ l('controller') }}<input v-model="install.controller" maxlength="2048" />
</label>
<label>{{ l('trustKey') }}<input v-model="install.trustKey" />
</label>
<label>{{ l('trustHash') }}<input v-model="install.trustHash" maxlength="64" />
</label>
<label>{{ l('installerHash') }}<input v-model="install.installerHash" maxlength="64" autocomplete="off" spellcheck="false" />
</label>
<p>{{ l('installerHashHelp') }}</p>
<label>{{ l('caFile') }}<input v-model="install.caFile" />
</label>
<label>{{ l('caFingerprint') }}<input v-model="install.caFingerprint" maxlength="64" />
</label>
<label>{{ l('apiEndpoint') }}<input v-model="install.apiEndpoint" />
</label>
<label>{{ l('protectEndpoints') }}<textarea v-model="protection.endpoints" maxlength="4096" />
</label>
<label>{{ l('protectNetworks') }}<textarea v-model="protection.networks" maxlength="4096" />
</label>
<label>{{ l('protectInterfaces') }}<textarea v-model="protection.interfaces" maxlength="4096" />
</label>
<label>{{ l('inputFile') }}<input v-model="install.inputFile" />
</label>
</div>
<p v-if="material">{{ l('serverFingerprint') }}: <code>{{ material.ca_fingerprint }}</code>
<br>{{ l('expires') }} {{ material.expires_at }}</p>
<label class="check">
<input v-model="trustApproved" type="checkbox" />{{ l('approveTrust') }}</label>
<label v-if="command && trustApproved">{{ l('command') }}<textarea :value="command" readonly rows="6" />
</label>
<button :disabled="!command || !trustApproved" @click="copyCommand">{{ l('copyCommand') }}</button>
<p v-if="!activePlan || !planMatchesForm">{{ l('planRequired') }}</p>
<label class="check">
<input v-model="reuseIdentity" type="checkbox" />{{ l('reuseIdentity') }}</label>
<p v-if="!tokenUsable && !reuseIdentity">{{ l('tokenMissing') }}</p>
<button v-if="tokenUsable && !reuseIdentity" @click="reveal = !reveal">{{ reveal ? l('hideToken') : l('showToken') }}</button>
<label v-if="reveal && material && !reuseIdentity">{{ l('oneTimeToken') }}<input :value="material.token" readonly autocomplete="off" spellcheck="false" />
</label>
<label class="check">
<input v-model="inputApproved" type="checkbox" />{{ l('approveInput') }}</label>
<button :disabled="!canInput" @click="downloadInput">{{ l('downloadInput') }}</button>
<details>
<summary>{{ l('reissue') }}</summary>
<p>{{ l('reissueWarning') }}</p>
<button @click="credential('issue')">{{ l('confirmReissue') }}</button>
</details>
</fieldset>
</section>
<section v-if="status?.candidate" class="panel">
<h2>{{ l('reportReview') }}</h2>
<p>{{ l('reportHelp') }}</p>
<dl>
<dt>{{ l('bootstrap') }}</dt>
<dd>{{ status.candidate.dns.bootstrap.join(', ') }}</dd>
<dt>{{ l('resolvers') }}</dt>
<dd>{{ status.candidate.dns.resolvers.join(', ') }}</dd>
</dl>
<p class="pin">DNS: {{ status.candidate.dns.pin.id }} · r{{ status.candidate.dns.pin.revision }} · {{ status.candidate.dns.pin.digest }}</p>
<div v-for="socket in status.candidate.sockets" :key="socket.pin.id">
<p>{{ l('listen') }}: {{ socket.spec.address }} · {{ l('requested') }} {{ socket.spec.requested_port }} · {{ socket.pool_first }}–{{ socket.pool_last }}</p>
<p>{{ l('destination') }}: {{ socket.spec.reality_destination }} · {{ socket.spec.server_names.join(', ') }}</p>
<p class="pin">{{ l('socketPin') }}: {{ socket.pin.id }} · r{{ socket.pin.revision }} · {{ socket.pin.digest }}</p>
</div>
<p>{{ l('publicEndpoint') }}: {{ status.candidate.endpoint.host }}:{{ status.candidate.endpoint.port }} · {{ status.candidate.endpoint.server_name }}</p>
<p class="pin">{{ l('publicKey') }}: {{ status.candidate.endpoint.reality_public_key }}<br>REALITY short ID: {{ status.candidate.endpoint.short_id }}</p>
<label class="check">
<input v-model="reportApproved" type="checkbox" :disabled="locked || status.state !== 'reported'" />{{ l('approveReport') }}</label>
<button :disabled="locked || !canApply" @click="apply">{{ l('apply') }}</button>
<button :disabled="locked || !canObserve" @click="observe">{{ l('observe') }}</button>
<p v-if="currentReady">{{ l('readyHelp') }} {{ status.observed_at }} → {{ status.prepared?.preparation.observation?.expires_at }}</p>
<RouterLink v-if="currentReady && livePageAvailable(a.context,'route-new')" :to="pageLocation('route-new')">{{ l('openRoute') }}</RouterLink>
</section>
</template>
</template>
</div>
</template>
<style scoped>.online{background:#12665a;color:white;border:0;border-radius:6px;font-weight:600}.online:disabled{opacity:.5}.setup{display:grid;gap:20px;min-width:0}.grid{display:grid;gap:12px;grid-template-columns:repeat(2,minmax(0,1fr))}fieldset{border:0;padding:0;min-width:0}label{display:grid;gap:6px;margin:12px 0}input,select,textarea,button{font:inherit;box-sizing:border-box;max-width:100%;min-height:44px}input,select,textarea{width:100%;border:1px solid var(--color-border);border-radius:5px;padding:9px;background:white;color:var(--color-text)}textarea{resize:vertical}.check{display:flex;align-items:flex-start;gap:10px}.check input{width:20px;min-height:20px;margin-top:3px;flex-shrink:0}button{padding:8px 14px;margin:6px 10px 6px 0;white-space:normal}.pin,code{overflow-wrap:anywhere;font-family:monospace}.panel{min-width:0}p{overflow-wrap:anywhere;line-height:1.7}.actions{display:flex;flex-wrap:wrap;gap:12px}dd{margin-left:0;overflow-wrap:anywhere}@media(max-width:700px){.grid{grid-template-columns:1fr}}</style>
