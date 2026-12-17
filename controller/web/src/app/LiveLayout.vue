<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NButton, NDrawer, NDrawerContent } from 'naive-ui'
import { useI18n } from 'vue-i18n'
import { appContext } from './context'
import { livePageAvailable } from './access'
import { pageLocation } from './router'
import { restoreLiveSession, sessionError } from './live-session'
import { APIError } from '../data/errors'
import Icon from '../components/Icon.vue'
import type { PageName } from './routes'
import Navigation from './Navigation.vue'
import LanguagePicker from './LanguagePicker.vue'
import LiveUnavailable from '../components/LiveUnavailable.vue'

const route = useRoute(), router = useRouter(), { t } = useI18n(), open = ref(false), busy = ref(false)
const l = (key: string) => t(`features.auth.live.${key}`)
const sessionState = computed(() => appContext.value.session?.state.value)
const authenticated = computed(() => sessionState.value?.state === 'authenticated')
const username = computed(() => sessionState.value?.state === 'authenticated' ? sessionState.value.user.username : '')
const allowed = computed(() => authenticated.value && livePageAvailable(appContext.value, String(route.name)))
async function logout() {
  if (busy.value) return
  busy.value = true
  try { await appContext.value.session?.logout(appContext.value.lifecycleSignal) }
  catch { sessionError.value = new APIError({ code: 'LOGOUT_UNCONFIRMED' }) }
  finally { busy.value = false; await router.replace(pageLocation('login')) }
}
function focusMain() { document.getElementById('main-content')?.focus() }
</script>
<template>
  <main v-if="route.name === 'login' || !authenticated" class="entry">
    <LanguagePicker />
    <RouterView v-if="route.name === 'login'" />
    <p v-else role="status">{{ l('sessionRequired') }}</p>
  </main>
  <template v-else>
    <a class="skip-link" href="#main-content" @click.prevent="focusMain">{{ t('app.skip') }}</a>
    <div class="workspace">
      <aside class="sidebar"><Navigation /></aside>
      <NDrawer v-model:show="open" placement="left" :width="280">
        <NDrawerContent :title="t('app.navigation')" closable><Navigation @navigate="open = false" /></NDrawerContent>
      </NDrawer>
      <main id="main-content" tabindex="-1">
        <header class="topbar">
          <NButton class="mobile-menu" :aria-label="t('app.menu')" @click="open = true"><Icon name="menu" /></NButton>
          <nav class="breadcrumbs" :aria-label="t('app.navigation')">
            <RouterLink v-if="route.meta.parent && route.name !== route.meta.parent" :to="pageLocation(route.meta.parent as PageName)">{{ t('nav.' + route.meta.parent) }}</RouterLink>
            <template v-else>{{ l('console') }} / </template>
            <span>{{ t(String(route.meta.titleKey)) }}</span>
          </nav>
          <span v-if="username" class="user-chip"><Icon name="user" :size="14" /> {{ username }}</span>
          <LanguagePicker />
          <NButton quaternary size="small" :loading="busy" @click="logout">
            <template #icon><Icon name="login" /></template>{{ l('logout') }}
          </NButton>
        </header>
        <section class="content">
          <RouterView v-if="allowed" :key="String(route.name) + JSON.stringify(route.params)" />
          <LiveUnavailable v-else />
          <p v-if="sessionError" role="alert" class="callout danger">{{ sessionError.problem.code }}</p>
          <button v-if="sessionError || !allowed" @click="restoreLiveSession(appContext, true)">{{ l('restore') }}</button>
        </section>
      </main>
    </div>
  </template>
</template>
<style scoped>
.entry { position: relative; min-height: 100dvh; display: grid; place-items: center; padding: 76px 22px; background: radial-gradient(ellipse at 12% 20%, #efe6f5, transparent 55%), #f7f7fb }
.entry > .language { position: absolute; top: 20px; right: clamp(20px, 4vw, 70px) }
.user-chip { display: inline-flex; align-items: center; gap: 5px; font-size: 13px; color: var(--color-muted); padding: 3px 10px; background: #f4f2f9; border-radius: 999px; }
@media (max-width: 600px) { .user-chip { display: none; } }
</style>
