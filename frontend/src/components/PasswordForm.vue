<script setup lang="ts">
import { ref } from 'vue'
import { api, type User } from '../api'
import { t } from '../i18n'

const emit = defineEmits<{ done: [user: User] }>()
const current = ref('')
const next = ref('')
const repeat = ref('')
const error = ref('')
const busy = ref(false)

async function submit() {
  error.value = next.value === repeat.value ? '' : t('password.mismatch')
  if (error.value) return
  busy.value = true
  try { emit('done', await api.changePassword(current.value, next.value)) }
  catch (e) { error.value = (e as Error).message }
  finally { busy.value = false }
}
</script>

<template>
  <form @submit.prevent="submit">
    <h3>{{ t('password.title') }}</h3>
    <label class="field">{{ t('password.current') }}<input v-model="current" type="password" autocomplete="current-password" required></label>
    <label class="field">{{ t('password.new') }}<input v-model="next" type="password" autocomplete="new-password" minlength="8" maxlength="128" required></label>
    <label class="field">{{ t('password.repeat') }}<input v-model="repeat" type="password" autocomplete="new-password" required></label>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <button class="button primary wide" :disabled="busy">{{ t('password.title') }}</button>
  </form>
</template>
