<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import type { User } from '../api'
import { t } from '../i18n'
import Icon from './Icon.vue'

defineProps<{ user: User }>()
const emit = defineEmits<{ profile: []; settings: []; users: []; logout: [] }>()
const open = ref(false)
const root = ref<HTMLElement>()
const trigger = ref<HTMLButtonElement>()

function choose(action: 'profile' | 'settings' | 'users' | 'logout') {
  open.value = false
  if (action === 'profile') emit('profile')
  else if (action === 'settings') emit('settings')
  else if (action === 'users') emit('users')
  else emit('logout')
}

const outside = (e: Event) => { if (!root.value?.contains(e.target as Node)) open.value = false }
const escape = (e: KeyboardEvent) => {
  if (e.key !== 'Escape' || !open.value) return
  open.value = false
  trigger.value?.focus()
}
onMounted(() => {
  document.addEventListener('pointerdown', outside)
  document.addEventListener('keydown', escape)
})
onUnmounted(() => {
  document.removeEventListener('pointerdown', outside)
  document.removeEventListener('keydown', escape)
})
</script>

<template>
  <div ref="root" class="usermenu">
    <button ref="trigger" class="account" :aria-label="t('menu.label', { name: user.username })" :aria-expanded="open" @click="open = !open">
      <span class="avatar">{{ user.username.slice(0, 1).toUpperCase() }}</span>
      <span class="account-name">{{ user.username }}<small>{{ t(`role.${user.role}`) }}</small></span>
      <Icon name="chevron-down" />
    </button>
    <div v-if="open" class="menu">
      <span class="menu-user">{{ user.username }}</span>
      <button @click="choose('profile')">{{ t('menu.profile') }}</button>
      <button @click="choose('settings')">{{ t('menu.settings') }}</button>
      <button v-if="user.role === 'admin'" @click="choose('users')">{{ t('nav.users') }}</button>
      <button class="menu-exit" @click="choose('logout')">{{ t('menu.logout') }}</button>
    </div>
  </div>
</template>
