<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { uiLocale, setUILocale } from '../../preferences'
import { pageLocation } from '../../app/router'
import { appContext } from '../../app/context'
import { useAuthScope } from '../../composables/useRequestScope'
import { APIError } from '../../data/errors'
import ControllerInfo from '../../components/ControllerInfo.vue'

const { t } = useI18n()
const router = useRouter()
const scope = useAuthScope()
const l = (key: string) => t(`features.settings.liveGeneral.${key}`)

const pw = reactive({ current: '', next: '', confirm: '' })
const touched = reactive({ current: false, next: false, confirm: false })
const busy = ref(false), notice = ref(''), errorMsg = ref('')

const currentErr = computed(() => (touched.current && !pw.current ? l('currentRequired') : ''))
const nextErr = computed(() => {
  if (!touched.next) return ''
  if (pw.next.length < 8) return l('newTooShort')
  if (pw.next === pw.current) return l('newSame')
  return ''
})
const confirmErr = computed(() => (touched.confirm && pw.confirm !== pw.next ? l('confirmMismatch') : ''))
const valid = computed(() => !!pw.current && pw.next.length >= 8 && pw.next !== pw.current && pw.confirm === pw.next)

function clearPasswords() {
  pw.current = ''; pw.next = ''; pw.confirm = ''
}

async function submitPassword() {
  touched.current = true; touched.next = true; touched.confirm = true
  if (busy.value || !valid.value || !appContext.value.session) return
  busy.value = true; notice.value = ''; errorMsg.value = ''
  try {
    await appContext.value.session.changePassword(pw.current, pw.next, scope.signal)
    if (scope.signal.aborted) return
    clearPasswords()
    notice.value = l('passwordChanged')
    await router.replace(pageLocation('login'))
  } catch (err) {
    if (scope.signal.aborted) return
    if (err instanceof APIError && (err.status === 401 || err.problem.code === 'UNAUTHENTICATED' || err.problem.code === 'INVALID_CREDENTIALS')) {
      errorMsg.value = l('wrongCurrent')
    } else {
      errorMsg.value = err instanceof APIError ? err.problem.code : t('common.error')
    }
  } finally {
    busy.value = false
  }
}

onBeforeUnmount(clearPasswords)
</script>

<template>
  <div class="general-settings">
    <section class="panel">
      <h2>{{ l('languageTitle') }}</h2>
      <p class="muted">{{ l('languageHint') }}</p>
      <div class="tabs-bar" role="group">
        <button type="button" :class="{ active: uiLocale === 'zh-CN' }" @click="setUILocale('zh-CN')">简体中文</button>
        <button type="button" :class="{ active: uiLocale === 'en' }" @click="setUILocale('en')">English</button>
      </div>
    </section>

    <section class="panel">
      <h2>{{ l('passwordTitle') }}</h2>
      <p class="muted">{{ l('passwordHint') }}</p>
      <div v-if="notice" class="callout success" role="status">{{ notice }}</div>
      <div v-if="errorMsg" class="callout danger" role="alert">{{ errorMsg }}</div>
      <form class="pw-form" @submit.prevent="submitPassword">
        <label>{{ l('currentPassword') }}
          <input v-model="pw.current" type="password" autocomplete="current-password" :disabled="busy" :aria-invalid="!!currentErr" @blur="touched.current = true" />
          <span v-if="currentErr" class="field-error">{{ currentErr }}</span>
        </label>
        <label>{{ l('newPassword') }}
          <input v-model="pw.next" type="password" autocomplete="new-password" minlength="8" :disabled="busy" :aria-invalid="!!nextErr" @blur="touched.next = true" />
          <span v-if="nextErr" class="field-error">{{ nextErr }}</span>
        </label>
        <label>{{ l('confirmPassword') }}
          <input v-model="pw.confirm" type="password" autocomplete="new-password" :disabled="busy" :aria-invalid="!!confirmErr" @blur="touched.confirm = true" />
          <span v-if="confirmErr" class="field-error">{{ confirmErr }}</span>
        </label>
        <div>
          <button type="submit" class="primary" :disabled="busy || !valid">{{ l('changePassword') }}</button>
        </div>
      </form>
    </section>

    <ControllerInfo />
  </div>
</template>

<style scoped>
.general-settings { display: grid; gap: 18px; max-width: 850px; }
.general-settings :deep(.panel) { margin-bottom: 0; }
.pw-form { display: grid; gap: 14px; max-width: 440px; margin-top: 12px; }
.pw-form label { display: grid; gap: 6px; margin: 0; }
</style>
