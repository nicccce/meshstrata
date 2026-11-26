import type { PinWire, TaskWire } from './contracts'
import { id as decodeID } from './decoder'
export type PublicReference = Readonly<{ kind: 'node' | 'route' | 'subscription' | 'profile'; id: string }>
// Register links obtained from an actual response/user action. Subject IDs have no inferred kind.
export function createTaskReferences() {
  const sources = new Map<string,PublicReference>()
  return {
    remember(taskID: string, source: PublicReference) { decodeID(taskID); decodeID(source.id); sources.set(taskID,Object.freeze({ ...source })) },
    source(task: TaskWire): PublicReference | undefined { return sources.get(task.id) },
    clear() { sources.clear() },
  }
}
export function taskLocation(taskID: string) { decodeID(taskID); return { name: 'release-detail' as const, params: { releaseId: taskID } } }
export function samePin(a: PinWire, b: PinWire) { return a.id === b.id && a.revision === b.revision && a.digest === b.digest }
