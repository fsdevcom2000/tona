<script setup lang="ts">
import { t } from '../i18n'
import { sleep, sleepClock } from '../sleep'
import Icon from './Icon.vue'
</script>

<template>
  <button type="button" class="icon sleep-button" :class="{ on: sleep.left }" :aria-label="t('sleep.title')" :title="t('sleep.title')">
    <Icon name="moon" />
    <small v-if="sleep.left">{{ sleepClock() }}</small>
  </button>
</template>
