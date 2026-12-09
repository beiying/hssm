import { createPinia } from 'pinia'
import { createApp } from 'vue'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import 'element-plus/dist/index.css'
import App from './App.vue'
import router from './router'
import { useAuthStore } from './stores/auth'
import { setUnauthorizedHandler } from './api/http'
import './style.css'

const app = createApp(App)
app.use(createPinia())
app.use(router)
app.use(ElementPlus, { locale: zhCn })

setUnauthorizedHandler(() => {
  // 401 = 登录态失效，直接退出登录：必须清掉 Pinia 内存 token——拦截器只清
  // localStorage 时，路由守卫见内存 token 仍非空会把 /login 弹回工作台，
  // 用户到不了登录页（2026-12-09 用户反馈「提示过期却未退出」的根因）
  useAuthStore().logout()
  if (router.currentRoute.value.path !== '/login') {
    void router.push('/login')
  }
})

app.mount('#app')
