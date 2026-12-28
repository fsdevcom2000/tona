<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, type Station, type StreamInfo } from '../api'
import { t } from '../i18n'
import { player } from '../player'
import Modal from './Modal.vue'

const props = defineProps<{ station: Station; playlist: string }>()
defineEmits<{ close: [] }>()

const info = ref<StreamInfo | null>(null)
const failed = ref(false)
const copied = ref(false)
const link = ref<HTMLInputElement>()

onMounted(async () => {
  try { info.value = await api.info(props.station.id) }
  catch { failed.value = true }
})

async function copy() {
  // navigator.clipboard exists only on HTTPS, so there is a fallback for a local network.
  try { await navigator.clipboard.writeText(props.station.url) }
  catch {
    link.value!.select()
    link.value!.setSelectionRange(0, props.station.url.length)
    if (!document.execCommand('copy')) return
  }
  copied.value = true
}

const rows = computed(() => {
  const i = info.value
  const title = player.station?.id === props.station.id ? player.title : ''
  return [
    ['info.track', title],
    ['info.bitrate', i?.bitrate && `${i.bitrate} kbit/s`],
    ['info.format', i?.contentType],
    ['info.sampleRate', i?.sampleRate && `${i.sampleRate} Hz`],
    ['info.channels', i?.channels],
    ['info.genre', i?.genre],
    ['info.group', props.station.group],
    ['info.playlist', props.playlist],
    ['info.name', i?.name],
    ['info.description', i?.description],
    ['info.server', i?.server],
  ].filter((row): row is [string, string] => !!row[1])
})
const website = computed(() => (/^https?:\/\//i.test(info.value?.website ?? '') ? info.value!.website! : ''))
</script>

<template>
  <Modal :title="station.name" @close="$emit('close')">
    <div class="field">
      {{ t('add.streamUrl') }}
      <div class="copyline">
        <input ref="link" :value="station.url" readonly :aria-label="t('add.streamUrl')">
        <button type="button" class="button" @click="copy">{{ t(copied ? 'info.copied' : 'info.copy') }}</button>
      </div>
    </div>
    <dl class="info">
      <template v-for="[key, value] in rows" :key="key"><dt>{{ t(key) }}</dt><dd>{{ value }}</dd></template>
      <template v-if="website"><dt>{{ t('info.website') }}</dt><dd><a :href="website" target="_blank" rel="noopener noreferrer">{{ website }}</a></dd></template>
    </dl>
    <p v-if="!info && !failed" class="note">{{ t('list.loading') }}</p>
    <p v-else-if="failed || !info?.available" class="note">{{ t('info.unavailable') }}</p>
    <p v-else-if="!info.bitrate" class="note">{{ t('info.noBitrate') }}</p>
  </Modal>
</template>
