export interface SystemInfo {
  component: 'controller'
  version: string
  commit: string
  build_time: string
  instance_id: string
}

// Explicit read only; reuses the sole administrative transport.
import { createHTTP } from './data/http'
import { object, string, enumOf } from './data/decoder'
const system = object<SystemInfo>({ component: enumOf(['controller']), version: string, commit: string, build_time: string, instance_id: string })
export async function getSystem(signal: AbortSignal): Promise<SystemInfo> {
  return createHTTP().request({ method: 'GET', path: '/api/v1/system', signal, decode: system })
}
