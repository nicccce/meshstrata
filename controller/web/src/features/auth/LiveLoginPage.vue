<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import Brand from '../../components/Brand.vue'
import MeshArtwork from '../../components/MeshArtwork.vue'
import Icon from '../../components/Icon.vue'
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
const show = ref(false), accountTouched = ref(false), passwordTouched = ref(false)
const validAccount = computed(() => /^[a-zA-Z0-9._-]{1,64}$/.test(username.value.trim()))
const showAccountError = computed(() => accountTouched.value && !validAccount.value)
const showPasswordError = computed(() => passwordTouched.value && !password.value)
const failure = computed(() => sessionError.value?.status === 401 ? "credentialsError" : sessionError.value?.status === 429 ? "limited" : "error")
const authenticated = computed(() => context.session?.state.value.state === 'authenticated')
async function proceed() { await router.replace(safeReturnTo(route.query.returnTo) ?? pageLocation('overview')) }
async function login() {
  if (busy.value || !context.session) return
  accountTouched.value = true; passwordTouched.value = true
  if (!validAccount.value || !password.value) { document.getElementById(validAccount.value ? "live-password" : "live-account")?.focus(); return }
  accountTouched.value = false; passwordTouched.value = false; show.value = false
  busy.value = true; sessionError.value = undefined
  try {
    const user = await context.session.login(username.value.trim(), password.value, scope.signal)
    if (!user) throw new APIError({ code: 'UNAUTHENTICATED' }, 401)
    password.value = ''
    await context.refreshCapabilities?.(scope.signal)
    if (!scope.signal.aborted) await proceed()
  } catch (error) {
    if (!scope.signal.aborted) {
      const apiErr = error instanceof APIError ? error : new APIError({ code: 'LOGIN_FAILED' })
      sessionError.value = apiErr
      if (apiErr.status === 401) password.value = ''
    }
  } finally { busy.value = false }
}
async function demo() { password.value = ''; await enterDemoContext(); await router.replace(pageLocation('overview')) }
onBeforeUnmount(() => { password.value = '' })
</script>
<template>
  <section class="login-shell">
    <div class="identity">
      <Brand />
      <div class="intro"><h2>{{ l('intro') }}</h2><p>{{ l('subtitle') }}</p></div>
      <MeshArtwork class="mesh" />
    </div>
    <div class="login-card">
      <h1>{{ l('title') }}</h1>
      <p class="muted">{{ l('goal') }}</p>
      <form v-if="!authenticated" novalidate @submit.prevent="login">
        <label for="live-account">{{ l('account') }}</label>
        <div class="input-wrap">
          <Icon name="user" />
          <input id="live-account" v-model="username" autocomplete="username" :placeholder="l('accountPlaceholder')" required :aria-invalid="showAccountError" :disabled="busy" @blur="accountTouched = true" />
        </div>
        <p v-if="showAccountError" role="alert" class="field-error">{{ l('invalidUser') }}</p>
        <label for="live-password">{{ l('password') }}</label>
        <div class="input-wrap">
          <Icon name="lock" />
          <input id="live-password" v-model="password" :type="show ? 'text' : 'password'" autocomplete="current-password" :placeholder="l('passwordPlaceholder')" required :aria-invalid="showPasswordError" :disabled="busy" @blur="passwordTouched = true" />
          <button class="text-button" type="button" :aria-label="l(show?'hide':'show')" :aria-pressed="show" @click="show=!show">
            <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" aria-hidden="true">
              <path d="M2 12Q12 -3 22 12Q12 27 2 12Z"/><circle cx="12" cy="12" r="3"/><path v-if="show" d="M3 3l18 18"/>
            </svg>
          </button>
        </div>
        <p v-if="showPasswordError" role="alert" class="field-error">{{ l('invalidPassword') }}</p>
        <button class="primary" type="submit" :disabled="busy">{{ busy ? l('signingIn') : l('signIn') }} <Icon name="arrow" /></button>
      </form>
      <button v-else class="primary" :disabled="busy" @click="proceed">{{ l('continue') }}</button>
      <div v-if="sessionError" role="alert" class="field-error">
        {{ l(failure) }}
        <button v-if="failure === 'error'" class="text-button" :disabled="busy" @click="restoreLiveSession(context,true)">{{ l('restore') }}</button>
      </div>
      <button class="demo text-button" :disabled="busy" @click="demo">{{ l('demo') }}</button>
    </div>
  </section>
</template>
<style scoped>
.login-shell{width:min(930px,100%);display:grid;grid-template-columns:1fr 1.05fr;background:white;box-shadow:0 24px 80px #42105813,0 4px 14px #23083808;border-radius:24px;overflow:hidden}
.identity{position:relative;background:linear-gradient(147deg,#450955 3%,#660874 49%,#8941ad);color:white;--brand-mark:white;padding:44px;isolation:isolate}
.intro{margin-top:65px}
.intro h2{font-size:29px;letter-spacing:-.7px;margin:0}
.intro p{color:#f0d6fa;margin-top:10px;font-size:15px}
.mesh{position:absolute;inset:auto 0 -10% 0;width:100%;height:58%;color:#e4baff;z-index:-1}
.login-card{padding:64px clamp(34px,4.7vw,70px);align-self:center}
.login-card>p{margin:6px 0 32px}
label{font-weight:550;margin:20px 0 8px}
.input-wrap{display:flex;align-items:center;position:relative;color:var(--color-muted)}
.input-wrap>svg{position:absolute;left:14px;pointer-events:none}
.input-wrap input{width:100%;padding:12px 46px;height:48px;font-size:16px}
.input-wrap button{position:absolute;right:6px;width:36px;color:var(--color-muted);background:none;border:0;box-shadow:none}
.primary{width:100%;min-height:48px;margin:28px 0 8px;font-weight:600;font-size:15px}
.demo{display:flex;margin:12px auto 0}
@media(max-width:740px){
  .login-shell{display:block;max-width:460px;border-radius:18px}
  .identity{padding:22px 26px;overflow:hidden}
  .mesh{width:58%;left:auto;height:120%}
  .intro{display:none}
  .login-card{padding:30px 24px}
}
</style>
