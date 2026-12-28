<script setup lang="ts">
import githubIcon from 'lucide-static/icons/github.svg?raw'

const version = __APP_VERSION__
const year = 2026
</script>

<template>
  <footer class="site-footer">
    <div class="site-footer-inner">
      <span>© {{ year }} Tona <code>v{{ version }}</code></span>
      <a href="https://github.com/fsdevcom2000/tona" target="_blank" rel="noopener noreferrer">
        <span class="gh" aria-hidden="true" v-html="githubIcon" />GitHub
      </a>
    </div>
  </footer>
</template>
