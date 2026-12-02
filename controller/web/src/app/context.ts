import { inject, shallowRef, type InjectionKey } from 'vue'
import { createLiveContext, type AppContext } from '../data/context'
// The normal entry restores the server session. Demo mode is an explicit choice.
export const contextEpoch = shallowRef(0)
export const appContext = shallowRef<AppContext>(createLiveContext())
export const appContextKey: InjectionKey<Readonly<typeof appContext>> = Symbol('meshstrata-context')
export function useAppContext(): AppContext { return inject(appContextKey,appContext).value }
// Caller must resolve dirty forms before switching. Always remount AppLayout by context identity.
export function replaceAppContext(next: AppContext) { appContext.value.dispose(); appContext.value = next; contextEpoch.value++ }
export async function enterDemoContext() { const { createWorkspaceContext } = await import('./demo-context'); replaceAppContext(createWorkspaceContext()) }
export function enterLiveContext() { replaceAppContext(createLiveContext()) }
