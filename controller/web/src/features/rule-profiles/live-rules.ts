// Each template is a complete, editable profile. Only the Geo template needs
// the client's external GeoSite / GeoIP databases.
const suffixes = (values: string, target: string) => values.trim().split(/\s+/).map(domain => `DOMAIN-SUFFIX,${domain},${target}`)
const local = [
  ...suffixes('lan local localhost', 'DIRECT'),
  ...['127.0.0.0/8', '10.0.0.0/8', '100.64.0.0/10', '172.16.0.0/12', '192.168.0.0/16', '169.254.0.0/16', '224.0.0.0/4']
    .map(net => `IP-CIDR,${net},DIRECT,no-resolve`),
  ...['::1/128', 'fc00::/7', 'fe80::/10'].map(net => `IP-CIDR6,${net},DIRECT,no-resolve`),
]
const common = [
  ...local,
  ...suffixes('googleapis.cn apps.apple.com itunes.apple.com blobstore.apple.com', 'PROXY'),
  ...suffixes('doubleclick.net adsage.com mmstat.com', 'REJECT'),
  ...suffixes(`google.com googleapis.com googlevideo.com gstatic.com youtube.com youtu.be ytimg.com
    github.com githubusercontent.com openai.com chatgpt.com anthropic.com reddit.com wikipedia.org
    telegram.org x.com twitter.com facebook.com instagram.com netflix.com discord.com`, 'PROXY'),
  ...suffixes(`cn apple.com icloud.com mzstatic.com cdn-apple.com baidu.com bdstatic.com alibaba.com
    alicdn.com alipay.com taobao.com tmall.com jd.com 360buyimg.com qq.com weixin.com wechat.com
    gtimg.com qcloud.com myqcloud.com bilibili.com hdslb.com bilivideo.com weibo.com douyin.com
    bytedance.com xiaomi.com mi.com huawei.com 163.com 126.com netease.com meituan.com pinduoduo.com
    kuaishou.com iqiyi.com youku.com zhihu.com zhimg.com douban.com doubanio.com sina.com csdn.net
    gitee.com cnblogs.com ctrip.com amap.com microsoft.com office.com windowsupdate.com`, 'DIRECT'),
]
export const templates = {
  split: [...common, 'MATCH,PROXY'].join('\n'),
  geo: [...common, 'GEOSITE,cn,DIRECT', 'GEOIP,CN,DIRECT', 'MATCH,PROXY'].join('\n'),
  selected: [...local, 'DOMAIN-SUFFIX,google.com,PROXY', 'DOMAIN-SUFFIX,youtube.com,PROXY', 'MATCH,DIRECT'].join('\n'),
  all: 'MATCH,PROXY',
}
export const actions = ['PROXY', 'DIRECT', 'REJECT'] as const
export type Action = typeof actions[number]
export const examples = {
  'DOMAIN-SUFFIX': 'example.com', DOMAIN: 'www.example.com', 'DOMAIN-KEYWORD': 'example',
  'IP-CIDR': '192.168.0.0/16', GEOIP: 'CN', GEOSITE: 'cn', 'DST-PORT': '443',
}
const match = /^(\s*(?:-\s+)?["']?MATCH\s*,\s*)([^,\s"'#]+)(["']?\s*(?:#.*)?)$/
const setRule = /^\s*(?:-\s+)?["']?RULE-SET\s*,\s*([^,\s]+)\s*,/
const supportedRuleTypes = new Set([
  'DOMAIN', 'DOMAIN-SUFFIX', 'DOMAIN-KEYWORD',
  'IP-CIDR', 'IP-CIDR6', 'GEOIP', 'GEOSITE',
  'DST-PORT', 'SRC-PORT', 'NETWORK', 'RULE-SET', 'MATCH',
])

export function fallbackOf(source: string) {
  const lines = source.split(/\r?\n/).filter(line => match.test(line))
  if (lines.length !== 1) return ''
  const target = match.exec(lines[0]!)![2]!
  return target === 'All-Proxies' ? 'PROXY' : target
}

export function withFallback(source: string, target: Action) {
  if (!fallbackOf(source)) return source
  return source.split(/\r?\n/).map(line => line.replace(match, '$1' + target + '$3')).join('\n')
}

export function insertRules(source: string, rules: string[]) {
  const lines = source.split(/\r?\n/)
  const at = lines.findIndex(line => !/^\s*(?:#.*|rules:\s*(?:#.*)?)$/.test(line))
  const prefix = at < 0 ? (/^rules:/m.test(source) ? '  - ' : '') : lines[at]!.match(/^(\s*-\s+)/)?.[1] ?? ''
  lines.splice(at < 0 ? lines.length : at, 0, ...rules.map(rule => prefix + rule))
  return lines.join('\n')
}

export function referencedSets(source: string) {
  return new Set(source.split(/\r?\n/).flatMap(line => {
    const id = line.match(setRule)?.[1]
    return id ? [id] : []
  }))
}

export function removeSetRules(source: string, id: string) {
  return source.split(/\r?\n/).filter(line => line.match(setRule)?.[1] !== id).join('\n')
}

export function validateRuleLines(source: string): { line: number; reason: string; detail?: string }[] {
  const problems: { line: number; reason: string; detail?: string }[] = []
  let matchCount = 0
  const rows = source.split(/\r?\n/)
  rows.forEach((raw, idx) => {
    const trimmed = raw.trim()
    if (!trimmed || trimmed.startsWith('#') || /^rules:\s*(?:#.*)?$/.test(trimmed)) return
    const body = trimmed.replace(/^-\s+/, '').replace(/\s+#.*$/, '').trim().replace(/^(["'])(.*)\1$/, '$2')
    const parts = body.split(',').map(s => s.trim())
    const type = parts[0] ?? ''
    if (!supportedRuleTypes.has(type)) {
      problems.push({ line: idx + 1, reason: 'unsupportedRuleType', detail: type })
      return
    }
    if (type === 'MATCH') {
      matchCount++
      if (parts.length !== 2 || !parts[1]) problems.push({ line: idx + 1, reason: 'malformedRule', detail: body })
      return
    }
    if (parts.length < 3 || !parts[1] || !parts[2]) {
      problems.push({ line: idx + 1, reason: 'malformedRule', detail: body })
    }
  })
  if (matchCount !== 1 && rows.some(l => l.trim() && !l.trim().startsWith('#'))) {
    problems.push({ line: rows.length, reason: 'matchRuleCount' })
  }
  return problems
}

// On full-config paste, only keep scalar rules. Never copy proxy credentials,
// management endpoints or resolver settings into a rule profile.
export function importedRules(text: string) {
  const lines = text.split(/\r?\n/)
  const header = lines.findIndex(line => /^rules:\s*(?:#.*)?$/.test(line))
  if (header < 0) return /^(?:proxies|proxy-providers|proxy-groups|secret|mixed-port|dns):/m.test(text) ? '' : undefined
  const rules: string[] = []
  for (const line of lines.slice(header + 1)) {
    if (/^\s*(?:#.*)?$/.test(line)) continue
    if (!/^\s*-\s+/.test(line)) break
    const body = line.replace(/^\s*-\s+/, '').replace(/\s+#.*$/, '').trim().replace(/^(["'])(.*)\1$/, '$2')
    if (!/^[A-Z0-9-]+,/.test(body)) return ''
    rules.push(body)
  }
  const target = fallbackOf(rules.join('\n'))
  if (!target || actions.some(a => a === target) || /^(?:Exit-|[a-z][a-z0-9_]*_[0-9a-f]{32}$)/.test(target)) return rules.join('\n')
  return rules.map(rule => {
    const fields = rule.split(',')
    const idx = fields[0] === 'MATCH' ? 1 : 2
    if (fields[idx]?.trim() === target) fields[idx] = 'PROXY'
    return fields.join(',')
  }).join('\n')
}
