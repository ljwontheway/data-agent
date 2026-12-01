import { createApp } from 'vue'
import Antd from 'ant-design-vue'
import App from './App.vue'
import router from './router'
import './plugins/echarts'
import './index.css'
import 'ant-design-vue/dist/reset.css'

const app = createApp(App)

app.config.errorHandler = (err, _instance, info) => {
  console.error(`[Vue Error] ${info}:`, err)
}

window.addEventListener('unhandledrejection', (event) => {
  console.error('[Unhandled Promise Rejection]', event.reason)
})

window.addEventListener('error', (event) => {
  console.error('[Global Error]', event.error)
})

app.use(router)
app.use(Antd)

app.mount('#app')
