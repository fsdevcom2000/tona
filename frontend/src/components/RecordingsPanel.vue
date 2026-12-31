<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, type Recording } from '../api'
import { locale, t } from '../i18n'
import { repeatText } from '../format'
import { stop as stopRadio } from '../player'
import { recordings, reloadRecordings } from '../recordings'
import Icon from './Icon.vue'

const error = ref('')
const listening = ref<number | null>(null)
const canPlayOpus = !!new Audio().canPlayType('audio/ogg; codecs=opus')
const usage = computed(() => t('rec.usage', {
  used: Math.round(recordings.used / 1e6), quota: Math.round(recordings.quota / 1e6), days: recordings.keepDays,
}))

async function run(action: () => Promise<unknown>) {
  error.value = ''
  try { await action() } catch (e) { error.value = (e as Error).message }
  await reloadRecordings().catch(() => {})
}

function listen(r: Recording) {
  if (r.format === 'opus' && !canPlayOpus) { error.value = t('rec.cannotPlay'); return }
  stopRadio()
  listening.value = listening.value === r.id ? null : r.id
}

function remove(r: Recording) {
  if (!confirm(t(r.days.length ? 'rec.confirmSeries' : 'rec.confirmDelete', { name: r.station }))) return
  if (listening.value === r.id) listening.value = null
  run(() => api.deleteRecording(r.id))
}

const when = (time: number) => new Date(time * 1000).toLocaleString(locale.value, { dateStyle: 'medium', timeStyle: 'short' })
const clock = (s: number) => [Math.floor(s / 3600), Math.floor(s / 60) % 60, s % 60].map((n) => String(n).padStart(2, '0')).join(':')
const details = (r: Recording) => [
  when(r.startAt),
  clock(r.status === 'done' ? r.length : r.duration),
  `${r.format === 'mp3' ? 'MP3' : 'Opus'} ${r.bitrate} kbit/s`,
  r.size ? `${(r.size / 1e6).toFixed(1)} MB` : '',
].filter(Boolean).join(' • ')

onMounted(() => run(async () => {}))
</script>

<template>
  <div class="titlebar"><h2>{{ t('rec.mine') }}</h2></div>
  <p class="note">{{ usage }}</p>
  <p v-if="error" class="error" role="alert">{{ error }}</p>
  <ul class="recordings">
    <li v-for="r in recordings.items" :key="r.id" :class="r.status">
      <div class="who">
        <strong>{{ r.station }}</strong>
        <small>{{ details(r) }}</small>
        <small v-if="r.days.length" class="repeats"><Icon name="refresh-cw" />{{ repeatText(r.days, r.time) }}</small>
        <small class="state"><i />{{ t(`rec.${r.status}`) }}<template v-if="r.error">: {{ t(`error.${r.error}`) }}</template></small>
      </div>
      <div class="buttons">
        <template v-if="r.status === 'done'">
          <button class="button small" @click="listen(r)"><Icon :name="listening === r.id ? 'x' : 'play'" />{{ t(listening === r.id ? 'common.close' : 'rec.play') }}</button>
          <a class="button small" :href="`/api/recordings/${r.id}/file?download=true`" download><Icon name="download" />{{ t('rec.download') }}</a>
        </template>
        <button v-if="r.status === 'recording'" class="button small" @click="run(() => api.stopRecording(r.id))"><Icon name="square" filled />{{ t('rec.stop') }}</button>
        <button v-if="r.status !== 'recording'" class="button small" @click="remove(r)">
          <Icon name="trash-2" />{{ t(r.status === 'scheduled' ? 'rec.cancel' : 'common.delete') }}
        </button>
      </div>
      <audio v-if="listening === r.id" :src="`/api/recordings/${r.id}/file`" controls autoplay />
    </li>
  </ul>
  <p v-if="!recordings.items.length" class="empty">{{ t('rec.empty') }}</p>
</template>
