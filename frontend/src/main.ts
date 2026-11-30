import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import { router } from './router'
import { i18n } from './i18n'
import { applyTheme, rememberedTheme } from './theme'
import { blockPageZoom } from './zoom'
import './styles/main.css'

applyTheme(rememberedTheme())
blockPageZoom()
// iOS Safari applies :active, the pressed state of cards and rows, only below a touch listener.
document.addEventListener('touchstart', () => {}, { passive: true })

createApp(App).use(createPinia()).use(router).use(i18n).mount('#app')
