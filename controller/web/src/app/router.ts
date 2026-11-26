import { watch } from 'vue'
import { createRouter, createWebHashHistory, type LocationQueryRaw } from 'vue-router'
import { pageRoutes, type PageName } from './routes'
import { sanitizeQuery, createSafeReturnTo } from './query'
import { i18n } from '../i18n'
import { appContext } from './context'
import LiveUnavailable from '../components/LiveUnavailable.vue'
export const router = createRouter({ history: createWebHashHistory(), routes: [
 { path: '/', redirect: '/overview' }, { path: '/client-config', redirect: '/client-config/subscriptions' },
 { path: '/live-unavailable', name: 'live-unavailable', component: LiveUnavailable, meta: { titleKey: 'live.unavailable' } },
 ...pageRoutes, { path: '/:pathMatch(.*)*', name: 'not-found', component: () => import('../components/NotFoundPage.vue'), meta: { titleKey: 'common.notFound' } },
], scrollBehavior: (_to, _from, saved) => saved ?? { top: 0 } })
export const safeReturnTo = createSafeReturnTo(router.resolve)
export function pageLocation(name: PageName, params: Record<string, string> = {}, query: LocationQueryRaw = {}) {
 const clean = sanitizeQuery(name, query); const back = safeReturnTo(query.returnTo)
 if (back && ['login', 'profile-new', 'profile-edit', 'subscription-new', 'subscription-edit'].includes(name)) clean.returnTo = back
 return { name, params, query: clean }
}
export function entityLocation(kind: 'node' | 'route' | 'subscription' | 'profile' | 'release', id: string) {
 const names = { node: ['node-detail', 'nodeId'], route: ['route-detail', 'routeId'], subscription: ['subscription-detail', 'subscriptionId'], profile: ['profile-edit', 'profileId'], release: ['release-detail', 'releaseId'] } as const
 const [name, param] = names[kind]; return pageLocation(name, { [param]: id })
}
router.beforeEach(to => {
 if (appContext.value.mode === 'live' && to.name !== 'live-unavailable') return { name: 'live-unavailable', replace: true }
 if (appContext.value.mode === 'demo' && to.name === 'live-unavailable') return { name: 'overview', replace: true }
 const clean = sanitizeQuery(String(to.name), to.query)
 const back = safeReturnTo(to.query.returnTo)
 if (back && ['login', 'profile-new', 'profile-edit', 'subscription-new', 'subscription-edit'].includes(String(to.name))) clean.returnTo = back
 if (JSON.stringify(clean) !== JSON.stringify(to.query)) return { path: to.path, query: clean, hash: '', replace: true }
 if (to.hash) return { path: to.path, query: clean, hash: '', replace: true }
})
watch([router.currentRoute, i18n.global.locale], ([to]) => {
 const key = typeof to.meta.titleKey === 'string' ? to.meta.titleKey : 'nav.overview'
 document.title = `${i18n.global.t(key)} · Meshstrata`
}, { immediate: true, flush: 'sync' })
