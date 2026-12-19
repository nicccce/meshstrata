import * as d from './decoder'
import { invalid } from './errors'
import type { ApiClient } from './http'

export interface ScriptFields {
  name: string
  language: 'python' | 'shell'
  node_id: string
  sync_quota: boolean
  network: boolean
  interval_minutes: number
  timeout_seconds: number
  enabled: boolean
}
export interface ScriptInput extends ScriptFields {
  source: string
  secret?: string
  expected_revision: number
}
const states = ['queued', 'running', 'success', 'failed', 'timeout', 'cancelled', 'interrupted'] as const
export type ScriptState = typeof states[number]
export interface Job extends ScriptFields {
  id: string
  revision: number
  next_at: number
  has_secret: boolean
  last_state: ScriptState | ''
  last_status: DisplayReport['status']
  last_at: number
}
export interface ScriptRun {
  id: string
  revision: number
  state: ScriptState
  trigger: 'manual' | 'scheduled'
  started_at: number
  finished_at: number
  exit_code: number | null
  stdout: string
  stderr: string
  truncated: boolean
  issue: string
  synced: boolean
}
export interface JobDetail extends Job { source: string; runs: ScriptRun[] }
export interface ScriptList { runtime: 'docker' | 'podman' | ''; network_allowed: boolean; items: Job[] }

const attrs = {
  id: d.pattern(/^script_[0-9a-f]{32}$/), revision: d.revision, name: d.string,
  language: d.enumOf(['python', 'shell']), node_id: d.pattern(/^(?:node_[0-9a-f]{32})?$/),
  sync_quota: d.bool, network: d.bool, interval_minutes: d.integer(1, 10080), timeout_seconds: d.integer(1, 300),
  enabled: d.bool, has_secret: d.bool, next_at: d.integer(0), last_state: d.enumOf(['', ...states]), last_at: d.integer(0),
  last_status: d.enumOf(['', 'ok', 'warning', 'error']),
}
const run = d.object<ScriptRun>({
  id: d.pattern(/^run_[0-9a-f]{32}$/), revision: d.revision, state: d.enumOf(states),
  trigger: d.enumOf(['manual', 'scheduled']), started_at: d.integer(0), finished_at: d.integer(0),
  exit_code: d.nullable(d.integer(-1)), stdout: d.string, stderr: d.string, issue: d.string, truncated: d.bool, synced: d.bool,
})
const list = d.object<ScriptList>({
  runtime: d.enumOf(['docker', 'podman', '']), network_allowed: d.bool, items: d.array(d.object<Job>(attrs), 64),
})
const detail = d.object<JobDetail>({ ...attrs, source: d.string, runs: d.array(run, 20) })
function checked(id: string) {
  return (value: unknown) => {
    const row = detail(value)
    if (row.id !== id || (row.runs[0]?.state ?? '') !== row.last_state) return invalid()
    return row
  }
}
const base = '/api/v1/scripts'
export function scripts(api: ApiClient) {
  return {
    list: (signal: AbortSignal) => api.request({ method: 'GET', path: base, signal, decode: list }),
    read: (id: string, signal: AbortSignal) => api.request({ method: 'GET', path: base + '/' + id, signal, decode: checked(id) }),
    save: (id: string, body: ScriptInput, signal: AbortSignal) => api.request({
      method: 'PUT', path: base + '/' + id, signal, body, decode: checked(id),
    }),
    async command(job: JobDetail, op: 'run' | 'cancel' | 'delete', signal: AbortSignal) {
      const body = { expected_revision: job.revision, last_run_id: job.runs[0]?.id ?? '' }
      const path = base + '/' + job.id
      if (op === 'delete') {
        await api.request({ method: 'DELETE', path, signal, body, response: 'empty' })
        return null
      }
      return api.request({ method: 'POST', path: path + '/' + op, signal, body, decode: checked(job.id) })
    },
  }
}

export interface Metric { label: string; value: string | number; unit: string; percent?: number }
export interface DisplayReport {
  json: string
  status: 'ok' | 'warning' | 'error' | ''
  summary: string
  metrics: Metric[]
  table: { columns: string[]; rows: string[][] } | null
}

function scalar(x: unknown) { return typeof x === 'string' || typeof x === 'boolean' || typeof x === 'number' && Number.isFinite(x) }

// Render data as text only. A complete JSON document may be a custom report,
// a plain object, or an array of rows. Other output stays in the raw log.
export function displayReport(run?: ScriptRun): DisplayReport | undefined {
  if (!run || run.truncated || !run.stdout.trim()) return
  try {
    const doc: unknown = JSON.parse(run.stdout)
    if (!d.record(doc) && !Array.isArray(doc)) return
    const obj = d.record(doc) ? doc : {}
    const metrics: Metric[] = []
    if (Array.isArray(obj.metrics)) {
      for (const m of obj.metrics.slice(0, 12)) {
        if (!d.record(m) || typeof m.label !== 'string' || !scalar(m.value)) continue
        const percent = typeof m.value === 'number' && typeof m.max === 'number' && Number.isFinite(m.max) && m.max > 0
          ? Math.min(100, Math.max(0, m.value / m.max * 100)) : undefined
        metrics.push({ label: m.label, value: typeof m.value === 'number' ? m.value : String(m.value), unit: typeof m.unit === 'string' ? m.unit : '', percent })
      }
    }
    if (!metrics.length) {
      for (const [label, value] of Object.entries(obj)) {
        if (metrics.length >= 12 || !scalar(value) || ['summary', 'status', 'pause_schedule'].includes(label)) continue
        metrics.push({ label, value: typeof value === 'number' ? value : String(value), unit: '' })
      }
    }
    const rows = Array.isArray(doc) ? doc : obj.rows
    let table: DisplayReport['table'] = null
    if (Array.isArray(rows) && rows.length && rows.every(d.record)) {
      const columns = [...new Set(rows.flatMap(row => Object.keys(row)))].slice(0, 8)
      if (columns.length) table = { columns, rows: rows.slice(0, 50).map(row => columns.map(key =>
        Object.hasOwn(row, key) && scalar(row[key]) ? String(row[key]) : '—')) }
    }
    return {
      status: obj.status === 'ok' || obj.status === 'warning' || obj.status === 'error' ? obj.status : '',
      summary: typeof obj.summary === 'string' ? obj.summary : '',
      metrics, table, json: prettyJSON(doc, run.stdout),
    }
  } catch { return }
}

// Limit indentation growth on deeply nested, but otherwise small, documents.
function prettyJSON(doc: unknown, original: string) {
  let level = [doc]
  for (let i = 0; i < 48; i++) {
    level = level.flatMap(value => value && typeof value === 'object' ? Object.values(value) : [])
    if (!level.length) return JSON.stringify(doc, null, 2)
  }
  return original
}

export const examples = {
  python: `import json, os, sys

quota = json.loads(os.getenv("MS_QUOTA") or "{}")
usage = quota.get("usage") or {}
limit = int(quota.get("policy", {}).get("limit_bytes", 0))
used = usage.get("used_bytes")
print("Trigger:", os.environ["MS_TRIGGER"], file=sys.stderr)

if not os.getenv("MS_NODE_ID"):
    print(json.dumps({"summary": "Demo", "metrics": [
        {"label": "Traffic", "value": 425, "max": 500, "unit": "GB"},
        {"label": "Latency", "value": 28, "unit": "ms"}
    ]}))
elif used is None:
    print(json.dumps({"status": "warning", "summary": "No traffic reading available"}))
else:
    pct = round(100 * int(used) / limit, 2)
    incomplete = usage["sample_count"] < usage["expected_samples"]
    warn = usage["status"] in ("warning", "exhausted") or incomplete
    print(json.dumps({"status": "warning" if warn else "ok",
        "summary": "Incomplete samples" if incomplete else "Node traffic", "metrics": [
            {"label": "Usage", "value": pct, "max": 100, "unit": "%"},
            {"label": "Remaining", "value": round(int(usage["remaining_bytes"])/1e9, 3), "unit": "GB"}
        ]}))
`,
  shell: `echo "Trigger: $MS_TRIGGER" >&2
printf '%s\\n' '{"status":"ok","summary":"Demo","rows":[{"service":"API","latency_ms":28},{"service":"DNS","latency_ms":12}]}'
`,
}
