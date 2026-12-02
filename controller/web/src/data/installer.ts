import type { SetupPlanWire } from './quick-setup'
import { decodeSetupPlan } from './quick-setup'
import { argument } from './errors'
export interface InstallerOptions {
  system: 'systemd' | 'openrc'; controller: string; trustKey: string; trustHash: string; installerHash: string
  caFile: string; caFingerprint: string; apiEndpoint: string; inputFile: string
  protectEndpoints: string[]; protectNetworks: string[]; protectInterfaces: string[]
}
const ipv4 = (v: string) => /^(?:0|[1-9]\d{0,2})(?:\.(?:0|[1-9]\d{0,2})){3}$/.test(v) && v.split('.').every(n => +n <= 255)
const endpoint = (v: string) => { const parts = v.split(':'); return parts.length === 2 && ipv4(parts[0]!) && !(+parts[0]!.split('.')[0]! >= 224 && +parts[0]!.split('.')[0]! <= 239) && /^[1-9]\d{0,4}$/.test(parts[1]!) && +parts[1]! <= 65535 }
const network = (v: string) => {
  const [ip,bits,extra] = v.split('/')
  if (extra !== undefined || !ipv4(ip!) || !/^(?:[0-9]|[12][0-9]|3[0-2])$/.test(bits!)) return false
  const address = ip!.split('.').reduce((n,part) => n * 256 + Number(part),0)
  return address % 2 ** (32 - Number(bits)) === 0
}
// Alpine/OpenRC does not grant low-port capability. Ubuntu retains its existing
// CAP_NET_BIND_SERVICE support; this gate does not alter the server's plan wire.
export function installerPlatformSupported(system: InstallerOptions['system'], choices: Pick<SetupPlanWire['choices'],'pool_first'>): boolean {
  return Number.isInteger(choices.pool_first) && choices.pool_first >= 1 && choices.pool_first <= 65535 && (system === 'systemd' || system === 'openrc' && choices.pool_first >= 1024)
}
const quote = (v: string) => `'${v.replace(/'/g,"'\\''")}'`
export function installerCommand(o: InstallerOptions): string {
  let url: URL
  try { url = new URL(o.controller) } catch { return argument() }
  if (!['systemd','openrc'].includes(o.system) || url.protocol !== 'https:' || url.username || url.password || url.search || url.hash || url.pathname !== '/' || !/^[a-f0-9]{64}$/.test(o.trustHash) || !/^[a-f0-9]{64}$/.test(o.caFingerprint) || !/^[a-f0-9]{64}$/.test(o.installerHash) || !endpoint(o.apiEndpoint)) return argument()
  for (const p of [o.trustKey,o.caFile,o.inputFile]) if (!p.startsWith('/') || p.length > 1024 || /[\x00-\x1f\x7f]/.test(p)) return argument()
  if (o.protectEndpoints.length + o.protectNetworks.length + o.protectInterfaces.length > 64 || !o.protectEndpoints.every(endpoint) || !o.protectNetworks.every(network) || !o.protectInterfaces.every(v => /^[a-zA-Z0-9_.:-]{1,15}$/.test(v))) return argument()
  const args = ['sh','./install.sh','--trust-key',o.trustKey,'--trust-key-sha256',o.trustHash,'--installer-sha256',o.installerHash,'--controller',o.controller,'--ca-file',o.caFile,'--ca-fingerprint',o.caFingerprint,'--api-endpoint',o.apiEndpoint]
  for (const [flag,values] of [['--protect-endpoint',o.protectEndpoints],['--protect-network',o.protectNetworks],['--protect-interface',o.protectInterfaces]] as const) for (const v of values) args.push(flag,v)
  args.push('--input-stdin')
  return `${o.system === 'systemd' ? 'sudo ' : ''}${args.map(quote).join(' ')} < ${quote(o.inputFile)}`
}
// Action-only serialization. Never a mutation intent, route, draft or download URL.
export function installerInput(plan: SetupPlanWire, token: string): string {
  if (token !== '' && !/^[A-Za-z0-9_-]{43}$/.test(token) || Date.parse(plan.expires_at) <= Date.now()) return argument()
  const result = JSON.stringify({ contract: 'meshstrata.setup.v1', plan: decodeSetupPlan(plan), enrollment_token: token })
  if (new TextEncoder().encode(result).length > 256 * 1024) return argument()
  return result
}
export function splitEntries(value: string) { return value.trim() ? value.trim().split(/[\s,]+/) : [] }
