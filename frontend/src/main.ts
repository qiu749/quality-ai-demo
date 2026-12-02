import { createApp } from 'vue'
import { createRouter, createWebHistory } from 'vue-router'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import 'element-plus/dist/index.css'
import App from './App.vue'
import QualityWorkbench from './views/QualityWorkbench.vue'
import QualityDetail from './views/QualityDetail.vue'
import Workbench from './views/Workbench.vue'
import Detail from './views/Detail.vue'
import RisksView from './views/RisksView.vue'
import SchedulesView from './views/SchedulesView.vue'
import ScheduleDetailView from './views/ScheduleDetailView.vue'
import KnowledgeView from './views/KnowledgeView.vue'
import MemoriesView from './views/MemoriesView.vue'
import SkillsView from './views/SkillsView.vue'
import LoginView from './views/LoginView.vue'
import AdminView from './views/AdminView.vue'
import { api } from './api/client'
import { authEnabled, authenticated, currentUser, initAuth } from './stores/auth'
import './style.css'
import './styles/tokens.css'
import './styles/shell.css'
import './styles/report.css'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'quality', component: QualityWorkbench },
    { path: '/analysis/:id', name: 'analysis', component: QualityDetail, props: true },
    { path: '/pull-force', name: 'pull-force', component: Workbench },
    { path: '/detail/:id', name: 'detail', component: Detail, props: true },
    { path: '/risks', name: 'risks', component: RisksView },
    { path: '/schedules', name: 'schedules', component: SchedulesView },
    { path: '/schedules/:id', name: 'schedule-detail', component: ScheduleDetailView, props: true },
    { path: '/risks/:id', name: 'risk-detail', component: RisksView, props: true },
    { path: '/knowledge', name: 'knowledge', component: KnowledgeView },
    { path: '/knowledge/:id', name: 'knowledge-detail', component: KnowledgeView, props: true },
    { path: '/memories', name: 'memories', component: MemoriesView },
    { path: '/skills', name: 'skills', component: SkillsView },
    { path: '/login', name: 'login', component: LoginView },
    { path: '/admin', name: 'admin', component: AdminView },
  ],
})

router.beforeEach(async (to) => {
  await initAuth()
  if (authEnabled.value) {
    if (!authenticated.value && to.path !== '/login') {
      return { path: '/login', query: { redirect: to.fullPath } }
    }
    if (authenticated.value && currentUser.value?.must_change_password && to.path !== '/login') {
      return { path: '/login' }
    }
    if (authenticated.value && !currentUser.value?.must_change_password && to.path === '/login') {
      return { path: '/' }
    }
  }
  return true
})

api.interceptors.response.use(
  (resp) => resp,
  (err) => {
    if (err?.response?.status === 401 && authEnabled.value && router.currentRoute.value.path !== '/login') {
      authenticated.value = false
      currentUser.value = null
      router.replace({ path: '/login', query: { redirect: router.currentRoute.value.fullPath } })
    }
    return Promise.reject(err)
  },
)

const app = createApp(App)
app.use(router)
app.use(ElementPlus, { locale: zhCn })
app.mount('#app')
