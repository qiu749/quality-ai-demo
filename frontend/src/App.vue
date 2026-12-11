<script setup lang="ts">
import { computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppHeader from './components/app/AppHeader.vue'
import AppSidebar from './components/app/AppSidebar.vue'
import CommandPalette from './components/ui/CommandPalette.vue'
import ShortcutHelpModal from './components/ui/ShortcutHelpModal.vue'
import UndoToaster from './components/ui/UndoToaster.vue'
import { useGlobalHotkeys } from './composables/useHotkeys'
import { authEnabled, authenticated, authLoaded } from './stores/auth'
import { refreshWorkspacePulse, setPageBreadcrumb } from './stores/context'
import { activeModule, moduleFromPath, sidebarCollapsed, type ModuleId } from './stores/ui'

const route = useRoute()
const router = useRouter()
const isLogin = computed(() => route.path === '/login')
const isChat = computed(() => moduleFromPath(route.path) === 'analysis')

const MODULE_TITLES: Record<ModuleId, string> = {
  analysis: '智能分析',
  risks: '风险事件',
  schedules: '自动巡检',
  knowledge: '知识库',
  memories: '长期记忆',
  skills: '技能库',
  admin: '用户与审计',
  'pull-force': 'ML 预测预警',
}

useGlobalHotkeys(router)

watch(
  () => route.path,
  (p) => {
    const mod = moduleFromPath(p)
    activeModule.value = mod
    if (mod !== 'analysis' || p.startsWith('/analysis/')) {
      setPageBreadcrumb([{ label: MODULE_TITLES[mod] }])
    } else {
      setPageBreadcrumb([])
    }
  },
  { immediate: true },
)

watch(
  () => [authLoaded.value, isLogin.value, authEnabled.value, authenticated.value],
  ([loaded, onLogin, enabled, authed]) => {
    if (loaded && !onLogin && (!enabled || authed)) {
      refreshWorkspacePulse().catch(() => {})
    }
  },
  { immediate: true },
)
</script>

<template>
  <router-view v-if="isLogin" />
  <div v-else class="app-shell" :class="{ 'is-collapsed': sidebarCollapsed }">
    <AppHeader />
    <div class="app-body">
      <AppSidebar />
      <main class="app-main" :class="isChat ? 'is-chat' : 'is-workspace'" data-qa="app-main">
        <router-view v-slot="{ Component, route: currentRoute }">
          <Transition name="view-fade" mode="out-in">
            <component :is="Component" :key="currentRoute.name || currentRoute.path" />
          </Transition>
        </router-view>
      </main>
    </div>
    <CommandPalette />
    <ShortcutHelpModal />
    <UndoToaster />
  </div>
</template>
