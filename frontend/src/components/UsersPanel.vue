<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { api, ROLES, type Role, type User } from '../api'
import { locale, t } from '../i18n'

defineProps<{ me: User }>()
const users = ref<User[]>([])
const error = ref('')
const form = reactive({ username: '', password: '', role: 'listener' as Role })

async function reload() { users.value = await api.users() }

async function run(action: () => Promise<unknown>) {
  error.value = ''
  try { await action() } catch (e) { error.value = (e as Error).message }
  await reload().catch(() => {})
}

const create = () => run(async () => {
  await api.createUser({ ...form })
  form.username = form.password = ''
})

function resetPassword(user: User) {
  const password = prompt(t('users.resetPrompt', { name: user.username }))
  if (password) run(() => api.updateUser(user.id, { password }))
}

function remove(user: User) {
  if (confirm(t('confirm.user', { name: user.username }))) run(() => api.deleteUser(user.id))
}

const changeRole = (user: User, event: Event) =>
  run(() => api.updateUser(user.id, { role: (event.target as HTMLSelectElement).value as Role }))
const lastLogin = (time: number | null) => (time ? new Date(time * 1000).toLocaleString(locale.value) : t('users.never'))

onMounted(() => run(async () => {}))
</script>

<template>
  <header><h2>{{ t('nav.users') }}</h2></header>
  <form class="newuser" @submit.prevent="create">
    <input v-model="form.username" :placeholder="t('users.username')" :aria-label="t('login.username')" pattern="[A-Za-z0-9_.\-]{3,32}" autocomplete="off" required>
    <input v-model="form.password" type="password" :placeholder="t('users.tempPassword')" :aria-label="t('users.tempPassword')" minlength="8" maxlength="128" autocomplete="new-password" required>
    <select v-model="form.role" :aria-label="t('users.role')">
      <option v-for="role in ROLES" :key="role" :value="role">{{ t(`role.${role}`) }}</option>
    </select>
    <button class="button primary">{{ t('users.create') }}</button>
  </form>
  <p v-if="error" class="error" role="alert">{{ error }}</p>
  <ul class="users">
    <li v-for="u in users" :key="u.id">
      <span class="who">
        <strong>{{ u.username }}</strong>
        <small>{{ u.active ? lastLogin(u.lastLogin) : t('users.blocked') }}</small>
      </span>
      <small v-if="u.id === me.id">{{ t('users.you') }}</small>
      <template v-else>
        <select :value="u.role" :aria-label="`${t('users.role')}: ${u.username}`" @change="changeRole(u, $event)">
          <option v-for="role in ROLES" :key="role" :value="role">{{ t(`role.${role}`) }}</option>
        </select>
        <button class="button" @click="resetPassword(u)">{{ t('users.reset') }}</button>
        <button class="button" @click="run(() => api.updateUser(u.id, { active: !u.active }))">{{ t(u.active ? 'users.block' : 'users.unblock') }}</button>
        <button class="button" @click="remove(u)">{{ t('common.delete') }}</button>
      </template>
    </li>
  </ul>
</template>
