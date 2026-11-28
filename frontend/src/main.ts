import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import router from './router'
import './style.css'

// 显式 import 的 Element Plus 组件，其样式不会被按需插件自动注入，这里手动补
import 'element-plus/theme-chalk/el-message.css'
import 'element-plus/theme-chalk/el-message-box.css'
import 'element-plus/theme-chalk/el-loading.css'

// Element Plus 组件改为按需自动导入（unplugin-vue-components），
// 不再 `app.use(ElementPlus)` + 全量 index.css，首屏体积显著下降。
// 语言包在 App.vue 的 <el-config-provider> 里设置。
const app = createApp(App)
app.use(createPinia())
app.use(router)
app.mount('#app')
