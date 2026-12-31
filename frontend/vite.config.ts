import { readFileSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { defineConfig, type Plugin } from 'vite'
import vue from '@vitejs/plugin-vue'
import pkg from './package.json'


const versionedServiceWorker = (): Plugin => ({
  name: 'versioned-service-worker',
  apply: 'build',
  closeBundle() {
    const file = resolve(__dirname, 'dist/sw.js')
    writeFileSync(file, readFileSync(file, 'utf8').replace('__APP_VERSION__', pkg.version))
  },
})

export default defineConfig({
  plugins: [vue(), versionedServiceWorker()],
  define: { __APP_VERSION__: JSON.stringify(pkg.version) },
  // Older phones: without this the build emits CSS they silently ignore (width<=720px).
  build: { target: ['safari14', 'chrome87', 'firefox78'], cssTarget: ['safari14', 'chrome87', 'firefox78'] },
  server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
})
