<script setup lang="ts">
import { api, type User } from '../api'
import { languages, locale, setLocale, t } from '../i18n'
import Modal from './Modal.vue'

const props = defineProps<{ user: User }>()
defineEmits<{ close: [] }>()

async function chooseBitrate(event: Event) {
  const bitrate = Number((event.target as HTMLSelectElement).value)
  const before = props.user.recordBitrate
  props.user.recordBitrate = bitrate
  await api.setRecordBitrate(bitrate).catch(() => { props.user.recordBitrate = before })
}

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
    <label class="field setting">
      {{ t('rec.bitrate') }}
      <select :value="user.recordBitrate" @change="chooseBitrate">
        <option v-for="b in [32, 64, 96, 128]" :key="b" :value="b">Opus {{ b }} kbit/s</option>
      </select>
    </label>
  </Modal>
</template>
