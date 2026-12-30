import { computed, reactive } from 'vue'
import { api, type RecordingList } from './api'

export const recordings = reactive<RecordingList>({
  available: false, items: [], used: 0, quota: 0, keepDays: 7, maxMinutes: 120,
})
export const running = computed(() => recordings.items.find((r) => r.status === 'recording'))
export const planned = computed(() => recordings.items.some((r) => r.status === 'scheduled' || r.status === 'recording'))

export async function reloadRecordings() {
  Object.assign(recordings, await api.recordings())
}
