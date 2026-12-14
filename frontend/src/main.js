import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import * as ElementPlusIconsVue from '@element-plus/icons-vue'
import App from './App.vue'
import router from './router'
import './styles/theme.scss'
import 'katex/dist/katex.min.css'
import { installAuxWindowGuard } from './utils/singleWindow'

installAuxWindowGuard()   // 辅助窗口去重：全局只保留一个预览窗口

const app = createApp(App)
for (const [key, comp] of Object.entries(ElementPlusIconsVue)) {
  app.component(key, comp)   // 全局注册图标组件
}
app.use(createPinia()).use(router).use(ElementPlus, { locale: zhCn })
app.mount('#app')
