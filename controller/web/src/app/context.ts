import { inject, shallowRef, type InjectionKey } from 'vue'
import { createDemoContext, type AppContext } from '../data/context'
// No persistent mode preference and no automatic live activation.
export const contextEpoch = shallowRef(0)
export const appContext = shallowRef<AppContext>(createDemoContext())
export const appContextKey: InjectionKey<Readonly<typeof appContext>> = Symbol('meshstrata-context')
export function useAppContext(): AppContext { return inject(appContextKey,appContext).value }
// Caller must resolve dirty forms before switching. Always remount AppLayout by context identity.
export function replaceAppContext(next: AppContext) { appContext.value.dispose(); appContext.value = next; contextEpoch.value++ }
