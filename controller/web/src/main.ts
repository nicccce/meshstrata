import { createApp } from 'vue'
import { i18n } from './i18n'
import { router } from './app/router'
import App from './App.vue'
import { appContext, appContextKey, replaceAppContext } from './app/context'
import { createWorkspaceContext } from './app/demo-context'
import './style.css'
replaceAppContext(createWorkspaceContext())
const app = createApp(App).provide(appContextKey,appContext).use(i18n).use(router)
void router.isReady().then(() => app.mount('#app'))
