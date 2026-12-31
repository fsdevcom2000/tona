import { computed, reactive } from 'vue'
import { api, type RecordingList } from './api'

export const recordings = reactive<RecordingList>({
  available: false, items: [], used: 0, quota: 0, keepDays: 7, maxMinutes: 120,
})
export const running = computed(() => recordings.items.find((r) => r.status === 'recording'))
export const planned = computed(() => recordings.items.some((r) => r.status === 'scheduled' || r.status === 'recording'))

// Polling and user actions overlap: only the answer to the newest request counts.
let requests = 0
export async function reloadRecordings() {
  const id = ++requests
  const list = await api.recordings()
  if (id === requests) Object.assign(recordings, list)
}
