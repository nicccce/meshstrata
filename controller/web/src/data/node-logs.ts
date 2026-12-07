import type { ApiClient } from './http'
import * as d from './decoder'
import { argument, invalid } from './errors'
import { resourcePath } from './paths'

const shortText = d.pattern(/^[^\x00-\x1f\x7f]{1,128}$/)
const optionalField = d.optional(d.pattern(/^[A-Za-z0-9_]{0,128}$/))
const record = d.object({
  time: d.timestamp, level: d.enumOf(['DEBUG', 'INFO', 'WARN', 'ERROR']), msg: shortText,
  code: optionalField, error: optionalField, stage: optionalField,
  task: optionalField, node: optionalField, request: optionalField,
})
export type LogRecord = ReturnType<typeof record>
export async function readNodeLogs(api: ApiClient, nodeId: string, lines: number, bytes: number, signal: AbortSignal) {
  if (!Number.isInteger(lines) || lines < 1 || lines > 200 ||
      !Number.isInteger(bytes) || bytes < 1 || bytes > 65536) return argument()
  const decode = d.object({
    contract: d.enumOf(['meshstrata.node.logs.v1']), node_id: d.id,
    records: d.array(record, lines), truncated: d.bool, skipped: d.integer(0),
  })
  return api.request({
    path: resourcePath('nodes', nodeId, 'logs/tail'), method: 'POST', statuses: [200],
    body: { max_lines: lines, max_bytes: bytes }, signal,
    decode(value) {
      const tail = decode(value)
      return tail.node_id === nodeId ? tail : invalid()
    },
  })
}
