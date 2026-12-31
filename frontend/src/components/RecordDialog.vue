<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { api, type Station, type User } from '../api'
import { weekday } from '../format'
import { t } from '../i18n'
import { recordings, reloadRecordings } from '../recordings'
import Modal from './Modal.vue'

const props = defineProps<{ station: Station; user: User }>()
const emit = defineEmits<{ close: [] }>()
const modal = ref<InstanceType<typeof Modal>>()

// <input type="datetime-local"> works with local time without a zone.
const local = (date: Date) => new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
const later = ref(false)
const start = ref(local(new Date(Date.now() + 10 * 60000)))
const repeat = ref<'once' | 'daily' | 'weekly'>('once')
const chosen = ref<number[]>([(new Date().getDay() + 6) % 7])
const minutes = ref(30)
const busy = ref(false)
const error = ref('')
const durations = computed(() => [5, 15, 30, 45, 60, 90, 120].filter((m) => m <= recordings.maxMinutes))
watch(repeat, () => (error.value = ''))

async function submit() {
  const days = !later.value || repeat.value === 'once' ? []
    : repeat.value === 'daily' ? [0, 1, 2, 3, 4, 5, 6] : chosen.value
  if (later.value && repeat.value === 'weekly' && !days.length) { error.value = t('rec.chooseDay'); return }
  busy.value = true
  error.value = ''
  try {
    await api.record({
      stationId: props.station.id, minutes: minutes.value,
      startAt: later.value ? Math.floor(new Date(start.value).getTime() / 1000) : null,
      days, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    })
    await reloadRecordings()
    modal.value?.close()
  } catch (e) { error.value = (e as Error).message }
  finally { busy.value = false }
}
</script>

<template>
  <Modal ref="modal" :title="t('rec.record')" @close="emit('close')">
    <form @submit.prevent="submit">
      <p><strong>{{ station.name }}</strong></p>
      <div class="segmented" role="radiogroup" :aria-label="t('rec.when')">
        <label><input v-model="later" type="radio" :value="false">{{ t('rec.now') }}</label>
        <label><input v-model="later" type="radio" :value="true">{{ t('rec.later') }}</label>
      </div>
      <template v-if="later">
        <label class="field">{{ t('rec.start') }}<input v-model="start" type="datetime-local" required></label>
        <label class="field">
          {{ t('rec.repeat') }}
          <select v-model="repeat">
            <option value="once">{{ t('rec.once') }}</option>
            <option value="daily">{{ t('rec.daily') }}</option>
            <option value="weekly">{{ t('rec.weekly') }}</option>
          </select>
        </label>
        <fieldset v-if="repeat === 'weekly'" class="days" :aria-label="t('rec.weekly')">
          <label v-for="day in 7" :key="day"><input v-model="chosen" type="checkbox" :value="day - 1"><span>{{ weekday(day - 1) }}</span></label>
        </fieldset>
      </template>
      <label class="field">
        {{ t('rec.duration') }}
        <select v-model.number="minutes">
          <option v-for="m in durations" :key="m" :value="m">{{ t('rec.minutes', { count: m }) }}</option>
        </select>
      </label>
      <p class="note">{{ t('rec.quality', { format: user.recordFormat === 'mp3' ? 'MP3' : 'Opus', bitrate: user.recordBitrate }) }}</p>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <div class="actions">
        <button type="button" class="button" @click="modal?.close()">{{ t('common.cancel') }}</button>
        <button class="button primary" :disabled="busy">{{ t('rec.record') }}</button>
      </div>
    </form>
  </Modal>
</template>
