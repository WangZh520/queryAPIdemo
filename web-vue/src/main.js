import { createApp } from 'vue'
import App from './App.vue'
import router from './router'
import './styles/base.css'
import './styles/flow.css'
import './styles/vue.css'

createApp(App).use(router).mount('#app')
