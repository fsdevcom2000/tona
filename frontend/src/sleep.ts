// Sleep timer. The end is a point in time, checked both by a timer and by the playing audio
// itself, because background tabs on phones run timers rarely or late.
import { reactive } from 'vue'
import { onProgress, setFade, stop } from './player'

export const SLEEP_MINUTES = [15, 30, 45, 60, 90]
const FADE_SECONDS = 30

export const sleep = reactive({ endsAt: 0, left: 0 }) // left: seconds; 0 means no timer
let timer: number | undefined

export function cancelSleep() {
  clearInterval(timer)
  sleep.endsAt = sleep.left = 0
  setFade(1)
}

function tick() {
  if (!sleep.endsAt) return
  const left = (sleep.endsAt - Date.now()) / 1000
  if (left <= 0) {
    stop()
    document.querySelectorAll('audio').forEach((el) => el.pause()) // a recording being played
    cancelSleep()
    return
  }
  sleep.left = Math.ceil(left)
  setFade(Math.min(1, left / FADE_SECONDS)) // iOS ignores the volume and simply stops
}

export function startSleep(minutes: number) {
  cancelSleep()
  sleep.endsAt = Date.now() + minutes * 60_000
  tick()
  timer = window.setInterval(tick, 1000)
}

onProgress.add(tick)
document.addEventListener('visibilitychange', tick)

export const sleepClock = () => {
  const h = Math.floor(sleep.left / 3600)
  const m = Math.floor(sleep.left / 60) % 60
  const s = String(sleep.left % 60).padStart(2, '0')
  return h ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`
}
