import { reactive, watch } from 'vue'
import type Hls from 'hls.js'
import { api, type Station } from './api'
import { load, save } from './storage'

export type State = 'idle' | 'connecting' | 'playing' | 'retrying' | 'error'

const RETRY_DELAYS = [1000, 2000, 4000, 8000, 15000, 30000]
const STALL_TIMEOUT = 15000

export const player = reactive({
  station: null as Station | null,
  state: 'idle' as State,
  attempt: 0,
  title: '',
  message: '',
  volume: load('volume', 0.8),
  proxyAvailable: false,
})

type AirPlayAudio = HTMLAudioElement & { webkitShowPlaybackTargetPicker?: () => void }
type AudioSessionNavigator = Navigator & { audioSession?: { type: string } }

// Tells iOS (16.4+) that this is music: it may play in the background and with the silent switch on.
const audioSession = (navigator as AudioSessionNavigator).audioSession
if (audioSession) audioSession.type = 'playback'

export const canAirPlay = 'webkitShowPlaybackTargetPicker' in HTMLMediaElement.prototype // Safari only

// The sleep timer listens to the playback clock and lowers the sound at the end.
export const onProgress = new Set<() => void>()
let fade = 1
export function setFade(factor: number) {
  fade = factor
  audio.volume = player.volume * fade
}

function createAudio(): HTMLAudioElement {
  const el = new Audio()
  el.addEventListener('timeupdate', () => onProgress.forEach((listener) => listener()))
  if (canAirPlay) document.body.append(el)
  return el
}

// Automatic retries reuse the element (mobile browsers trust the one started by a tap).
// A tap gets a new one: after backgrounding, iOS can leave an element "playing" without sound.
let audio = createAudio()
export const showAirPlay = () => (audio as AirPlayAudio).webkitShowPlaybackTargetPicker?.()

let listeners = new AbortController()
let hls: Hls | null = null
let session = 0 // every connection gets a number; events from older ones are ignored
let retryTimer: number | undefined
let stallTimer: number | undefined
let titleTimer: number | undefined

function teardown() {
  session++
  clearTimeout(retryTimer)
  clearTimeout(stallTimer)
  stallTimer = undefined
  hls?.destroy()
  hls = null
  listeners.abort()
  audio.pause()
  audio.removeAttribute('src')
  audio.load() // drops the network connection
}

function sourceUrl(station: Station): string {
  const mixed = location.protocol === 'https:' && station.url.startsWith('http:')
  // Proxy when the browser would block the stream, or after direct attempts have failed.
  const useProxy = player.proxyAvailable && !isHls(station.url) && (mixed || player.attempt >= 2 && player.attempt % 2 === 0)
  return useProxy ? `/api/stations/${station.id}/stream` : station.url
}

const isHls = (url: string) => /\.m3u8($|\?)/i.test(url)

function watchStall(id: number) {
  if (stallTimer !== undefined) return
  stallTimer = window.setTimeout(() => fail(id), STALL_TIMEOUT)
}

function fail(id: number) {
  if (id !== session || !player.station) return
  teardown()
  if (player.attempt >= RETRY_DELAYS.length) {
    player.state = 'error'
    player.message = 'player.unavailable'
    return
  }
  player.state = 'retrying'
  retryTimer = window.setTimeout(connect, RETRY_DELAYS[player.attempt++])
}

async function connect() {
  const station = player.station
  if (!station) return
  teardown()
  const id = session
  const el = audio
  listeners = new AbortController()
  const options = { signal: listeners.signal }
  el.volume = player.volume * fade
  player.state = player.attempt ? 'retrying' : 'connecting'
  player.message = ''

  el.addEventListener('playing', () => {
    if (id !== session) return
    clearTimeout(stallTimer)
    stallTimer = undefined
    player.state = 'playing'
    player.attempt = 0
  }, options)
  el.addEventListener('waiting', () => {
    if (id !== session) return
    player.state = 'connecting'
    watchStall(id)
  }, options)
  el.addEventListener('error', () => fail(id), options)
  el.addEventListener('ended', () => fail(id), options)
  el.addEventListener('pause', () => { if (id === session && !el.ended) stop() }, options)

  watchStall(id)
  const url = sourceUrl(station)
  // Apple browsers play HLS themselves; this also keeps play() inside the tap.
  const nativeHls = /Apple/.test(navigator.vendor) && !!el.canPlayType('application/vnd.apple.mpegurl')
  if (isHls(url) && !nativeHls) {
    const { default: HlsPlayer } = await import('hls.js')
    if (id !== session) return
    if (HlsPlayer.isSupported()) {
      hls = new HlsPlayer()
      hls.on(HlsPlayer.Events.ERROR, (_, data) => { if (data.fatal) fail(id) })
      hls.loadSource(url)
      hls.attachMedia(el)
    } else el.src = url
  } else el.src = url

  el.play().catch((error: DOMException) => {
    if (id !== session) return
    if (error.name === 'NotAllowedError') {
      stop()
      player.message = 'player.blocked'
    } else if (error.name !== 'AbortError') fail(id)
  })
}

async function pollTitle() {
  const station = player.station
  if (!station || player.state !== 'playing') return
  const result = await api.title(station.id).catch(() => null)
  if (result && player.station?.id === station.id) player.title = result.title
}

export function play(station = player.station) {
  if (!station) return
  if (player.station?.id !== station.id) player.title = ''
  player.station = station
  player.attempt = 0
  save('last', station.id)
  // In the background (lock screen buttons) a new element would not be allowed to start.
  if (!document.hidden) {
    teardown()
    audio.remove()
    audio = createAudio()
  }
  connect()
}

export function stop() {
  teardown()
  player.state = 'idle'
  player.attempt = 0
  player.title = ''
  player.message = ''
}

export const toggle = () => (player.state === 'idle' || player.state === 'error' ? play() : stop())

watch(() => player.volume, (v) => { audio.volume = v * fade; save('volume', v) })
watch(() => [player.state, player.station?.id], () => {
  clearInterval(titleTimer)
  if (player.state !== 'playing') return
  pollTitle()
  titleTimer = window.setInterval(pollTitle, 15000)
})

// Back from the background: if the clock of the stream is not moving, do not pretend to play.
let hiddenAt = 0
document.addEventListener('visibilitychange', () => {
  if (document.hidden) { hiddenAt = Date.now(); return }
  if (player.state !== 'playing' || Date.now() - hiddenAt < 5000) return
  const id = session
  const position = audio.currentTime
  window.setTimeout(() => {
    if (id !== session || document.hidden || player.state !== 'playing' || audio.currentTime > position) return
    stop()
    player.message = 'player.resume'
  }, 3000)
})
