<script setup lang="ts">
import { computed, watch } from 'vue'
import { useRoute } from 'vue-router'
import AppHeader from './components/app/AppHeader.vue'
import AppSidebar from './components/app/AppSidebar.vue'
import { activeModule, moduleFromPath, sidebarCollapsed } from './stores/ui'

const route = useRoute()
const isLogin = computed(() => route.path === '/login')
const isChat = computed(() => moduleFromPath(route.path) === 'analysis')

watch(() => route.path, (p) => { activeModule.value = moduleFromPath(p) }, { immediate: true })
</script>

<template>
  <router-view v-if="isLogin" />
  <div v-else class="app-shell" :class="{ 'is-collapsed': sidebarCollapsed }">
    <AppHeader />
    <div class="app-body">
      <AppSidebar />
      <main class="app-main" :class="isChat ? 'is-chat' : 'is-workspace'" data-qa="app-main">
        <router-view />
      </main>
    </div>
  </div>
</template>
