<script setup lang="ts">
import { computed, ref } from 'vue'
import { canAirPlay, player, showAirPlay, toggle } from '../player'
import { t } from '../i18n'
import Icon from './Icon.vue'
import Marquee from './Marquee.vue'

defineProps<{ favorite: boolean; canRecord: boolean; recording: boolean }>()
defineEmits<{ prev: []; next: []; favorite: []; info: []; record: [] }>()

const status = computed(() => ({
  idle: t(player.message || 'player.stopped'),
  connecting: t('player.connecting'),
  playing: player.title || t('player.live'),
  retrying: t('player.retrying', { attempt: player.attempt }),
  error: t(player.message),
})[player.state])
const active = computed(() => !['idle', 'error'].includes(player.state))

let previous = 0.8
function mute() {
  if (player.volume) { previous = player.volume; player.volume = 0 } else player.volume = previous
}

const failedLogo = ref('')
// A live stream has no position: the bars only show that sound is playing.
const bars = Array.from({ length: 56 }, (_, i) => ({
  height: `${25 + Math.round(75 * Math.abs(Math.sin(i * 1.7) * Math.cos(i * 0.45)))}%`,
  animationDelay: `${-((i * 7) % 13) / 10}s`,
}))
</script>

<template>
  <section class="player" :class="player.state">
    <div class="playing-info">
      <span class="logo">
        <Icon name="radio" />
        <img v-if="player.station?.logo && failedLogo !== player.station.id" :src="`/api/stations/${player.station.id}/logo`" alt="" @error="failedLogo = player.station!.id">
      </span>
      <div class="now" aria-live="polite">
        <strong><Marquee :text="player.station?.name ?? t('player.choose')" /></strong>
        <span class="line"><i class="lamp" /><Marquee :text="status" /></span>
      </div>
      <button v-if="player.station" class="icon star" :class="{ on: favorite }" :aria-pressed="favorite" :aria-label="t('list.favorite')" @click="$emit('favorite')">
        <Icon name="star" :filled="favorite" />
      </button>
      <button v-if="player.station" class="icon info-button" :aria-label="t('info.title')" :title="t('info.title')" @click="$emit('info')">
        <Icon name="info" />
      </button>
      <button v-if="recording || (canRecord && player.station)" class="icon record" :class="{ on: recording }" :aria-label="t(recording ? 'rec.stop' : 'rec.record')" :title="t(recording ? 'rec.stop' : 'rec.record')" @click="$emit('record')">
        <Icon :name="recording ? 'square' : 'circle-dot'" :filled="recording" />
      </button>
    </div>
    <div class="transport">
      <div class="controls">
        <button class="icon prev" :aria-label="t('player.prev')" @click="$emit('prev')"><Icon name="skip-back" filled /></button>
        <button class="play" :disabled="!player.station" :aria-label="t(active ? 'player.stop' : 'player.play')" @click="toggle">
          <Icon :name="active ? 'pause' : 'play'" filled />
        </button>
        <button class="icon next" :aria-label="t('player.next')" @click="$emit('next')"><Icon name="skip-forward" filled /></button>
      </div>
      <div class="wave" aria-hidden="true"><i v-for="(bar, i) in bars" :key="i" :style="bar" /></div>
    </div>
    <div class="sound">
      <button class="icon" :aria-label="t(player.volume ? 'player.mute' : 'player.unmute')" @click="mute">
        <Icon :name="player.volume ? 'volume-2' : 'volume-x'" />
      </button>
      <input v-model.number="player.volume" class="volume" type="range" min="0" max="1" step="0.01" :aria-label="t('player.volume')">
      <button v-if="canAirPlay" class="icon" :aria-label="t('player.airplay')" :title="t('player.airplay')" @click="showAirPlay"><Icon name="airplay" /></button>
    </div>
  </section>
</template>
