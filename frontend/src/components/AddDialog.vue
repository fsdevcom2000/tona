<script setup lang="ts">
import { reactive, ref } from 'vue'
import { api, type NewSource, type Source } from '../api'
import { t } from '../i18n'
import Modal from './Modal.vue'

const props = defineProps<{ folders: Source[]; folder: string; canShare: boolean }>()
const emit = defineEmits<{ close: []; added: [source: Source] }>()
const modal = ref<InstanceType<typeof Modal>>()
const form = reactive<NewSource>({
  type: props.folder ? 'stream' : 'playlist', name: '', url: '', content: '', folder: props.folder,
})
const fileName = ref('')
// Editors choose between a common playlist and a personal one.
const shared = ref(props.canShare)
const error = ref('')
const busy = ref(false)

async function pickFile(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0]
  if (!file) return
  if (file.size > 2_000_000) { error.value = t('add.fileTooBig'); return }
  const bytes = await file.arrayBuffer()
  try { form.content = new TextDecoder('utf-8', { fatal: true }).decode(bytes) }
  catch { form.content = new TextDecoder('windows-1251').decode(bytes) }
  fileName.value = file.name
  form.name ||= file.name.replace(/\.(m3u8?|pls)$/i, '')
}

async function submit() {
  error.value = ''
  if (form.type === 'folder') {
    if (!form.name.trim()) { error.value = t('error.folder_name_required'); return }
  } else if (!form.url.trim() && !(form.type === 'playlist' && form.content)) {
    error.value = t(form.type === 'stream' ? 'add.needStream' : 'add.needPlaylist')
    return
  }
  busy.value = true
  try {
    emit('added', await api.add({
      ...form,
      shared: props.canShare && shared.value,
      url: form.type === 'folder' ? '' : form.url,
      content: form.type === 'playlist' ? form.content : '',
    }))
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <Modal ref="modal" :title="t('common.add')" @close="emit('close')">
    <form @submit.prevent="submit">
      <div class="segmented">
        <label><input v-model="form.type" type="radio" value="playlist">{{ t('add.playlist') }}</label>
        <label><input v-model="form.type" type="radio" value="stream">{{ t('add.stream') }}</label>
        <label><input v-model="form.type" type="radio" value="folder">{{ t('add.folder') }}</label>
      </div>
      <label v-if="form.type !== 'folder'" class="field">
        {{ t(form.type === 'playlist' ? 'add.playlistUrl' : 'add.streamUrl') }}
        <input v-model="form.url" type="url" placeholder="http://" :disabled="!!form.content && form.type === 'playlist'">
      </label>
      <label v-if="form.type === 'playlist'" class="field">
        {{ t('add.file') }}
        <input type="file" accept=".m3u,.m3u8,.pls" @change="pickFile">
      </label>
      <label v-if="form.type === 'stream'" class="field">
        {{ t('add.folder') }}
        <select v-model="form.folder">
          <option value="">{{ t('add.noFolder') }}</option>
          <option v-for="f in folders" :key="f.id" :value="f.id">{{ f.name }}</option>
        </select>
      </label>
      <label class="field">
        {{ t(form.type === 'folder' ? 'add.folderName' : 'add.name') }}
        <input v-model="form.name" maxlength="100">
      </label>
      <label v-if="canShare && !(form.type === 'stream' && form.folder)" class="check"><input v-model="shared" type="checkbox">{{ t('add.shared') }}</label>
      <p v-else-if="!canShare" class="note">{{ t('add.personal') }}</p>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <div class="actions">
        <button type="button" class="button" @click="modal?.close()">{{ t('common.cancel') }}</button>
        <button class="button primary" :disabled="busy">{{ t(busy ? 'add.checking' : 'common.add') }}</button>
      </div>
    </form>
  </Modal>
</template>
