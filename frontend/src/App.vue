<script setup lang="ts">
import { computed, onMounted, onUnmounted, nextTick, ref, watch, watchEffect } from 'vue'
import { api, type User, type Library, type Source, type Station } from './api'
import AddDialog from './components/AddDialog.vue'
import Brand from './components/Brand.vue'
import PasswordForm from './components/PasswordForm.vue'
import Icon from './components/Icon.vue'
import Modal from './components/Modal.vue'
import SettingsDialog from './components/SettingsDialog.vue'
import ShareDialog from './components/ShareDialog.vue'
import InfoDialog from './components/InfoDialog.vue'
import FilterMenu from './components/FilterMenu.vue'
import { cleanGroup } from './format'
import SleepButton from './components/SleepButton.vue'
import SleepDialog from './components/SleepDialog.vue'
import { cancelSleep } from './sleep'
import RecordDialog from './components/RecordDialog.vue'
import RecordingsPanel from './components/RecordingsPanel.vue'
import { planned, recordings, reloadRecordings, running } from './recordings'
import { sourceIcon } from './sourceIcon'
import UsersPanel from './components/UsersPanel.vue'
import UserMenu from './components/UserMenu.vue'
import PlayerBar from './components/PlayerBar.vue'
import { play, player, stop } from './player'
import { load, save } from './storage'
import { locale, t } from './i18n'

const props = defineProps<{ user: User }>()
const emit = defineEmits<{ logout: [] }>()
const settings = ref(false)
const sharing = ref(false)
const details = ref<Station | null>(null)
const toRecord = ref<Station | null>(null)
const sleeping = ref(false)

// The record button stops the running recording, otherwise it opens the dialog.
async function recordButton() {
  if (!running.value) { toRecord.value = player.station; return }
  try { await api.stopRecording(running.value.id); await reloadRecordings() }
  catch (e) { error.value = (e as Error).message }
}
let recordTimer: number
const changing = ref(false)
const library = ref<Library>({ readOnly: true, proxy: false, sources: [], favorites: [], shared: [], hiddenShares: [] })
const view = ref(load('view', 'all'))
const query = ref('')
const PAGE = 100
const group = ref('')
const favorites = ref<string[]>([])
// Protect a fresh click from being overwritten by a library response requested before it.
let revision = 0
let pending = 0
const adding = ref(false)
const loading = ref(true)
const busy = ref(false)
const error = ref('')

// Common playlists hidden by this user appear only in Settings.
const listed = computed(() => library.value.sources.filter((s) => !s.hidden))
const mine = computed(() => listed.value.filter((s) => s.mine))
const common = computed(() => listed.value.filter((s) => !s.mine))
const hiddenSources = computed(() => library.value.sources.filter((s) => s.hidden))
const count = computed(() => listed.value.reduce((sum, s) => sum + s.count, 0))
const current = computed(() => listed.value.find((s) => s.id === view.value))
const folders = computed(() => listed.value.filter((s) => s.type === 'folder' && s.editable))
const sharedView = (id: number) => `shared:${id}`
const owner = computed(() => library.value.shared.find((o) => sharedView(o.id) === view.value))

async function copyShared(id: number) {
  busy.value = true
  revision++
  try {
    await api.copyFavorites(id)
    view.value = 'favorites' // the shared entry disappears, the stations are here now
    await reload()
  } catch (e) { error.value = (e as Error).message }
  finally { busy.value = false }
}

async function clearFavorites() {
  if (!confirm(t('fav.clearConfirm', { count: favorites.value.length }))) return
  revision++
  pending++
  try {
    await api.clearFavorites()
    favorites.value = []
    if (view.value === 'favorites') await restart()
  } catch (e) { error.value = (e as Error).message }
  finally { pending-- }
}

// The side panel can be folded away; the choice is remembered in this browser.
const collapsed = ref(load('sidebarHidden', false))
function toggleSidebar() {
  collapsed.value = !collapsed.value
  save('sidebarHidden', collapsed.value)
}

// Hiding only changes this user's own list; the owner's sharing stays as it is.
async function hideShared(id: number, hidden: boolean) {
  try {
    await api.hideShared(id, hidden)
    if (hidden && view.value === sharedView(id)) view.value = 'all'
    await reload()
  } catch (e) { error.value = (e as Error).message }
}

async function hideSource(id: string, hidden: boolean) {
  try {
    await api.hideSource(id, hidden)
    if (hidden && view.value === id) view.value = 'all'
    await reload()
  } catch (e) { error.value = (e as Error).message }
}

const number = (n: number) => n.toLocaleString(locale.value)

// Search: always visible on a wide screen, opened by a button on a phone.
const searching = ref(false)
const searchInput = ref<HTMLInputElement>()
const mac = /Mac|iPhone|iPad/.test(navigator.platform)

async function openSearch() {
  if (view.value === 'users' || view.value === 'recordings') view.value = 'all'
  searching.value = true
  await nextTick()
  searchInput.value?.focus()
}

function toggleSearch() {
  if (!searching.value) return openSearch()
  searching.value = false
  query.value = ''
  group.value = ''
}

const shortcut = (e: KeyboardEvent) => {
  if ((e.ctrlKey || e.metaKey) && e.code === 'KeyK') { e.preventDefault(); openSearch() }
}

function show(id: string) {
  if (id === 'users' || id === 'recordings') searching.value = false
  view.value = id
  scroller.value?.scrollTo(0, 0)
}

const subtitle = (s: Station) => cleanGroup(s.group)

const heading = computed(() => owner.value ? t('share.title', { name: owner.value.username })
  : current.value?.name ?? t(view.value === 'favorites' ? 'nav.favorites' : 'nav.all'))

// Only the loaded part of the current view; the server does the filtering.
const items = ref<Station[]>([])
const total = ref(0)
const groups = ref<string[]>([])
const fetching = ref(false)
const scroller = ref<HTMLElement>()
const sentinel = ref<HTMLElement>()
let generation = 0 // answers for an earlier view or search are ignored
let shown = ''

function params(offset: number, limit = PAGE): Record<string, string> {
  return {
    offset: String(offset), limit: String(limit), q: query.value.trim(), group: group.value,
    ...(current.value ? { source: current.value.id } : {}),
    ...(view.value === 'favorites' ? { favorites: 'true' } : {}),
    ...(owner.value ? { favorites_of: String(owner.value.id) } : {}),
  }
}

let stationsRequest: AbortController | undefined

// True when the list on screen is up to date (or no list is shown).
async function fetchPage(offset: number, limit = PAGE): Promise<boolean> {
  stationsRequest?.abort() // whatever was still loading is obsolete now
  if (view.value === 'users' || view.value === 'recordings') return true
  const id = generation
  const request = (stationsRequest = new AbortController())
  let loaded = false
  fetching.value = true
  try {
    const page = await api.stations(params(offset, limit), request.signal)
    if (id !== generation) return false
    loaded = true
    error.value = ''
    items.value = offset ? [...items.value, ...page.items] : page.items
    total.value = page.total
    if (page.groups) groups.value = page.groups
  } catch (e) {
    if (id === generation && !request.signal.aborted) {
      error.value = (e as Error).message
      shown = '' // the next reload tries again
    }
  } finally {
    if (stationsRequest === request) fetching.value = false
  }
  watchEnd() // still on screen? then the observer reports it again
  return loaded
}

function restart() {
  generation++
  items.value = []
  total.value = 0
  scroller.value?.scrollTo(0, 0)
  return fetchPage(0)
}

async function loadMore() {
  if (!fetching.value && items.value.length < total.value) await fetchPage(items.value.length)
}

let observer: IntersectionObserver | undefined
async function watchEnd() {
  await nextTick()
  observer?.disconnect()
  if (!sentinel.value || !scroller.value || error.value) return
  observer = new IntersectionObserver((entries) => { if (entries[0].isIntersecting) loadMore() },
    { root: scroller.value, rootMargin: '600px' })
  observer.observe(sentinel.value)
}

let searchTimer: number
watch(query, () => {
  clearTimeout(searchTimer)
  searchTimer = window.setTimeout(restart, 300)
})
watch(group, restart)
watch(view, (v) => { save('view', v); group.value = ''; groups.value = []; restart() }, { flush: 'post' })

const signature = () => JSON.stringify([
  library.value.sources.map((s) => [s.id, s.rev, s.hidden]),
  view.value === 'favorites' ? [...favorites.value].sort() : null,
  owner.value?.rev,
])

// Only the newest reload may change anything; callers of an older one wait for the newest.
let reloads = 0
let newest: Promise<void> = Promise.resolve()

function reload(): Promise<void> {
  newest = load_(++reloads)
  return newest
}

async function load_(id: number): Promise<void> {
  try {
    const started = revision
    const fresh = await api.library()
    if (id !== reloads) return newest
    library.value = fresh
    if (started === revision && !pending) favorites.value = [...fresh.favorites]
    player.proxyAvailable = fresh.proxy
    await importLocalFavorites()
    if (id !== reloads) return newest
    if (!['all', 'favorites', 'recordings'].includes(view.value) && !current.value && !owner.value && !(view.value === 'users' && props.user.role === 'admin')) view.value = 'all'
    const last = load('last', '')
    if (!player.station && last) {
      const station = await api.station(last).catch(() => null)
      if (id !== reloads) return newest
      player.station ??= station
    }
    error.value = ''
    // Refetch the visible part only when something changed, keeping the loaded length.
    const next = signature()
    if (next !== shown) {
      generation++
      if (await fetchPage(0, Math.min(500, Math.max(PAGE, items.value.length)))) shown = next
      if (id !== reloads) return newest
    }
  } catch (e) {
    if (id !== reloads) return newest
    error.value = (e as Error).message
  }
  loading.value = false
}

let timer: number
const onVisible = () => { if (!document.hidden) reload() } // sync after switching devices
onMounted(() => {
  document.addEventListener('visibilitychange', onVisible)
  window.addEventListener('online', reload)
  document.addEventListener('keydown', shortcut)
  reloadRecordings().catch(() => {})
  // While something is planned or running, follow its state.
  recordTimer = window.setInterval(() => { if (planned.value && !document.hidden) reloadRecordings().catch(() => {}) }, 5000)
  reload()
  timer = window.setInterval(reload, 60_000)
})
onUnmounted(() => {
  clearInterval(timer)
  clearTimeout(searchTimer)
  observer?.disconnect()
  stationsRequest?.abort()
  reloads++ // ignore answers that are still on the way
  document.removeEventListener('visibilitychange', onVisible)
  window.removeEventListener('online', reload)
  document.removeEventListener('keydown', shortcut)
  clearInterval(recordTimer)
  cancelSleep()
  recordings.items = []
  stop()
  player.station = null
  document.title = 'Tona'
})

async function added(source: Source) {
  adding.value = false
  await reload()
  view.value = source.id
}

async function refresh(source: Source) {
  busy.value = true
  try { await api.refresh(source.id); await reload() }
  catch (e) { error.value = (e as Error).message }
  finally { busy.value = false }
}

async function remove(source: Source) {
  if (!confirm(t(source.mine ? 'confirm.own' : 'confirm.source', { name: source.name }))) return
  try {
    await api.remove(source.id)
    if (player.station?.source === source.id) { stop(); player.station = null }
    await reload()
  } catch (e) { error.value = (e as Error).message }
}

async function removeStation(source: Source, station: Station) {
  if (!confirm(t('confirm.station', { name: station.name, folder: source.name }))) return
  try {
    await api.removeStation(source.id, station.id)
    if (station.id === player.station?.id) { stop(); player.station = null }
    await reload()
  } catch (e) { error.value = (e as Error).message }
}

function mark(id: string, on: boolean) {
  favorites.value = favorites.value.filter((f) => f !== id)
  if (on) favorites.value.push(id)
}

async function setFavorite(id: string, on: boolean) {
  revision++
  pending++
  mark(id, on)
  if (!on && view.value === 'favorites' && items.value.some((s) => s.id === id)) {
    items.value = items.value.filter((s) => s.id !== id)
    total.value--
  }
  try { await api.setFavorite(id, on) }
  catch (e) { mark(id, !on); error.value = (e as Error).message }
  finally { pending-- }
}

const toggleFavorite = (station: Station) => setFavorite(station.id, !favorites.value.includes(station.id))

// Earlier versions kept favorites in the browser: move them to the account once.
async function importLocalFavorites() {
  const local = load<string[]>('favorites', [])
  if (!local.length) return
  save('favorites', [])
  for (const id of local) {
    if (await api.station(id).catch(() => null)) await setFavorite(id, true)
  }
}

async function step(delta: number) {
  if (!items.value.length) return
  const i = items.value.findIndex((s) => s.id === player.station?.id)
  if (i < 0) return play(items.value[0])
  let next = i + delta
  if (next >= items.value.length) {
    await loadMore()
    if (next >= items.value.length) next = 0
  }
  if (next >= 0) return play(items.value[next])
  if (items.value.length === total.value) return play(items.value[total.value - 1])
  const last = await api.stations(params(total.value - 1, 1)).catch(() => null)
  if (last?.items[0]) play(last.items[0])
}

watchEffect(() => {
  document.title = player.station && player.state === 'playing' ? `${player.station.name} — Tona` : 'Tona'
  if (!('mediaSession' in navigator)) return
  navigator.mediaSession.metadata = player.station
    ? new MediaMetadata({
        title: player.title || player.station.name,
        artist: player.station.name,
        artwork: player.station.logo ? [{ src: `/api/stations/${player.station.id}/logo` }] : [],
      })
    : null
  navigator.mediaSession.playbackState = player.state === 'idle' || player.state === 'error' ? 'paused' : 'playing'
})
if ('mediaSession' in navigator) {
  navigator.mediaSession.setActionHandler('play', () => play())
  navigator.mediaSession.setActionHandler('pause', stop)
  navigator.mediaSession.setActionHandler('stop', stop)
  navigator.mediaSession.setActionHandler('previoustrack', () => step(-1))
  navigator.mediaSession.setActionHandler('nexttrack', () => step(1))
}

const hideImage = (e: Event) => ((e.target as HTMLElement).style.display = 'none')
</script>

<template>
  <div class="shell" :class="{ collapsed, searching }">
    <header class="topbar" :class="{ searching }">
      <button class="icon side-toggle" :aria-label="t('nav.toggle')" :title="t('nav.toggle')" :aria-expanded="!collapsed" @click="toggleSidebar">
        <Icon name="panel-left" />
      </button>
      <Brand />
      <div v-if="view !== 'users' && view !== 'recordings'" class="searchbar">
        <label class="search">
          <Icon name="search" />
          <input ref="searchInput" v-model="query" type="search" :placeholder="t('list.search')" :aria-label="t('list.search')">
          <kbd>{{ mac ? '⌘K' : 'Ctrl K' }}</kbd>
        </label>
        <select v-if="groups.length" v-model="group" :aria-label="t('list.group')">
          <option value="">{{ t('list.allGroups') }}</option>
          <option v-for="g in groups" :key="g" :value="g">{{ cleanGroup(g) }}</option>
        </select>
      </div>
      <SleepButton class="sleep-top" @click="sleeping = true" />
      <button class="icon search-toggle" :aria-label="t('nav.search')" :aria-expanded="searching" @click="toggleSearch">
        <Icon :name="searching ? 'x' : 'search'" />
      </button>
      <UserMenu :user="user" @profile="changing = true" @settings="settings = true" @users="show('users')" @logout="emit('logout')" />
    </header>

    <div class="body">
      <nav class="sidebar" :aria-label="t('nav.sources')">
        <div class="sources">
          <button :class="{ on: view === 'all' }" @click="show('all')"><Icon name="radio" /><span>{{ t('nav.all') }}</span><small>{{ number(count) }}</small></button>
          <button :class="{ on: view === 'favorites' }" @click="show('favorites')"><Icon name="star" :filled="view === 'favorites'" /><span>{{ t('nav.favorites') }}</span></button>
          <button :class="{ on: view === 'recordings' }" @click="show('recordings')"><Icon name="circle-dot" /><span>{{ t('rec.mine') }}</span><small v-if="recordings.items.length">{{ recordings.items.length }}</small></button>
          <template v-if="library.shared.length">
            <p class="section">{{ t('share.section') }}</p>
            <div v-for="o in library.shared" :key="o.id" class="shared-row">
              <button :class="{ on: view === sharedView(o.id) }" @click="show(sharedView(o.id))">
                <Icon name="share-2" /><span>{{ o.username }}</span><small>{{ number(o.count) }}</small>
              </button>
              <button class="hide-shared" :aria-label="t('share.hide')" :title="t('share.hide')" @click="hideShared(o.id, true)"><Icon name="x" /></button>
            </div>
          </template>
          <template v-if="mine.length">
            <p class="section">{{ t('nav.mine') }}</p>
            <button v-for="s in mine" :key="s.id" :class="{ on: view === s.id }" @click="show(s.id)">
              <Icon :name="sourceIcon(s)" /><span>{{ s.name }}</span><small>{{ s.error ? '!' : number(s.count) }}</small>
            </button>
          </template>
          <p v-if="common.length" class="section">{{ t('nav.common') }}</p>
          <div v-for="s in common" :key="s.id" class="shared-row">
            <button :class="{ on: view === s.id }" @click="show(s.id)">
              <Icon :name="sourceIcon(s)" /><span>{{ s.name }}</span><small>{{ s.error ? '!' : number(s.count) }}</small>
            </button>
            <button class="hide-shared" :aria-label="t('share.hide')" :title="t('share.hide')" @click="hideSource(s.id, true)"><Icon name="x" /></button>
          </div>
        </div>
        <button class="button add" @click="adding = true"><Icon name="plus" />{{ t('common.add') }}</button>
      </nav>

      <main v-if="view === 'users' && user.role === 'admin'">
        <UsersPanel :me="user" />
      </main>
      <main v-else-if="view === 'recordings'">
        <RecordingsPanel />
      </main>
      <main v-else ref="scroller">
        <div class="titlebar">
          <h2>{{ heading }}</h2>
          <span class="badge">{{ t('list.count', { count: number(total) }) }}</span>
          <button v-if="current && !current.mine" class="button small" @click="hideSource(current.id, true)"><Icon name="x" />{{ t('share.hide') }}</button>
          <template v-if="current?.editable">
            <button v-if="current.type === 'playlist' && current.url" class="icon" :disabled="busy" :aria-label="t('list.refresh')" :title="t('list.refresh')" @click="refresh(current)"><Icon name="refresh-cw" /></button>
            <button class="icon" :aria-label="t('common.delete')" :title="t('common.delete')" @click="remove(current)"><Icon name="trash-2" /></button>
          </template>
          <button v-if="view === 'favorites'" class="button small" @click="sharing = true"><Icon name="share-2" />{{ t('share.button') }}</button>
          <button v-if="view === 'favorites'" class="button small" :disabled="!favorites.length" @click="clearFavorites"><Icon name="trash-2" />{{ t('fav.clear') }}</button>
          <button v-if="owner" class="button small" @click="hideShared(owner.id, true)"><Icon name="x" />{{ t('share.hide') }}</button>
          <button v-if="owner" class="button small" :disabled="busy || !total" @click="copyShared(owner.id)"><Icon name="plus" />{{ t('share.copy') }}</button>
          <div class="chips">
            <button v-if="group" class="chip on picked" @click="group = ''"><span>{{ cleanGroup(group) }}</span><Icon name="x" /></button>
            <button class="chip shared-chip" @click="show('recordings')"><Icon name="circle-dot" /><span>{{ t('rec.mine') }}</span></button>
            <button v-if="player.station && player.state === 'idle'" class="chip" @click="play()"><Icon name="history" /><span>{{ t('chips.resume') }}</span></button>
            <button v-if="player.station && player.state !== 'idle'" class="chip live" @click="show(player.station.source)"><Icon name="audio-lines" /><span>{{ t('chips.live', { name: player.station.name }) }}</span></button>
            <button v-for="o in library.shared" :key="o.id" class="chip shared-chip" :class="{ on: view === sharedView(o.id) }" @click="show(sharedView(o.id))"><Icon name="share-2" /><span>{{ o.username }}</span></button>
            <button v-for="(s, i) in listed" :key="s.id" class="chip source" :class="{ extra: i >= 5, on: view === s.id }" @click="show(s.id)"><Icon :name="sourceIcon(s)" /><span>{{ s.name }}</span></button>
            <FilterMenu :sources="listed" :shared="library.shared" :groups="groups" :view="view" :group="group" @show="show" @group="group = $event" />
          </div>
        </div>

        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <p v-if="current?.error" class="error">{{ t(`error.${current.error.code}`, current.error.params) }}. {{ t('list.stale') }}</p>
        <p v-if="current?.type === 'playlist' && current.duplicates" class="note">{{ t('list.duplicates', { count: current.duplicates }) }}</p>

        <p v-if="current?.truncated" class="note">{{ t('list.truncated', { count: number(current.truncated) }) }}</p>

        <ul class="stations">
          <li v-for="s in items" :key="s.id" :class="{ on: s.id === player.station?.id }">
            <button class="station" @click="play(s)">
              <span class="logo">
                {{ s.name.slice(0, 1).toUpperCase() }}
                <img v-if="s.logo" :src="`/api/stations/${s.id}/logo`" alt="" loading="lazy" @error="hideImage">
              </span>
              <span class="name"><strong>{{ s.name }}</strong><small>{{ subtitle(s) }}</small></span>
              <span v-if="s.id === player.station?.id && player.state === 'playing'" class="bars" :aria-label="t('list.playing')"><b /><b /><b /></span>
            </button>
            <button class="icon star" :class="{ on: favorites.includes(s.id) }" :aria-pressed="favorites.includes(s.id)" :aria-label="t('list.favorite')" @click="toggleFavorite(s)">
              <Icon name="star" :filled="favorites.includes(s.id)" />
            </button>
            <button v-if="current?.type === 'folder' && current.editable" class="icon" :aria-label="t('list.removeStation', { name: s.name })" :title="t('list.removeStation', { name: s.name })" @click="removeStation(current, s)">
              <Icon name="x" />
            </button>
          </li>
        </ul>
        <button v-if="items.length < total" ref="sentinel" class="button more" :disabled="fetching" @click="error = ''; loadMore()">
          {{ fetching ? t('list.loading') : t('list.more', { shown: items.length, total }) }}
        </button>

        <p v-if="!loading && !fetching && !items.length" class="empty">
          <template v-if="query || group">{{ t('list.notFound') }}</template>
          <template v-else-if="view === 'favorites' || owner">{{ t('list.noFavorites') }}</template>
          <template v-else>{{ t('list.empty') }}</template>
        </p>
      </main>
    </div>

    <PlayerBar :favorite="!!player.station && favorites.includes(player.station.id)" @prev="step(-1)" @next="step(1)" @favorite="player.station && toggleFavorite(player.station)" @info="details = player.station" :can-record="recordings.available" :recording="!!running" @record="recordButton" />

    <nav class="tabbar" :aria-label="t('nav.sources')">
      <button :class="{ on: view === 'all' && !searching }" @click="searching = false; query = ''; show('all')"><Icon name="radio" />{{ t('nav.all') }}</button>
      <button :class="{ on: view === 'favorites' && !searching }" @click="searching = false; query = ''; show('favorites')"><Icon name="star" :filled="view === 'favorites' && !searching" />{{ t('nav.favorites') }}</button>
      <button :class="{ on: searching }" @click="openSearch"><Icon name="search" />{{ t('nav.search') }}</button>
      <button @click="adding = true"><Icon name="plus" />{{ t('common.add') }}</button>
    </nav>
  </div>
  <Modal v-if="changing" :title="t('menu.profile')" @close="changing = false">
    <p class="note">{{ user.username }} · {{ t(`role.${user.role}`) }}</p>
    <PasswordForm @done="changing = false" />
  </Modal>
  <InfoDialog v-if="details" :station="details" :playlist="library.sources.find((s) => s.id === details!.source)?.name ?? ''" @close="details = null" />
  <SleepDialog v-if="sleeping" @close="sleeping = false" />
  <RecordDialog v-if="toRecord" :station="toRecord" :user="user" @close="toRecord = null" />
  <ShareDialog v-if="sharing" @close="sharing = false" />
  <SettingsDialog v-if="settings" :user="user" :hidden="library.hiddenShares" @unhide="hideShared($event, false)" :hidden-sources="hiddenSources" @unhide-source="hideSource($event, false)" @close="settings = false" />
  <AddDialog v-if="adding" :can-share="!library.readOnly" :folders="folders" :folder="current?.type === 'folder' && current.editable ? current.id : ''" @close="adding = false" @added="added" />
</template>
