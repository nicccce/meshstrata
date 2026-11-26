import type { LiveServices } from './context'
import { requireCapability } from './context'
import { newMutation, mutationIntent } from './mutation'
import { resourcePath } from './paths'
import { node } from './decoder'
// Compiled consumption example for all private createB09/B10/B11(services: LiveServices).
// Not mounted as a product page. No feature-private implementation is imported.
export function createFoundationExample(services: LiveServices) {
  return {
    nodes(signal: AbortSignal) { requireCapability(services,'nodes'); return services.read.nodes({ limit: 50 },signal) },
    renameIntent(id: string, name: string, expectedRevision: number, signal: AbortSignal) {
      requireCapability(services,'nodes')
      return mutationIntent(services.api,{ method: 'PATCH', path: resourcePath('nodes',id), body: { ...newMutation(expectedRevision), name }, signal, decode: node })
    },
  }
}
