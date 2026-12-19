import type { LiveServices } from './context'
import { requireCapability } from './context'
import * as d from './decoder'
import { argument, invalid } from './errors'
import { mutationIntent, newMutation } from './mutation'
import { resourcePath } from './paths'
export interface NodeMetadata {
  node_id: string; revision: number; node_revision: number; country: string; city: string
  manual_location: boolean; regulation: 'unknown' | 'strong_regulation' | 'weak_regulation'; tags: string[]; updated_at: string
}
export type MetadataValues = Pick<NodeMetadata,'country'|'city'|'regulation'|'tags'>
export const decodeNodeMetadata = d.object<NodeMetadata>({ node_id: d.id, revision: d.revision, node_revision: d.revision, country: d.string, city: d.string, manual_location: d.bool, regulation: d.enumOf(['unknown','strong_regulation','weak_regulation']), tags: d.array(d.string,16), updated_at: d.timestamp })
export function validNodeDisplayName(value: string) {
  const trimmed = value.trim()
  return !!trimmed && new TextEncoder().encode(trimmed).length <= 128 && !/[\x00\r\n]/.test(trimmed)
}
export function metadataValues(values: MetadataValues): MetadataValues {
  const country = values.country.trim(), city = values.city.trim(), tags = values.tags.map(s => s.trim())
  const text = (value: string,limit: number) => Array.from(value).length <= limit && !/[\u0000-\u001f\u007f-\u009f]/.test(value)
  if (!text(country,80) || !text(city,80) || !['unknown','strong_regulation','weak_regulation'].includes(values.regulation) || tags.length > 16 || tags.some(s => !s || !text(s,32)) || new Set(tags).size !== tags.length) return argument()
  return { country,city,regulation: values.regulation,tags }
}
export function createNodeMetadata(services: LiveServices) {
  return {
    read(id: string,signal: AbortSignal) {
      requireCapability(services,'nodes')
      return services.api.request({ method: 'GET',path: resourcePath('nodes',id,'metadata'),signal,decode: value => { const m = decodeNodeMetadata(value); return m.node_id === id ? m : invalid() } })
    },
    save(id: string,revision: number,values: MetadataValues) {
      requireCapability(services,'nodes')
      return mutationIntent(services.api,{ method: 'PATCH',path: resourcePath('nodes',id,'metadata'),signal: services.api.signal,body: { ...newMutation(revision),...metadataValues(values) },decode: value => { const m = decodeNodeMetadata(value); return m.node_id === id && m.revision >= revision+1 ? m : invalid() } })
    },
    rename(id: string,revision: number,name: string) {
      requireCapability(services,'nodes')
      const trimmed = name.trim()
      if (!validNodeDisplayName(trimmed)) return argument()
      return mutationIntent(services.api,{ method: 'PATCH',path: resourcePath('nodes',id,'metadata'),signal: services.api.signal,body: { ...newMutation(revision),name: trimmed },decode: value => { const m = decodeNodeMetadata(value); return m.node_id === id && m.revision >= revision+1 ? m : invalid() } })
    },
  }
}
