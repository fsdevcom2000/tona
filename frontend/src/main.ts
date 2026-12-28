import { createApp } from 'vue'
import '@fontsource-variable/manrope'
import './style.css'
import Root from './Root.vue'

createApp(Root).mount('#app')
if ('serviceWorker' in navigator && import.meta.env.PROD) navigator.serviceWorker.register('/sw.js')
