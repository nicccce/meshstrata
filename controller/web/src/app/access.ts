import type { AppContext } from '../data/context'
import type { Capabilities } from '../data/contracts'
// Only pages with implemented live consumers are reachable.
const pages: Record<string, readonly (keyof Capabilities)[]> = {
  settings: ['nodes'], nodes: ['nodes'], 'node-new': ['nodes'], 'node-detail': ['nodes'],
  overview: ['nodes','routes','subscriptions','tasks'],
  routes: ['routes'], 'route-detail': ['routes','tasks'],
  'route-new': ['routes','nodes','preparation','egress'], 'route-edit': ['routes','nodes','preparation','egress'],
  subscriptions: ['subscriptions'], 'subscription-detail': ['subscriptions'],
  'subscription-new': ['subscriptions','routes','catalog'], 'subscription-edit': ['subscriptions','routes','catalog'],
  'rule-profiles': ['catalog'], 'profile-new': ['catalog'], 'profile-edit': ['catalog'],
  activity: ['tasks'], 'release-detail': ['tasks'],
}
export function livePageAvailable(context: AppContext, name: string): boolean {
  const needs = pages[name]
  return !!needs && needs.every(key => context.capabilities[key])
}
export function liveDestination(context: AppContext, name: string): 'login' | 'live-unavailable' | undefined {
  if (context.mode !== 'live') return
  if (context.session?.state.value.state !== 'authenticated') return name === 'login' ? undefined : 'login'
  if (name === 'login' || name === 'live-unavailable') return
  return livePageAvailable(context,name) ? undefined : 'live-unavailable'
}
