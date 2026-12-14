import { ref, watch } from 'vue'

const KEY = 'qai.ui.v1'

export type ModuleId = 'analysis' | 'risks' | 'schedules' | 'knowledge' | 'memories' | 'skills' | 'admin' | 'pull-force'

export const MOBILE_BREAKPOINT = 860

export const sidebarCollapsed = ref(false)
export const isMobileViewport = ref(
  typeof window !== 'undefined' ? window.innerWidth <= MOBILE_BREAKPOINT : false,
)
export const mobileSidebarOpen = ref(false)
export const activeModule = ref<ModuleId>('analysis')
export const analysisStatus = ref('')

export function syncMobileViewport() {
  if (typeof window === 'undefined') return
  const mobile = window.innerWidth <= MOBILE_BREAKPOINT
  if (mobile !== isMobileViewport.value) {
    isMobileViewport.value = mobile
    mobileSidebarOpen.value = false
  }
}

export function toggleSidebar() {
  if (isMobileViewport.value) {
    mobileSidebarOpen.value = !mobileSidebarOpen.value
  } else {
    sidebarCollapsed.value = !sidebarCollapsed.value
  }
}

export function closeMobileSidebar() {
  mobileSidebarOpen.value = false
}

function load() {
  try {
    const raw = localStorage.getItem(KEY)
    if (!raw) return
    const data = JSON.parse(raw)
    if (typeof data.sidebarCollapsed === 'boolean') sidebarCollapsed.value = data.sidebarCollapsed
    if (data.activeModule) activeModule.value = data.activeModule
    if (typeof data.analysisStatus === 'string') analysisStatus.value = data.analysisStatus
  } catch {
    /* ignore */
  }
}

function persist() {
  const data = {
    sidebarCollapsed: sidebarCollapsed.value,
    activeModule: activeModule.value,
    analysisStatus: analysisStatus.value,
    activeSessionId: localStorage.getItem('qai.session.active') || '',
  }
  try {
    localStorage.setItem(KEY, JSON.stringify(data))
  } catch {
    /* ignore */
  }
}

load()
watch([sidebarCollapsed, activeModule, analysisStatus], persist)

export function moduleFromPath(path: string): ModuleId {
  if (path.startsWith('/risks')) return 'risks'
  if (path.startsWith('/schedules')) return 'schedules'
  if (path.startsWith('/knowledge')) return 'knowledge'
  if (path.startsWith('/memories')) return 'memories'
  if (path.startsWith('/skills')) return 'skills'
  if (path.startsWith('/admin')) return 'admin'
  if (path.startsWith('/pull-force') || path.startsWith('/detail')) return 'pull-force'
  return 'analysis'
}

export function pathForModule(id: ModuleId) {
  if (id === 'risks') return '/risks'
  if (id === 'schedules') return '/schedules'
  if (id === 'knowledge') return '/knowledge'
  if (id === 'memories') return '/memories'
  if (id === 'skills') return '/skills'
  if (id === 'admin') return '/admin'
  if (id === 'pull-force') return '/pull-force'
  return '/'
}
