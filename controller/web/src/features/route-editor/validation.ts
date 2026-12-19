import { validDialIP } from '../../data/address'
import type { HopWire, PinnedSocketWire } from '../../data/contracts'
import { samePin } from '../../data/task-references'

export function ssPoolIssue(hop: Pick<HopWire['endpoint'], 'protocol'> & { config?: HopWire['node_config'] },
  sockets: readonly PinnedSocketWire[], udp: boolean) {
  if (hop.protocol !== 'ss2022' || !hop.config || !sockets.length) return
  const pin = hop.config
  const matches = sockets.filter(s => s.protocol === 'ss2022' && s.spec.transport === (udp ? 'tcp_udp' : 'tcp'))
  if (!matches.some(s => samePin(s.pin, pin))) return { options: matches }
}

export function socketTransport(protocol: HopWire['endpoint']['protocol'], udp: boolean) {
  if (protocol === 'hysteria2' || protocol === 'tuic') return 'udp'
  return protocol === 'ss2022' && udp ? 'tcp_udp' : 'tcp'
}

export function validName(value: string) {
  return !!value.trim() && new TextEncoder().encode(value).length <= 128 && !/[\x00-\x1f\x7f]/.test(value)
}

function domainName(host: string) {
  return host.length <= 253 && !/^[\d.]+$/.test(host) &&
    host.split('.').every(label => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(label))
}

export function endpointErrors(host: string, dialIP: string, port: number, minPort = 0) {
  const literal = validDialIP(host)
  return {
    host: !literal && !domainName(host),
    dialIP: !validDialIP(dialIP) || (literal && host !== dialIP),
    port: !Number.isInteger(port) || port < minPort || port > 65535,
  }
}

export function protocolFieldErrors(row: {
  protocol: HopWire['endpoint']['protocol']
  publicKey: string
  shortID: string
  sni: string
  cipher: string
}) {
  if (row.protocol === 'vless') {
    return {
      publicKey: !(/^[A-Za-z0-9_-]{42}[AEIMQUYcgkosw048]$/.test(row.publicKey) && !/^A+$/.test(row.publicKey)),
      shortID: !/^(?:[a-f0-9]{2}){1,8}$/.test(row.shortID),
      sni: !domainName(row.sni),
      cipher: false,
    }
  }
  if (row.protocol === 'ss2022') {
    return {
      publicKey: false,
      shortID: false,
      sni: false,
      cipher: !/^2022-blake3-(aes-(128|256)-gcm|chacha20-poly1305)$/.test(row.cipher),
    }
  }
  return {
    publicKey: false,
    shortID: false,
    sni: !(validDialIP(row.sni) || domainName(row.sni)),
    cipher: false,
  }
}

export function validProtocol(row: { protocol: HopWire['endpoint']['protocol']; publicKey: string; shortID: string; sni: string; cipher: string }) {
  return !Object.values(protocolFieldErrors(row)).some(Boolean)
}
