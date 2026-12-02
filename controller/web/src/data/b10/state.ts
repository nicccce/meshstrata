import type { RouteInput } from './index'
import { fingerprint } from './index'
import type { PinWire, RouteReviewWire, RouteWire } from '../contracts'
import { samePin } from '../task-references'
import { APIError } from '../errors'
// No persistence: a review authorizes exactly the saved input and full draft Pin.
export function createReviewState() {
  let saved: { fingerprint: string; pin: PinWire } | undefined
  let review: RouteReviewWire | undefined
  return {
    saved(input: RouteInput, route: RouteWire) { saved = { fingerprint: fingerprint(input), pin: route.pin }; review = undefined },
    invalidate() { review = undefined },
    accept(input: RouteInput, result: RouteReviewWire) {
      if (!saved || saved.fingerprint !== fingerprint(input) || !samePin(saved.pin,result.pin)) throw new APIError({ code: 'REVIEW_STALE' })
      review = result
    },
    canPublish(input: RouteInput, pin: PinWire) { return !!saved && !!review && saved.fingerprint === fingerprint(input) && samePin(saved.pin,pin) && samePin(review.pin,pin) && review.blocking.length === 0 },
  }
}
export interface Intent<T> { execute(signal: AbortSignal): Promise<T> }
// Unknown outcome blocks replacement intent. Replay executes the original immutable body/key.
export function createMutationSlot<T>() {
  let intent: Intent<T> | undefined, unknown = false, busy = false
  async function execute(signal: AbortSignal) {
    if (!intent || busy) throw new APIError({ code: 'MUTATION_BUSY' })
    busy = true
    try { const result = await intent.execute(signal); unknown = false; intent = undefined; return result }
    catch (error) { unknown = error instanceof APIError && ['OUTCOME_UNKNOWN','REQUEST_CANCELLED','STALE_RESPONSE','INVALID_API_RESPONSE'].includes(error.problem.code); if (!unknown) intent = undefined; throw error }
    finally { busy = false }
  }
  return {
    get unknown() { return unknown },
    run(next: Intent<T>, signal: AbortSignal) { if (unknown || busy) throw new APIError({ code: 'UNKNOWN_INTENT_PENDING' }); intent = next; return execute(signal) },
    replay(signal: AbortSignal) { if (!unknown) throw new APIError({ code: 'NO_UNKNOWN_INTENT' }); return execute(signal) },
  }
}
