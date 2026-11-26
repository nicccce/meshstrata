import type { BusinessIssueWire, Problem } from './contracts'

export type Failure = 'unauthenticated' | 'forbidden' | 'conflict' | 'rate_limited' | 'unsupported' | 'unavailable' | 'unknown_outcome' | 'cancelled' | 'invalid' | 'other'
// Deliberately holds no request, URL, raw response, cause or arbitrary error parameters.
export class APIError extends Error {
  readonly name = 'APIError'
  constructor(readonly problem: Problem, readonly status = 0, readonly issues: readonly BusinessIssueWire[] = [], readonly retryAfterMs?: number) { super(problem.code) }
  get failure(): Failure {
    if (this.problem.code === 'OUTCOME_UNKNOWN') return 'unknown_outcome'
    if (['REQUEST_CANCELLED', 'STALE_RESPONSE'].includes(this.problem.code)) return 'cancelled'
    return ({ 401: 'unauthenticated', 403: 'forbidden', 409: 'conflict', 429: 'rate_limited', 501: 'unsupported', 503: 'unavailable' } as const)[this.status as 401] ?? (this.problem.code === 'INVALID_API_RESPONSE' ? 'invalid' : 'other')
  }
  toJSON() { return { code: this.problem.code, status: this.status, failure: this.failure } }
}
export function invalid(): never { throw new APIError({ code: 'INVALID_API_RESPONSE' }) }
export function argument(): never { throw new APIError({ code: 'INVALID_ARGUMENT' }) }
export const cancelled = () => new APIError({ code: 'REQUEST_CANCELLED' })
