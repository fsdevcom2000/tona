<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { api, ApiError, type User } from './api'
import { languages, locale, setLocale, t } from './i18n'
import App from './App.vue'
import Brand from './components/Brand.vue'
import PasswordForm from './components/PasswordForm.vue'
import SiteFooter from './components/SiteFooter.vue'

const user = ref<User | null>(null)
const loading = ref(true)
const busy = ref(false)
const username = ref('')
const password = ref('')
const error = ref('')

// The language saved in the account wins over the one remembered by this browser.
watch(user, (u) => { if (u?.language) setLocale(u.language) })

function pickLanguage(event: Event) {
  setLocale((event.target as HTMLSelectElement).value)
  if (user.value) {
    user.value.language = locale.value
    api.setLanguage(locale.value).catch(() => {})
  }
}

// A reload gives the next sign-in a clean page, including a fresh audio session.
const restart = () => location.reload()
window.addEventListener('signed-out', restart)

// Only the server may say "signed out". A phone waking up without network just waits.
let retry: number | undefined
async function restore() {
  clearTimeout(retry)
  if (!loading.value) return
  try {
    user.value = await api.me()
  } catch (e) {
    if (!(e instanceof ApiError) || e.status !== 401) {
      retry = window.setTimeout(restore, 2000)
      return
    }
  }
  loading.value = false
}

const wake = () => { if (!document.hidden) restore() }
onMounted(() => {
  window.addEventListener('online', restore)
  document.addEventListener('visibilitychange', wake)
  restore()
})
onUnmounted(() => {
  clearTimeout(retry)
  window.removeEventListener('online', restore)
  document.removeEventListener('visibilitychange', wake)
})

async function login() {
  error.value = ''
  busy.value = true
  try {
    user.value = await api.login(username.value.trim(), password.value)
    password.value = ''
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}

async function logout() {
  try { await api.logout(); restart() }
  catch (e) { alert((e as Error).message) }
}
</script>

<template>
  <App v-if="user && !user.mustChange" :key="user.id" :user="user" @logout="logout" />
  <div v-else-if="!loading" class="center">
    <section class="card">
      <Brand />
      <template v-if="user">
        <PasswordForm @done="user = $event" />
        <button class="link" @click="logout">{{ t('menu.logout') }}</button>
      </template>
      <form v-else @submit.prevent="login">
        <label class="field">{{ t('login.username') }}<input v-model="username" autocomplete="username" maxlength="32" required autofocus></label>
        <label class="field">{{ t('login.password') }}<input v-model="password" type="password" autocomplete="current-password" maxlength="128" required></label>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <button class="button primary" :disabled="busy">{{ t('login.submit') }}</button>
      </form>
      <select class="lang-select" :value="locale" :aria-label="t('menu.language')" @change="pickLanguage">
        <option v-for="l in languages" :key="l.code" :value="l.code">{{ l.name }}</option>
      </select>
    </section>
  </div>
  <div v-else class="center"><p class="note">{{ t('app.connecting') }}</p></div>
  <SiteFooter />
</template>
