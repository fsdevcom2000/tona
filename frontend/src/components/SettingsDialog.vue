<script setup lang="ts">
import { api } from '../api'
import { languages, locale, setLocale, t } from '../i18n'
import Modal from './Modal.vue'

defineEmits<{ close: [] }>()

function chooseLanguage(event: Event) {
  const code = (event.target as HTMLSelectElement).value
  setLocale(code)
  api.setLanguage(code).catch(() => {}) // the choice still works in this browser
}
</script>

<template>
  <Modal :title="t('menu.settings')" @close="$emit('close')">
    <label class="field setting">
      {{ t('menu.language') }}
      <select :value="locale" @change="chooseLanguage">
        <option v-for="l in languages" :key="l.code" :value="l.code" :lang="l.code">{{ l.name }}</option>
      </select>
    </label>
  </Modal>
</template>
