<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { appContext, enterDemoContext } from '../../app/context'
import { pageLocation, safeReturnTo } from '../../app/router'
import { restoreLiveSession, sessionError } from '../../app/live-session'
import { useAuthScope } from '../../composables/useRequestScope'
import { APIError } from '../../data/errors'
const { t } = useI18n(), router = useRouter(), route = useRoute(), scope = useAuthScope(), context = appContext.value
const l = (key: string) => t(`features.auth.live.${key}`)
const username = ref('admin'), password = ref(''), busy = ref(false)
const authenticated = computed(() => context.session?.state.value.state === 'authenticated')
async function proceed() { await router.replace(safeReturnTo(route.query.returnTo) ?? pageLocation('overview')) }
async function login() {
  if (busy.value || !context.session) return
  busy.value = true; sessionError.value = undefined
  const input = password.value; password.value = ''
  try {
    const user = await context.session.login(username.value,input,scope.signal)
    if (!user) throw new APIError({ code: 'UNAUTHENTICATED' },401)
    await context.refreshCapabilities?.(scope.signal)
    if (!scope.signal.aborted) await proceed()
  } catch (error) { if (!scope.signal.aborted) sessionError.value = error instanceof APIError ? error : new APIError({ code: 'LOGIN_FAILED' }) }
  finally { busy.value = false }
}
async function demo() { password.value = ''; await enterDemoContext(); await router.replace(pageLocation('overview')) }
onBeforeUnmount(() => { password.value = '' })
</script>
<template><section class="login-shell"><div class="brand">◇ Meshstrata</div><h1>{{ l('title') }}</h1><p>{{ l('goal') }}</p><p>{{ l('credentials') }}</p><p v-if="sessionError" role="alert">{{ l('error') }}: {{ sessionError.problem.code }} · {{ sessionError.status || '' }}</p>
<form v-if="!authenticated" @submit.prevent="login"><label for="live-account">{{ l('account') }}</label><input id="live-account" v-model="username" autocomplete="username" maxlength="80" required :disabled="busy" /><label for="live-password">{{ l('password') }}</label><input id="live-password" v-model="password" type="password" autocomplete="current-password" maxlength="128" required :disabled="busy" /><button type="submit" :disabled="busy || !username.trim() || !password">{{ busy ? l('signingIn') : l('signIn') }}</button></form>
<button v-else :disabled="busy" @click="proceed">{{ l('continue') }}</button><div class="actions"><button :disabled="busy" @click="restoreLiveSession(context,true)">{{ l('restore') }}</button><button :disabled="busy" @click="demo">{{ l('demo') }}</button></div></section></template>
<style scoped>.login-shell{max-width:520px;margin:32px auto;padding:28px;border:1px solid var(--color-border);border-radius:var(--radius);background:var(--color-surface);overflow-wrap:anywhere}.brand{font-size:24px;color:var(--color-primary)}form{display:grid;gap:12px;margin:24px 0}input,button{min-height:44px;max-width:100%;box-sizing:border-box;font:inherit}.actions{display:flex;flex-wrap:wrap;gap:12px;margin-top:20px}</style>
