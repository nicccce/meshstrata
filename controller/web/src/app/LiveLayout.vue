<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NButton, NDrawer, NDrawerContent } from 'naive-ui'
import { useI18n } from 'vue-i18n'
import { appContext, enterDemoContext } from './context'
import { livePageAvailable } from './access'
import { pageLocation } from './router'
import { restoreLiveSession, sessionError } from './live-session'
import { APIError } from '../data/errors'
import Navigation from './Navigation.vue'
import LanguagePicker from './LanguagePicker.vue'
import LiveUnavailable from '../components/LiveUnavailable.vue'
const route = useRoute(), router = useRouter(), { t } = useI18n(), open = ref(false), busy = ref(false)
const l = (key: string) => t(`features.auth.live.${key}`)
const authenticated = computed(() => appContext.value.session?.state.value.state === 'authenticated')
const allowed = computed(() => authenticated.value && livePageAvailable(appContext.value,String(route.name)))
async function logout() {
  if (busy.value) return
  busy.value = true
  try { await appContext.value.session?.logout(appContext.value.lifecycleSignal) }
  catch { sessionError.value = new APIError({ code: 'LOGOUT_UNCONFIRMED' }) }
  finally { busy.value = false; await router.replace(pageLocation('login')) }
}
async function demo() { if (await router.push(pageLocation('login'))) return; await enterDemoContext(); await router.replace(pageLocation('overview')) }
function focusMain() { document.getElementById('main-content')?.focus() }
</script>
<template>
  <main v-if="route.name === 'login' || !authenticated" class="standalone content"><LanguagePicker /><RouterView v-if="route.name === 'login'" /><p v-else role="status">{{ l('sessionRequired') }}</p></main>
  <template v-else><a class="skip-link" href="#main-content" @click.prevent="focusMain">{{ t('app.skip') }}</a><div class="workspace"><aside class="sidebar"><Navigation /></aside><NDrawer v-model:show="open" placement="left" :width="280"><NDrawerContent :title="t('app.navigation')" closable><Navigation @navigate="open = false" /></NDrawerContent></NDrawer><main id="main-content" tabindex="-1"><header class="topbar"><NButton class="mobile-menu" :aria-label="t('app.menu')" @click="open = true">☰</NButton><strong>{{ l('console') }}</strong><LanguagePicker /><NButton :loading="busy" @click="logout">{{ l('logout') }}</NButton></header><section class="content"><RouterView v-if="allowed" :key="String(route.name) + JSON.stringify(route.params)" /><LiveUnavailable v-else /><p v-if="sessionError" role="alert">{{ sessionError.problem.code }}</p><footer class="page-footer"><p>{{ l('boundary') }}</p><button @click="restoreLiveSession(appContext,true)">{{ l('restore') }}</button><button @click="demo">{{ l('demo') }}</button></footer></section></main></div></template>
</template>
