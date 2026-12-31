<script setup lang="ts">
import { api, type Person, type RecordFormat, type Source, type User } from '../api'
import { languages, locale, setLocale, t } from '../i18n'
import Modal from './Modal.vue'

const props = defineProps<{ user: User; hidden: Person[]; hiddenSources: Source[] }>()
defineEmits<{ close: []; unhide: [owner: number]; unhideSource: [id: string] }>()

async function saveRecording(change: { bitrate?: number; format?: RecordFormat }) {
  const before = { recordBitrate: props.user.recordBitrate, recordFormat: props.user.recordFormat }
  if (change.bitrate) props.user.recordBitrate = change.bitrate
  if (change.format) props.user.recordFormat = change.format
  await api.setRecording(change).catch(() => Object.assign(props.user, before))
}
const chooseBitrate = (e: Event) => saveRecording({ bitrate: Number((e.target as HTMLSelectElement).value) })
const chooseFormat = (e: Event) => saveRecording({ format: (e.target as HTMLSelectElement).value as RecordFormat })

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
      {{ t('rec.format') }}
      <select :value="user.recordFormat" @change="chooseFormat">
        <option value="opus">Opus (.ogg)</option>
        <option value="mp3">MP3</option>
      </select>
    </label>
    <label class="field setting">
      {{ t('rec.bitrate') }}
      <select :value="user.recordBitrate" @change="chooseBitrate">
        <option v-for="b in [32, 64, 96, 128]" :key="b" :value="b">{{ b }} kbit/s</option>
      </select>
    </label>
    <div v-if="hidden.length" class="field">
      {{ t('share.hidden') }}
      <div v-for="o in hidden" :key="o.id" class="hidden-row">
        <span>{{ o.username }}</span>
        <button type="button" class="button small" @click="$emit('unhide', o.id)">{{ t('share.unhide') }}</button>
      </div>
    </div>
    <div v-if="hiddenSources.length" class="field">
      {{ t('nav.hidden') }}
      <div v-for="s in hiddenSources" :key="s.id" class="hidden-row">
        <span>{{ s.name }}</span>
        <button type="button" class="button small" @click="$emit('unhideSource', s.id)">{{ t('share.unhide') }}</button>
      </div>
    </div>
  </Modal>
</template>
