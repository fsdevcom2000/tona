import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import pkg from './package.json'

export default defineConfig({
  plugins: [vue()],
  define: { __APP_VERSION__: JSON.stringify(pkg.version) },
  // Older phones: without this the build emits CSS they silently ignore (width<=720px).
  build: { target: ['safari14', 'chrome87', 'firefox78'], cssTarget: ['safari14', 'chrome87', 'firefox78'] },
  server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
})
