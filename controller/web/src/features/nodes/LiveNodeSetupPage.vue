<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter, RouterLink } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { NAlert, NButton, NCheckbox, NInput, NSelect, NTag } from 'naive-ui'
import HelpTip from '../../components/HelpTip.vue'
import Icon from '../../components/Icon.vue'
import PageHeader from '../../components/PageHeader.vue'
import SetupInput from './components/SetupInput.vue'
import SetupProgress from './components/SetupProgress.vue'
import { creationErrors, creationHintError, creationValues, defaultDNS, firstIPv4, managementEndpoint, proxyHostname, setupDefaults, setupFormChoices } from './setup-form'
import { pageLocation, entityLocation } from '../../app/router'
import { useFormat } from '../../composables/useFormat'
import { livePageAvailable } from '../../app/access'
import type { NodeSummary, Page, EnrollmentStatusWire } from '../../data/contracts'
import { createQuickSetup, type SetupPlanWire, type SetupStatusWire } from '../../data/quick-setup'
import { createNodeSetup, leaveEnrollment, takeEnrollment, type EnrollmentMaterial } from '../../data/node-setup'
import { onlineCommand, onlineEndpointValid, installerCommand, installerErrors, installerInput, installerPlatformSupported, splitEntries, type InstallerOptions } from '../../data/installer'
import { newMutation } from '../../data/mutation'
import { samePin } from '../../data/task-references'
import { createRequestScope, pollUntil } from '../../data/operations'
import { readyPublicHop } from '../../data/prepared-route'
import { APIError } from '../../data/errors'
import { useB10Action, useB10Mutation } from '../routes/live'
import LiveFeedback from '../routes/LiveFeedback.vue'
import LiveNodeMetadata from './LiveNodeMetadata.vue'
import LiveNodeResources from './LiveNodeResources.vue'
import NodeRemoval from '../node-detail/NodeRemoval.vue'

const route = useRoute(), router = useRouter(), { t, locale } = useI18n(), a = useB10Action()
const services = { api: a.context.api!, read: a.context.read!, session: a.context.session!, get capabilities() { return a.context.capabilities } }
const quick = createQuickSetup(services), nodesAPI = createNodeSetup(services)
const l = (key: string, params: Record<string, string | number> = {}) => t(`features.nodes.live.${key}`, params)
const { date } = useFormat()
const time = (value: string | number) => new Intl.DateTimeFormat(locale.value, { timeStyle: 'medium' }).format(new Date(value))
const fieldError = (key?: string) => key ? l(`errors.${key}`) : undefined

const nodeId = computed(() => typeof route.params.nodeId === 'string' ? route.params.nodeId : '')
const node = shallowRef<NodeSummary>(), status = shallowRef<SetupStatusWire>(), enrollment = shallowRef<EnrollmentStatusWire>(), material = shallowRef<EnrollmentMaterial>(), plan = shallowRef<SetupPlanWire>()
const core = ref(false), choicesApproved = ref(false), reportApproved = ref(false), trustApproved = ref(false), inputApproved = ref(false), reuseIdentity = ref(false), reveal = ref(false), notice = ref('')
const creation = reactive({ name: 'node-01', control: '', proxy: '' })
const customControl = ref(false), creationAdvanced = ref(false)
const creationInput = computed(() => creationValues(creation, customControl.value))
const creationValidation = computed(() => creationErrors(creationInput.value))
const creationTried = ref(false)

function creationErrorKey(field: 'name' | 'proxy' | 'control') {
  const err = creationValidation.value[field]
  if (err === 'nodeAddress' && (field === 'proxy' || field === 'control')) {
    return creationHintError(creationInput.value[field]) ?? err
  }
  return err
}

const form = reactive(setupDefaults())
const editChoices = ref(false), advanced = ref(false), extraProtections = ref(false), choicesTried = ref(false), onlineTried = ref(false), offlineTried = ref(false)
const portMode = ref<'auto' | 'custom'>('auto')
function setPortMode(mode: 'auto' | 'custom') {
  portMode.value = mode
  if (mode === 'auto') {
    form.first = '20000'
    form.last = '20099'
    form.requested = '0'
  }
}

const creationFields = [
  { field: 'name', label: 'name', example: 'edge-hkg-01' },
  { field: 'proxy', label: 'address', example: '203.0.113.10' },
] as const
const addressFields = [
  { field: 'names', example: 'tls.example.com' },
  { field: 'destination', example: '203.0.113.20:443' },
  { field: 'bootstrap', example: defaultDNS.bootstrap },
  { field: 'resolvers', example: defaultDNS.resolvers },
] as const
const canaryFields = [
  { field: 'canary', example: '198.51.100.10' },
  { field: 'canaryPort', example: '80' },
] as const
const canaries = shallowRef<{ host: string; port: number }[]>([])
const builtin = ref(false)
const managedTarget = shallowRef<{ destination: string; server_name: string }>()
const managedName = computed(() => !!managedTarget.value && splitEntries(form.names)[0] === managedTarget.value.server_name)
function restoreTarget() {
  if (!managedTarget.value) return
  form.names = managedTarget.value.server_name
  form.destination = managedTarget.value.destination
}
let defaultsLoaded = false
const endpointLabel = (host: string, port: string | number) => (host.includes(':') ? '[' + host + ']' : host) + ':' + port
const probeOptions = computed(() => canaries.value.map(({ host, port }, value) => ({ value, label: endpointLabel(host, port) })))
const selectedProbe = computed({
  get: () => canaries.value.findIndex(p => p.host === form.canary && String(p.port) === form.canaryPort),
  set(index: number) {
    const probe = canaries.value[index]
    if (!probe) return
    form.canary = probe.host
    form.canaryPort = String(probe.port)
  },
})
const customPortFields = ['first', 'last', 'requested'] as const
const offlineFields = [
  { field: 'controller', example: 'https://controller.example.com:9443' },
  { field: 'apiEndpoint', example: '192.0.2.10:443' },
  { field: 'trustKey', example: '/media/trusted/release.pub' },
  { field: 'trustHash', example: '' },
  { field: 'installerHash', example: '' },
  { field: 'caFile', example: '/media/trusted/controller-ca.pem' },
  { field: 'caFingerprint', example: '' },
  { field: 'inputFile', example: '/secure/node-setup.input' },
] as const
const protectionFields = [
  { field: 'endpoints', label: 'protectEndpoints', example: '127.0.0.1:8080' },
  { field: 'networks', label: 'protectNetworks', example: '192.0.2.0/24' },
  { field: 'interfaces', label: 'protectInterfaces', example: 'tun0' },
] as const
const platforms = [{ label: 'Ubuntu / systemd', value: 'systemd' }, { label: 'Alpine / OpenRC', value: 'openrc' }]
const knownNodes = shallowRef<Page<NodeSummary>>()
const relayOpen = ref(false), nextLoading = ref(false), nextFailed = ref(false)
const install = reactive<InstallerOptions>({ system: 'systemd', controller: '', trustKey: '/media/trusted/release.pub', trustHash: '', installerHash: '', caFile: '/media/trusted/controller-ca.pem', caFingerprint: '', apiEndpoint: managementEndpoint(location.origin), inputFile: '/secure/node-setup.input', protectEndpoints: [], protectNetworks: [], protectInterfaces: [] })
const onlineAPI = ref(managementEndpoint(location.origin))
const approvedOnline = ref(false)
const onlineNotice = ref(''), offlineCopyNotice = ref(''), inputNotice = ref('')
const manualOnline = shallowRef<{ line: string; expires: number }>()
const protection = reactive({ endpoints: '', networks: '', interfaces: '' })
const planMutation = useB10Mutation<SetupPlanWire>(a), applyMutation = useB10Mutation<SetupStatusWire>(a)
const credentialUnknown = ref(false)
let pendingCredential: { kind: 'create'; input: typeof creation; mutation: ReturnType<typeof newMutation> } | { kind: 'issue'; node: NodeSummary; mutation: ReturnType<typeof newMutation> } | undefined
const locked = computed(() => a.busy.value || planMutation.unknown.value || applyMutation.unknown.value || credentialUnknown.value)
const now = ref(Date.now()); let timer: ReturnType<typeof setInterval> | undefined
const activePlan = computed(() => !!plan.value && !!status.value?.plan && samePin(plan.value.plan, status.value.plan) && plan.value.node_revision === node.value?.revision && Date.parse(plan.value.expires_at) > now.value && !['stale', 'failed', 'ready', 'observing'].includes(status.value.state))
const currentReady = computed(() => {
  const s = status.value, n = node.value
  if (!s || !n || s.node_revision !== n.revision) return false
  try { readyPublicHop(s, n.id, now.value); return true } catch { return false }
})
const reportIdentity = computed(() => JSON.stringify([status.value?.node_revision, status.value?.plan, status.value?.report, status.value?.candidate, status.value?.state]))
const checkedChoices = computed(() => setupFormChoices(form, install.system))
const choices = computed(() => checkedChoices.value.value)
const advancedInvalid = computed(() => Object.keys(checkedChoices.value.errors).some(key => key !== 'advertised' && key !== 'next'))
const defaultDNSActive = computed(() => form.bootstrap === defaultDNS.bootstrap && form.resolvers === defaultDNS.resolvers)
const setupSummary = computed(() => {
  const dns = defaultDNSActive.value ? 'Cloudflare DNS' : l('customDNS')
  const probe = builtin.value && selectedProbe.value === 0 ? l('builtinProbe') : l('customProbe')
  return [`SNI ${splitEntries(form.names)[0]}`, dns, probe].join(' · ')
})
const platformSupported = computed(() => installerPlatformSupported(install.system, { pool_first: Number(form.first) }))
const offlineOptions = computed(() => ({
  ...install, protectEndpoints: splitEntries(protection.endpoints),
  protectNetworks: splitEntries(protection.networks), protectInterfaces: splitEntries(protection.interfaces),
}))
const offlineErrors = computed(() => {
  const errors = installerErrors(offlineOptions.value)
  if (!errors.caFingerprint && material.value && install.caFingerprint !== material.value.ca_fingerprint) errors.caFingerprint = 'fingerprintMismatch'
  return errors
})
const command = computed(() => {
  if (!platformSupported.value || Object.keys(offlineErrors.value).length) return ''
  return installerCommand(offlineOptions.value)
})
const onlineError = computed(() => !onlineAPI.value ? 'required' : !onlineEndpointValid(onlineAPI.value) ? 'endpoint' : undefined)
const tokenUsable = computed(() => !!material.value && Date.parse(material.value.expires_at) > now.value)
const planMatchesForm = computed(() => !!plan.value && !!choices.value && JSON.stringify(plan.value.choices) === JSON.stringify(choices.value))
const canInput = computed(() => platformSupported.value && !!plan.value && installerPlatformSupported(install.system, plan.value.choices) && planMatchesForm.value && activePlan.value && trustApproved.value && inputApproved.value && !!command.value && (reuseIdentity.value || tokenUsable.value))
const secureConsole = location.protocol === 'https:'
const canInstall = computed(() => secureConsole && activePlan.value && planMatchesForm.value && platformSupported.value && status.value?.state === 'awaiting_report' && !onlineError.value && approvedOnline.value)

watch([onlineAPI, plan, () => install.system], () => { approvedOnline.value = false; onlineNotice.value = '' })
watch([canInstall, now], () => {
  if (manualOnline.value && manualOnline.value.expires <= now.value) onlineNotice.value = l('commandExpired')
  if (!canInstall.value || (manualOnline.value && manualOnline.value.expires <= now.value)) manualOnline.value = undefined
})
a.scope.signal.addEventListener('abort', () => { manualOnline.value = undefined }, { once: true })

let consoleHostResolved = false
watch(
  () => [nodeId.value, status.value?.state, core.value] as const,
  ([id, state, isCore]) => {
    if (!id || !isCore || !secureConsole || consoleHostResolved || onlineAPI.value) return
    if (state !== 'awaiting_install' && state !== 'awaiting_report' && state !== 'reported') return
    const host = location.hostname
    if (!host || firstIPv4([host])) return
    consoleHostResolved = true
    void a.scope.run(signal => nodesAPI.resolve(host, signal)).then(res => {
      if (a.scope.signal.aborted || onlineAPI.value) return
      const ip = firstIPv4(res.addresses)
      if (ip) {
        const endpoint = `${ip}:${location.port || '443'}`
        if (onlineEndpointValid(endpoint)) onlineAPI.value = install.apiEndpoint = endpoint
      }
    }).catch(() => { /* ignore auto-resolve failure; manual input still available */ })
  },
  { immediate: true },
)

async function copyOnline() {
  if (!node.value || !plan.value || !canInstall.value || locked.value) return
  const n = node.value, pin = plan.value.plan, system = install.system
  onlineNotice.value = ''
  manualOnline.value = undefined
  await a.run(async signal => {
    const result = await nodesAPI.ticket(n, pin, onlineAPI.value, signal)
    if (signal.aborted || !canInstall.value || Date.parse(result.expires_at) <= Date.now()) return
    const line = onlineCommand(location.origin, result.ticket, result.sha256, system)
    try { await navigator.clipboard.writeText(line) }
    catch {
      if (signal.aborted) return
      manualOnline.value = { line, expires: Date.parse(result.expires_at) }
      onlineNotice.value = l('onlineFailed')
      return
    }
    if (signal.aborted) return
    onlineNotice.value = l('onlineCopied', { time: time(result.expires_at) })
  })
}

const waitingForReport = computed(() => status.value?.state === 'awaiting_install' || status.value?.state === 'awaiting_report')
const steps = ['create', 'configure', 'execute', 'review'] as const
const step = computed(() => !nodeId.value ? 0 : status.value?.candidate ? 3 : waitingForReport.value ? 2 : 1)
const nextAction = computed(() => {
  if (!nodeId.value) return 'create'
  if (!core.value) return a.busy.value ? 'loading' : 'recover'
  if (currentReady.value) return 'ready'
  if (status.value?.state === 'reported') return 'apply'
  if (status.value?.candidate) return 'observe'
  if (waitingForReport.value) return activePlan.value && planMatchesForm.value ? 'execute' : 'resume'
  return 'configure'
})
const nextOptions = computed(() => {
  const nodes = knownNodes.value?.items.filter(n => n.id !== nodeId.value && n.mode === 'direct') ?? []
  const counts = new Map<string, number>()
  for (const n of nodes) counts.set(n.name, (counts.get(n.name) ?? 0) + 1)
  return nodes.map(n => ({
    label: counts.get(n.name) === 1 ? n.name : n.name + ' · ' + n.id.slice(-8),
    value: n.id,
    disabled: form.next.length >= 8 && !form.next.includes(n.id),
  }))
})
function nextNames(ids: string[]) {
  return ids.map(id => nextOptions.value.find(n => n.value === id)?.label ?? id).join(', ')
}

const resolving = ref(false), resolveFailed = ref(false)
let lookup: ReturnType<typeof createRequestScope> | undefined
watch(() => form.names, () => {
  if (managedTarget.value && !managedName.value && form.destination === managedTarget.value.destination) form.destination = ''
}, { flush: 'sync' })
watch([() => form.names, () => form.destination], () => {
  lookup?.cancel()
  resolving.value = false
  resolveFailed.value = false
}, { flush: 'sync' })

async function resolveReality() {
  const name = splitEntries(form.names)[0]
  if (locked.value || resolving.value || managedName.value || !name || checkedChoices.value.errors.names) return
  const request = lookup = createRequestScope(a.scope.signal)
  resolveFailed.value = false
  resolving.value = true
  choicesApproved.value = false
  try {
    const { addresses } = await request.run(signal => nodesAPI.resolve(name, signal))
    if (request.signal.aborted) return
    const ip = firstIPv4(addresses)
    if (ip) form.destination = `${ip}:443`
    else resolveFailed.value = true
  } catch {
    if (!request.signal.aborted) resolveFailed.value = true
  } finally {
    if (lookup === request) resolving.value = false
  }
}

function approveChoices(checked: boolean) {
  choicesTried.value = true
  if (checked && advancedInvalid.value) {
    advanced.value = true
    if (checkedChoices.value.errors.first || checkedChoices.value.errors.last || checkedChoices.value.errors.requested) {
      portMode.value = 'custom'
    }
  }
  if (checked && checkedChoices.value.errors.next) relayOpen.value = true
  choicesApproved.value = checked && !!choices.value
}
function approveOnline(checked: boolean) {
  onlineTried.value = true
  approvedOnline.value = checked && !onlineError.value
}
function approveOffline(checked: boolean) {
  offlineTried.value = true
  if (checked && protectionFields.some(item => offlineErrors.value[item.label])) extraProtections.value = true
  trustApproved.value = checked && !!command.value
}
function create() {
  creationTried.value = true
  if (customControl.value && creationValidation.value.control) creationAdvanced.value = true
  if (locked.value || Object.keys(creationValidation.value).length) return
  void credential('create')
}

const canApply = computed(() => status.value?.state === 'reported' && !!status.value.plan && !!status.value.report && status.value.node_revision === node.value?.revision && Date.parse(status.value.expires_at!) > now.value && reportApproved.value)
const canObserve = computed(() => !!node.value && !!status.value?.candidate && ['observing', 'ready', 'failed'].includes(status.value.state))
watch(() => JSON.stringify(form), () => { choicesApproved.value = false })
watch(() => JSON.stringify([install, protection]), () => { trustApproved.value = false; inputApproved.value = false; offlineCopyNotice.value = ''; inputNotice.value = '' })
watch(reportIdentity, () => { reportApproved.value = false })
watch(() => status.value?.prepared?.allowed_next_nodes, ids => {
  if (!ids) return
  if (!editChoices.value && !plan.value) form.next = [...ids]
  if (ids.length && !knownNodes.value) void loadNext()
})
watch(() => node.value?.revision, () => { choicesApproved.value = false })
watch(() => install.system, () => { choicesApproved.value = false })
watch(reuseIdentity, () => { inputApproved.value = false; reveal.value = false })
function acceptMaterial(value: EnrollmentMaterial) { material.value = value; install.controller = value.controller_url; reveal.value = false; reuseIdentity.value = false }
function load() {
  notice.value = ''; reportApproved.value = false
  if (!nodeId.value) return
  const id = nodeId.value
  void a.run(async signal => {
    const n = await services.read.node(id, signal)
    const e = await services.read.enrollment(id, signal)
    if (signal.aborted) return { n, e, s: undefined }
    node.value = n
    enrollment.value = e
    const handoff = takeEnrollment(services, id)
    if (handoff) acceptMaterial(handoff)
    if (!a.context.capabilities.preparation || n.mode !== 'direct') return { n, e, s: undefined }
    const capability = await quick.discover(signal)
    if (capability.instance_id !== a.context.instanceID || !capability.api.nodes || !capability.api.preparation) throw new APIError({ code: 'CAPABILITY_UNAVAILABLE' })
    const domain = !defaultsLoaded && proxyHostname(n.address)
    const [s, defaults, resolved] = await Promise.all([
      quick.status(id, signal),
      defaultsLoaded ? undefined : nodesAPI.defaults(signal).catch(() => undefined),
      domain ? nodesAPI.resolve(domain, signal).catch(() => undefined) : undefined,
    ])
    if (!signal.aborted && !defaultsLoaded) {
      canaries.value = defaults?.canaries ?? []
      builtin.value = !!defaults?.builtin
      managedTarget.value = defaults?.reality
      Object.assign(form, setupDefaults(n.address, defaults, firstIPv4(resolved?.addresses)))
      if (form.requested !== '0' || form.first !== '20000' || form.last !== '20099') {
        portMode.value = 'custom'
      }
      if (defaults?.api_endpoint && onlineEndpointValid(defaults.api_endpoint)) {
        onlineAPI.value = install.apiEndpoint = defaults.api_endpoint
      }
      advanced.value = advancedInvalid.value
      defaultsLoaded = true
    }
    return { n, e, s }
  }, ({ n, e, s }) => { node.value = n; enrollment.value = e; status.value = s; core.value = !!s })
}
async function credential(kind: 'create' | 'issue', replay = false) {
  if (a.busy.value || (!replay && locked.value)) return
  if (!replay) pendingCredential = kind === 'create' ? { kind, input: creationInput.value, mutation: newMutation(0) } : node.value ? { kind, node: node.value, mutation: newMutation(node.value.revision) } : undefined
  const pending = pendingCredential; if (!pending) return
  await a.run(signal => pending.kind === 'create' ? nodesAPI.create(pending.input.name, pending.input.control, pending.input.proxy, pending.mutation, signal) : nodesAPI.issue(pending.node, pending.mutation, signal), value => {
    credentialUnknown.value = false; pendingCredential = undefined
    if (pending.kind === 'create') { leaveEnrollment(services, value); void router.replace(entityLocation('node', value.node_id)) }
    else {
      acceptMaterial(value)
      plan.value = undefined
      status.value = undefined
      core.value = false
      load()
    }
  })
  if (pendingCredential) credentialUnknown.value = !a.error.value || ['OUTCOME_UNKNOWN', 'REQUEST_CANCELLED', 'STALE_RESPONSE', 'INVALID_API_RESPONSE'].includes(a.error.value.problem.code)
}
async function generate() {
  const approved = choices.value
  if (!node.value || !choicesApproved.value || !approved || !platformSupported.value || locked.value || resolving.value) return
  const original = node.value
  const fresh = await a.run(signal => services.read.node(original.id, signal))
  if (!fresh) return
  if (fresh.revision !== original.revision) { node.value = fresh; choicesApproved.value = false; notice.value = l('revisionChanged'); return }
  await planMutation.perform(() => quick.planIntent(original.id, approved, newMutation(original.revision), a.scope.signal), value => { plan.value = value; editChoices.value = false; choicesApproved.value = false; reportApproved.value = false; load() })
}
function apply() {
  const s = status.value, n = node.value
  if (!s?.plan || !s.report || !n || !canApply.value || locked.value) return
  void applyMutation.perform(() => quick.applyIntent(n.id, s.plan!, s.report!, newMutation(n.revision), a.scope.signal), value => { status.value = value; node.value = { ...n, revision: value.node_revision }; reportApproved.value = false; material.value = undefined; reveal.value = false })
}
function waitForReport() {
  if (!node.value || locked.value || !waitingForReport.value) return
  const id = node.value.id
  notice.value = ''
  void a.run(async signal => {
    try {
      return await pollUntil({
        signal, budgetMs: 60000, intervalMs: 1500, maxAttempts: 40,
        query: s => quick.status(id, s), done: s => !['awaiting_install', 'awaiting_report'].includes(s.state),
      })
    } catch (error) {
      if (!(error instanceof APIError && error.problem.code === 'POLL_EXPIRED')) throw error
      notice.value = l('reportPending')
    }
  }, value => { if (value) { status.value = value; load() } })
}
function observe() {
  const n = node.value, currentPlan = status.value?.plan
  if (!n || !currentPlan || locked.value || !canObserve.value) return
  void a.run(async signal => {
    try { await nodesAPI.observe(n, signal) }
    catch (error) {
      if (!(error instanceof APIError && error.status === 409 && error.problem.code === 'OBSERVATION_BUSY')) throw error
    }
    return pollUntil({
      signal, budgetMs: 60000, intervalMs: 1500, maxAttempts: 40,
      query: async s => {
        const value = await quick.status(n.id, s)
        if (value.state !== 'stale' && (value.node_revision !== n.revision || !value.plan || !samePin(value.plan, currentPlan))) {
          status.value = undefined
          throw new APIError({ code: 'SETUP_PLAN_STALE' }, 409)
        }
        return value
      },
      done: value => {
        if (value.state === 'stale' || value.state === 'failed') return true
        try { readyPublicHop(value, n.id); return true } catch { return false }
      },
    })
  }, value => { status.value = value })
}
function toggleRelay(event: Event) {
  relayOpen.value = (event.target as HTMLDetailsElement).open
  if (relayOpen.value && !knownNodes.value) void loadNext()
}
async function loadNext() {
  if (nextLoading.value) return
  nextLoading.value = true
  nextFailed.value = false
  const cursor = knownNodes.value?.next_cursor ?? undefined
  try {
    const page = await a.scope.run(signal => services.read.nodes({ limit: 200, cursor }, signal))
    const items = cursor ? [...(knownNodes.value?.items ?? []), ...page.items] : page.items
    knownNodes.value = { ...page, items }
  } catch {
    if (!a.scope.signal.aborted) nextFailed.value = true
  } finally { nextLoading.value = false }
}
async function copyCommand() {
  if (locked.value || !trustApproved.value || !command.value) return
  offlineCopyNotice.value = ''
  try { await navigator.clipboard.writeText(command.value); offlineCopyNotice.value = l('copied') }
  catch { offlineCopyNotice.value = l('copyFailed') }
}
function downloadInput() {
  if (!canInput.value || !plan.value) return
  try {
    const text = installerInput(plan.value, reuseIdentity.value ? '' : material.value!.token)
    const url = URL.createObjectURL(new Blob([text], { type: 'application/json' })), link = document.createElement('a')
    link.href = url; link.download = 'node-setup.input'; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000)
    inputNotice.value = l('downloaded'); reveal.value = false
  } catch { inputNotice.value = l('inputUnavailable') }
}
function clearSecret() { material.value = undefined; reveal.value = false; pendingCredential = undefined; credentialUnknown.value = false }

onMounted(() => {
  if (nodeId.value) load()
  else {
    void a.scope.run(signal => services.read.nodes({ limit: 200 }, signal)).then(page => {
      if (a.scope.signal.aborted || creation.name !== 'node-01' || locked.value) return
      const names = new Set(page.items.map(n => n.name.trim().toLowerCase()))
      let number = 1
      while (names.has(`node-${String(number).padStart(2, '0')}`)) number++
      creation.name = `node-${String(number).padStart(2, '0')}`
    }).catch(() => { /* fallback default name */ })
  }
  timer = setInterval(() => {
    now.value = Date.now()
    if (material.value && Date.parse(material.value.expires_at) <= now.value) {
      material.value = undefined
      reveal.value = false
    }
  }, 1000)
})
a.scope.signal.addEventListener('abort', clearSecret, { once: true })
onBeforeUnmount(() => { clearInterval(timer); clearSecret() })
</script>

<template>
  <div class="setup" :class="nodeId ? 'setup-detail' : 'setup-create'">
    <PageHeader :title="nodeId ? node?.name || l('setup') : l('add')">
      <template #actions><RouterLink :to="pageLocation('nodes')">← {{ l('back') }}</RouterLink></template>
    </PageHeader>

    <div class="form-content">
      <section v-if="nodeId && currentReady && !editChoices && status?.candidate" class="panel ready-hero">
        <div class="ready-head">
          <div>
            <NTag type="success" size="small">{{ l('states.ready') }}</NTag>
            <h2>{{ l('readyTitle') }}</h2>
            <p class="muted">{{ l('readyHelp') }}</p>
          </div>
          <div class="ready-ctas">
            <RouterLink v-if="!locked && livePageAvailable(a.context, 'route-new')" class="primary-link" :to="pageLocation('route-new')">{{ l('openRoute') }}</RouterLink>
            <button type="button" :disabled="locked" @click="editChoices = true">{{ l('reconfigure') }}</button>
          </div>
        </div>
        <dl class="ready-facts">
          <div><dt>{{ l('readyEndpoint') }}</dt><dd>{{ status.candidate.endpoint.host }}:{{ status.candidate.endpoint.port || l('selectedFromPool') }}</dd></div>
          <div><dt>{{ l('readySni') }}</dt><dd>{{ status.candidate.endpoint.server_name }}</dd></div>
          <div><dt>{{ l('readyValidUntil') }}</dt><dd>{{ date(status.prepared?.preparation.observation?.expires_at) }}</dd></div>
        </dl>
      </section>

      <section v-if="!nodeId || !currentReady || editChoices" class="panel setup-progress" :aria-label="l('progress')">
        <SetupProgress :label="l('progress')" :steps="steps.map(item => l(`steps.${item}`))" :current="step" :complete="currentReady" />
        <div class="progress-status">
          <div aria-live="polite">
            <NTag v-if="status" :type="currentReady ? 'success' : ['failed', 'stale'].includes(status.state) ? 'warning' : 'default'" size="small">
              {{ status.state === 'ready' && !currentReady ? l('observationExpired') : l(`states.${status.state}`) }}
            </NTag>
            <p>{{ l(`actions.${nextAction}`) }}</p>
          </div>
          <div v-if="nodeId" class="actions">
            <NButton :disabled="locked" @click="load">{{ l('refresh') }}</NButton>
            <NButton v-if="a.busy.value" @click="a.cancel">{{ l('stop') }}</NButton>
          </div>
        </div>
      </section>

      <LiveFeedback :busy="a.busy.value" :error="a.error.value" :unknown="planMutation.unknown.value" @replay="planMutation.replay" />
      <LiveFeedback v-if="applyMutation.unknown.value" :unknown="true" :busy="a.busy.value" @replay="applyMutation.replay" />
      <NAlert v-if="notice" class="setup-notice" type="info" role="status">{{ notice }}</NAlert>
      <NAlert v-if="credentialUnknown" class="setup-notice" type="warning" role="alert">
        {{ l('credentialUnknown') }}
        <div class="actions"><NButton :disabled="a.busy.value" @click="credential(pendingCredential?.kind || 'create', true)">{{ l('replayCredential') }}</NButton></div>
      </NAlert>

      <form v-if="!nodeId" class="panel" @submit.prevent="create">
        <h2>{{ l('basics') }}</h2>
        <div class="field-grid">
          <SetupInput v-for="item in creationFields" :key="item.field" :id="`create-${item.field}`" v-model:value="creation[item.field]"
            :label="l(item.label)" :help="l(`hints.${item.field}`)" :placeholder="item.example"
            :error="fieldError(creationErrorKey(item.field))" :show-error="creationTried" :disabled="locked" required />
        </div>
        <details id="create-advanced" class="setup-details" :open="creationAdvanced" @toggle="creationAdvanced = ($event.target as HTMLDetailsElement).open">
          <summary>{{ l('advanced') }}<span v-if="customControl" class="help"> · {{ creation.control || l('customControl') }}</span></summary>
          <NCheckbox id="custom-control" v-model:checked="customControl" :disabled="locked">{{ l('customControl') }}</NCheckbox>
          <SetupInput v-if="customControl" id="create-control" v-model:value="creation.control" :label="l('controlAddress')"
            :help="l('hints.control')" placeholder="node.example.com" :disabled="locked"
            :error="fieldError(creationErrorKey('control'))" :show-error="creationTried" required />
        </details>
        <div class="actions">
          <NButton type="primary" attr-type="submit" :loading="a.busy.value" :disabled="locked">{{ l('create') }}</NButton>
        </div>
      </form>

      <NAlert v-else-if="node && !core && !a.busy.value" class="setup-notice" type="warning">
        {{ node.mode !== 'direct' ? l('directOnly') : l('coreUnavailable') }}
      </NAlert>

      <template v-else-if="node && core">
        <NAlert v-if="status?.issue" class="setup-notice" type="warning" role="alert">
          {{ status.issue.code === 'SETUP_PLAN_STALE' ? l('stale') : status.issue.code }}
        </NAlert>
        <NAlert v-if="a.error.value?.problem.code === 'LOCAL_POLICY_DENIED'" class="setup-notice" type="warning">
          {{ l('canaryDenied') }}
        </NAlert>

        <form v-if="step === 1 || editChoices" class="panel" @submit.prevent="generate">
          <h2>{{ l('steps.configure') }}</h2>
          <p class="muted">{{ l('fixed') }}</p>
          <div class="field-grid">
            <div class="field">
              <div class="field-label"><span id="setup-platform-label">{{ l('system') }}</span><HelpTip :text="l('openrcPorts')" /></div>
              <NSelect v-model:value="install.system" :options="platforms" :disabled="locked" aria-labelledby="setup-platform-label" />
            </div>
            <SetupInput id="plan-advertised" v-model:value="form.advertised" :label="l('advertised')"
              :help="l('hints.advertised')" placeholder="203.0.113.10" :disabled="locked"
              :error="fieldError(checkedChoices.errors.advertised)" :show-error="choicesTried" required />
          </div>
          <p v-if="!form.advertised && !choicesTried" class="help">{{ l('enterIPv4') }}</p>
          <p id="setup-summary" class="help" aria-live="polite">
            {{ advancedInvalid ? l('checkNetwork') : setupSummary }}
          </p>
          <details id="plan-advanced" class="setup-details" :open="advanced" @toggle="advanced = ($event.target as HTMLDetailsElement).open">
            <summary>{{ l('advanced') }}</summary>
            <div class="field-grid">
              <div v-for="item in addressFields" :key="item.field">
                <SetupInput :id="`plan-${item.field}`" v-model:value="form[item.field]" :label="l(item.field)"
                  :help="l(`hints.${item.field}`)" :placeholder="item.example" :disabled="locked"
                  :error="fieldError(checkedChoices.errors[item.field])" :show-error="choicesTried" required
                  :multiline="item.field !== 'destination'" />
                <template v-if="item.field === 'names'">
                  <NButton v-if="!managedName" id="resolve-reality" type="primary" text class="field-action" :loading="resolving"
                    :disabled="locked || resolving || !!checkedChoices.errors.names" @click="resolveReality">{{ l('resolve') }}</NButton>
                  <NButton v-if="managedTarget && (!managedName || form.destination !== managedTarget.destination)" id="restore-target"
                    type="primary" text class="field-action" :disabled="locked" @click="restoreTarget">{{ l('restoreTarget') }}</NButton>
                  <p v-if="resolveFailed" role="alert" class="field-error">{{ l('resolveFailed') }}</p>
                </template>
                <NButton v-if="item.field === 'bootstrap' && !defaultDNSActive" type="primary" text
                  class="field-action" :disabled="locked" @click="Object.assign(form, defaultDNS)">{{ l('restoreDNS') }}</NButton>
              </div>
              <div v-if="canaries.length" class="field wide">
                <div class="field-label"><span id="probe-label">{{ l('probe') }}</span><HelpTip :text="l('hints.canary')" /></div>
                <NSelect v-model:value="selectedProbe" :options="probeOptions" :disabled="locked || canaries.length === 1" aria-labelledby="probe-label" />
                <p v-if="checkedChoices.errors.canary" class="field-error" role="alert">{{ fieldError(checkedChoices.errors.canary) }}</p>
              </div>
              <template v-else>
                <SetupInput v-for="item in canaryFields" :key="item.field" :id="`plan-${item.field}`" v-model:value="form[item.field]"
                  :label="l(item.field)" :help="l(`hints.${item.field}`)" :placeholder="item.example"
                  :error="fieldError(checkedChoices.errors[item.field])" :show-error="choicesTried" :disabled="locked"
                  :numeric="item.field === 'canaryPort'" required />
              </template>
              <div class="wide port-mode-box">
                <div class="tabs-bar" role="group">
                  <button type="button" :class="{ active: portMode === 'auto' }" :disabled="locked" @click="setPortMode('auto')">{{ l('portModeAuto') }}</button>
                  <button type="button" :class="{ active: portMode === 'custom' }" :disabled="locked" @click="setPortMode('custom')">{{ l('portModeCustom') }}</button>
                </div>
              </div>
              <SetupInput id="plan-listen" v-model:value="form.listen" :label="l('listen')" :help="l('hints.listen')"
                :disabled="locked" :error="fieldError(checkedChoices.errors.listen)" :show-error="choicesTried" required />
              <template v-if="portMode === 'custom'">
                <SetupInput v-for="key in customPortFields" :key="key" :id="`plan-${key}`" v-model:value="form[key]"
                  :label="l(key)" :help="l(`hints.${key}`)" numeric :disabled="locked"
                  :error="fieldError(checkedChoices.errors[key])" :show-error="choicesTried" required />
              </template>
            </div>
          </details>
          <details id="plan-relay" class="setup-details" :open="relayOpen" @toggle="toggleRelay">
            <summary>{{ l('relay') }}<span v-if="form.next.length" class="help"> · {{ nextNames(form.next) }}</span></summary>
            <p class="help">{{ l('relayHelp') }}</p>
            <p v-if="status?.candidate" class="help">{{ l('relayRedeploy') }}</p>
            <div class="field-label"><span id="setup-next-label">{{ l('nextNodes') }}</span><HelpTip :text="l('hints.nextNodes')" /></div>
            <NSelect v-if="nextLoading || nextOptions.length || form.next.length" v-model:value="form.next" :options="nextOptions"
              :loading="nextLoading" :disabled="locked || nextLoading" :placeholder="l('relayPlaceholder')"
              multiple filterable clearable aria-labelledby="setup-next-label" :status="checkedChoices.errors.next ? 'error' : undefined" />
            <p v-else-if="knownNodes && !knownNodes.next_cursor" class="help">{{ l('relayEmpty') }}</p>
            <p v-if="checkedChoices.errors.next" class="field-error" role="alert">{{ fieldError(checkedChoices.errors.next) }}</p>
            <p v-if="nextFailed" class="field-error" role="alert">{{ l('relayFailed') }}</p>
            <NButton v-if="!nextLoading" class="field-action" text type="primary" :disabled="locked" @click="loadNext">
              {{ knownNodes?.next_cursor ? l('loadNext') : l('refreshNext') }}
            </NButton>
          </details>
          <div class="approval">
            <NCheckbox :checked="choicesApproved" :disabled="locked || resolving" @update:checked="approveChoices">{{ l('approveChoices', { revision: node.revision }) }}</NCheckbox>
            <p v-if="choicesTried && !choices" class="field-error" role="alert">{{ l('checkNetwork') }}</p>
            <div class="actions">
              <NButton type="primary" attr-type="submit" :loading="a.busy.value" :disabled="locked || !choicesApproved || !choices">{{ l('generate') }}</NButton>
              <NButton v-if="step !== 1" :disabled="locked" @click="editChoices = false">{{ l('closeChoices') }}</NButton>
            </div>
          </div>
        </form>

        <section v-if="step === 2" class="panel">
          <h2>{{ l('onlineTitle') }}</h2>
          <p class="muted">{{ l('onlineHelp') }}</p>
          <ol class="checklist">
            <li>{{ l('stepChecklist1') }}</li>
            <li>{{ l('stepChecklist2') }}</li>
            <li>{{ l('stepChecklist3') }}</li>
          </ol>
          <NAlert v-if="!secureConsole" class="setup-notice" type="warning">{{ l('onlineHTTPS') }}</NAlert>
          <template v-if="activePlan && planMatchesForm && secureConsole">
            <SetupInput id="online-api" v-model:value="onlineAPI" :label="l('onlineEndpoint')" :help="l('hints.onlineEndpoint')"
              :error="fieldError(onlineError)" :show-error="onlineTried" placeholder="192.0.2.10:443" :disabled="locked" required />
            <div class="approval">
              <NCheckbox :checked="approvedOnline" :disabled="locked" @update:checked="approveOnline">{{ l('onlineApprove') }}</NCheckbox>
            </div>
          </template>
          <p v-else-if="!activePlan || !planMatchesForm">{{ l('resumePlan') }}</p>
          <NAlert v-if="a.error.value?.problem.code === 'INSTALL_PLAN_OR_TOKEN_STALE'" class="setup-notice" type="warning">
            {{ l('onlineStale') }}
          </NAlert>
          <div class="actions">
            <NButton v-if="activePlan && planMatchesForm && secureConsole" type="primary" :disabled="locked || !canInstall" @click="copyOnline">{{ l('onlineCopy') }}</NButton>
            <NButton :type="activePlan && planMatchesForm && secureConsole ? 'default' : 'primary'" :disabled="locked" @click="waitForReport">{{ l('waitOnline') }}</NButton>
            <NButton v-if="!editChoices" :disabled="locked" @click="editChoices = true">{{ l('editChoices') }}</NButton>
          </div>
          <p v-if="onlineNotice" role="status">{{ onlineNotice }}</p>
          <div v-if="manualOnline" class="approval">
            <div class="field-label"><label for="online-command">{{ l('onlineManual') }}</label></div>
            <NInput :value="manualOnline.line" type="textarea" readonly class="command" :autosize="{ minRows: 3, maxRows: 8 }"
              :input-props="{ id: 'online-command', spellcheck: false, autocomplete: 'off' }" @focus="($event.target as HTMLTextAreaElement).select()" />
            <p>{{ l('commandExpiry', { time: time(manualOnline.expires) }) }}</p>
          </div>
        </section>

        <details v-if="step === 2" class="panel compact-panel">
          <summary>{{ l('install') }}</summary>
          <p class="muted">{{ l('packageHelp') }}</p>
          <div class="field-grid">
            <div v-for="item in offlineFields" :key="item.field">
              <SetupInput :id="`offline-${item.field}`" v-model:value="install[item.field]"
                :label="l(item.field)" :help="l(`hints.${item.field}`)" :placeholder="item.example" :disabled="locked"
                :error="fieldError(offlineErrors[item.field])" :show-error="offlineTried" required />
              <NButton v-if="item.field === 'caFingerprint' && material?.ca_fingerprint && install.caFingerprint !== material.ca_fingerprint"
                type="primary" text class="field-action" :disabled="locked" @click="install.caFingerprint = material.ca_fingerprint">
                {{ l('fillFingerprint') }}
              </NButton>
            </div>
          </div>
          <p v-if="material" class="muted">{{ l('serverFingerprint') }} <code>{{ material.ca_fingerprint }}</code></p>
          <details class="setup-details" :open="extraProtections" @toggle="extraProtections = ($event.target as HTMLDetailsElement).open">
            <summary>{{ l('extraProtections') }}</summary>
            <div class="field-grid">
              <SetupInput v-for="item in protectionFields" :key="item.field" :id="`offline-${item.field}`" v-model:value="protection[item.field]"
                :label="l(item.label)" :help="l(`hints.${item.label}`)" :placeholder="item.example" :disabled="locked" multiline
                :error="fieldError(offlineErrors[item.label])" :show-error="offlineTried" />
            </div>
          </details>
          <div class="approval">
            <NCheckbox :checked="trustApproved" :disabled="locked" @update:checked="approveOffline">{{ l('approveTrust') }}</NCheckbox>
            <p v-if="offlineTried && !command" class="field-error" role="alert">{{ l('offlineInvalid') }}</p>
            <template v-if="trustApproved && command">
              <div class="field-label"><label for="offline-command">{{ l('command') }}</label></div>
              <NInput :value="command" type="textarea" readonly class="command" :autosize="{ minRows: 3, maxRows: 8 }"
                :input-props="{ id: 'offline-command', spellcheck: false, autocomplete: 'off' }" />
              <div class="actions"><NButton :disabled="locked" @click="copyCommand">{{ l('copyCommand') }}</NButton></div>
              <p v-if="offlineCopyNotice" role="status">{{ offlineCopyNotice }}</p>
            </template>
          </div>
          <div class="approval">
            <h3>{{ l('inputTitle') }}</h3>
            <p class="muted">{{ l('secretHelp') }}</p>
            <p v-if="!activePlan || !planMatchesForm">{{ l('planRequired') }}</p>
            <NCheckbox v-model:checked="reuseIdentity" :disabled="locked">{{ l('reuseIdentity') }}</NCheckbox>
            <p v-if="!tokenUsable && !reuseIdentity">{{ l('tokenMissing') }}</p>
            <div v-if="tokenUsable && !reuseIdentity" class="actions">
              <NButton :disabled="locked" @click="reveal = !reveal">{{ reveal ? l('hideToken') : l('showToken') }}</NButton>
            </div>
            <SetupInput v-if="reveal && material && !reuseIdentity" id="offline-token" :value="material.token" :label="l('oneTimeToken')" readonly mono />
            <div class="approval">
              <NCheckbox v-model:checked="inputApproved" :disabled="locked">{{ l('approveInput') }}</NCheckbox>
              <div class="actions"><NButton type="primary" :disabled="locked || !canInput" @click="downloadInput">{{ l('downloadInput') }}</NButton></div>
              <p v-if="inputNotice" role="status">{{ inputNotice }}</p>
            </div>
          </div>
        </details>

        <section v-if="status?.candidate && (!currentReady || status.state === 'reported')" class="panel">
          <h2>{{ l('reportReview') }}</h2>
          <p v-if="status.state === 'reported'" class="muted">{{ l('reportHelp') }}</p>
          <dl class="field-grid report">
            <div><dt>{{ l('publicEndpoint') }}</dt><dd>{{ status.candidate.endpoint.host }}:{{ status.candidate.endpoint.port || l('selectedFromPool') }}</dd></div>
            <div><dt>{{ l('names') }}</dt><dd>{{ status.candidate.endpoint.server_name }}</dd></div>
            <div><dt>{{ l('bootstrap') }}</dt><dd>{{ status.candidate.dns.bootstrap.join(', ') }}</dd></div>
            <div><dt>{{ l('resolvers') }}</dt><dd>{{ status.candidate.dns.resolvers.join(', ') }}</dd></div>
            <div v-if="status.prepared?.allowed_next_nodes"><dt>{{ l('nextNodes') }}</dt><dd>{{ nextNames(status.prepared.allowed_next_nodes) || '—' }}</dd></div>
          </dl>
          <details class="setup-details">
            <summary>{{ l('reportDetails') }}</summary>
            <p v-if="status.plan" class="pin">{{ l('planPin') }} · {{ status.plan.id }} · r{{ status.plan.revision }} · {{ status.plan.digest }}</p>
            <p v-if="status.report" class="pin">{{ l('reportPin') }} · {{ status.report.id }} · r{{ status.report.revision }} · {{ status.report.digest }}</p>
            <p class="pin">DNS · {{ status.candidate.dns.pin.id }} · r{{ status.candidate.dns.pin.revision }} · {{ status.candidate.dns.pin.digest }}</p>
            <div v-for="socket in status.candidate.sockets" :key="socket.pin.id">
              <p>{{ l('listen') }} · {{ socket.spec.address }} · {{ l('requested') }} {{ socket.spec.requested_port }} · {{ socket.pool_first }}–{{ socket.pool_last }}</p>
              <p>{{ l('destination') }} · {{ socket.spec.reality_destination }} · {{ socket.spec.server_names.join(', ') }}</p>
              <p class="pin">{{ l('socketPin') }} · {{ socket.pin.id }} · r{{ socket.pin.revision }} · {{ socket.pin.digest }}</p>
            </div>
            <p class="pin">{{ l('publicKey') }} · {{ status.candidate.endpoint.reality_public_key }}<br>REALITY short ID · {{ status.candidate.endpoint.short_id }}</p>
          </details>
          <div v-if="status.state === 'reported'" class="approval">
            <NCheckbox v-model:checked="reportApproved" :disabled="locked">{{ l('approveReport') }}</NCheckbox>
            <div class="actions"><NButton type="primary" :disabled="locked || !canApply" @click="apply">{{ l('apply') }}</NButton></div>
          </div>
          <div v-else class="actions">
            <NButton v-if="canObserve && !currentReady" type="primary" :disabled="locked" @click="observe">{{ l('observe') }}</NButton>
            <NButton v-if="!editChoices" :disabled="locked" @click="editChoices = true">{{ l('editChoices') }}</NButton>
          </div>
        </section>

        <details v-if="plan || node || enrollment" class="panel advanced-box">
          <summary>{{ l('showDiagnostics') }}</summary>
          <div class="diag-stack">
            <div v-if="plan && status?.plan && samePin(plan.plan, status.plan)" class="diag-block">
              <h3>{{ l('approvedPlan') }}</h3>
              <p class="pin">{{ l('planPin') }} · {{ plan.plan.id }} · r{{ plan.plan.revision }} · {{ plan.plan.digest }}</p>
              <p>{{ l('expires') }} {{ date(plan.expires_at) }}</p>
              <p>{{ l('listen') }} · {{ plan.choices.listen_address }} / {{ l('advertised') }} · {{ plan.choices.advertise_host }}</p>
              <p>{{ l('requested') }} · {{ plan.choices.requested_port }} / {{ plan.choices.pool_first }}–{{ plan.choices.pool_last }}</p>
              <p>{{ l('destination') }} · {{ plan.choices.reality_destination }} / {{ l('names') }} · {{ plan.choices.server_names.join(', ') }}</p>
              <p>{{ l('bootstrap') }} · {{ plan.choices.dns.bootstrap.join(', ') }} / {{ l('resolvers') }} · {{ plan.choices.dns.resolvers.join(', ') }}</p>
              <p>{{ l('canary') }} · {{ endpointLabel(plan.choices.canary.host, plan.choices.canary.port) }}</p>
              <p>{{ l('nextNodes') }} · {{ nextNames(plan.choices.allowed_next_nodes) || '—' }}</p>
            </div>
            <div v-if="node && enrollment" class="diag-block">
              <h3>{{ l('statusDetails') }}</h3>
              <p class="pin">{{ node.id }} · {{ l('revision') }} r{{ node.revision }} · {{ t(`status.${node.control}`) }}</p>
              <p>{{ l('enrollment') }} · {{ l(`enrollmentStates.${enrollment.state}`) }}</p>
              <p v-if="enrollment.expires_at && enrollment.state === 'pending'">{{ l('expires') }} {{ date(enrollment.expires_at) }}</p>
            </div>
            <div class="diag-block">
              <h3>{{ l('reissue') }}</h3>
              <p class="muted">{{ l('reissueWarning') }}</p>
              <NButton :disabled="locked" @click="credential('issue')">{{ l('confirmReissue') }}</NButton>
            </div>
          </div>
        </details>
      </template>
    </div>

    <template v-if="nodeId">
      <LiveNodeResources :key="nodeId + '-resources'" :node-id="nodeId" />
      <LiveNodeMetadata :key="nodeId" :node-id="nodeId" />
      <NodeRemoval v-if="node" :node="node" :disabled="locked" />
    </template>
  </div>
</template>

<style scoped>
.setup { min-width: 0; margin: 0 auto; }
.setup-create { max-width: 880px; }
.setup-detail { max-width: 1080px; }
.panel { min-width: 0; }
.ready-hero { background: linear-gradient(108deg, #f3faf5 0%, #ffffff 70%); border-color: #bfe4c8; }
.ready-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; }
.ready-head h2 { margin: 8px 0 4px; }
.ready-head p { margin: 0; }
.ready-ctas { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
.ready-facts { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; margin-top: 16px; padding-top: 14px; border-top: 1px solid #d4ecda; }
.ready-facts dd { margin: 4px 0 0; font-weight: 600; overflow-wrap: anywhere; }
.setup-progress { padding: 20px 24px; }
.progress-status { border-top: 1px solid var(--color-border); padding-top: 14px; margin-top: 16px; display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.progress-status p { margin: 0; }
.progress-status .n-tag { margin-bottom: 6px; }
.progress-status .actions, .compact-panel > summary + p { margin-top: 0; }
.setup-notice { margin: 0 0 16px; }
.checklist { display: grid; gap: 6px; padding: 12px 16px 12px 32px; margin: 0 0 18px; border-radius: var(--radius-md); background: var(--color-surface-subtle); border: 1px solid var(--color-border); font-size: 14px; }
.field-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.field-label { display: flex; gap: 6px; align-items: center; margin-bottom: 6px; }
.field-label label { margin: 0; }
.wide { grid-column: 1 / -1; }
.port-mode-box { display: flex; align-items: center; }
.setup-details, .approval { border-top: 1px solid var(--color-border); margin-top: 20px; }
.approval { padding-top: 14px; }
.approval .field-label, .approval :deep(.setup-field) { margin-top: 12px; }
.compact-panel { padding-top: 10px; padding-bottom: 10px; }
.setup-details summary, .compact-panel summary { font-weight: 600; }
.compact-panel[open] { padding-bottom: 20px; }
.command :deep(textarea), .pin, code { font-family: ui-monospace, monospace; overflow-wrap: anywhere; }
.field-action { margin: 8px 14px 0 0; }
#create-advanced :deep(.setup-field) { margin-top: 10px; }
.help { color: var(--color-muted); overflow-wrap: anywhere; }
.help, .field-error { font-size: .875rem; }
.panel .field-error { color: #a1372d; }
.report { margin-top: 16px; }
.report dd { overflow-wrap: anywhere; }
.diag-stack { display: grid; gap: 16px; margin-top: 12px; }
.diag-block { padding-top: 12px; border-top: 1px solid var(--color-border); }
.diag-block h3 { margin: 0 0 8px; font-size: 15px; }
@media (max-width: 740px) {
  .field-grid, .ready-facts { grid-template-columns: minmax(0, 1fr); }
}
</style>
