// Self-hosted fonts (SIL OFL 1.1, licences in public/fonts/): Fraunces for headings and the
// score numbers, Figtree for text. Only the subsets a page uses are loaded.
import '@fontsource-variable/fraunces/soft.css'
import '@fontsource-variable/figtree/wght.css'
import './assets/main.css'

import { createApp } from 'vue'
import { createPinia } from 'pinia'

import App from './App.vue'
import router from './router'

const app = createApp(App)
app.use(createPinia())
app.use(router)
app.mount('#app')
