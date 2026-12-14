<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { getHealth } from '../../api/client'
import { authEnabled, currentUser, doLogout } from '../../stores/auth'
import { openCommandPalette, shortcutHelpOpen } from '../../stores/commands'
import {
  healthState,
  pageBreadcrumb,
  runningAnalysisCount,
  runningAnalysisLabel,
} from '../../stores/context'
import { currentId } from '../../stores/session'
import { mobileSidebarOpen, toggleSidebar } from '../../stores/ui'

const router = useRouter()
const route = useRoute()
const checking = ref(false)
const connOpen = ref(false)
let healthTimer: number | null = null

const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/i.test(navigator.platform)
const cmdShortcut = isMac ? '⌘K' : 'Ctrl+K'

const statusText = computed(() => {
  if (!healthState.ready) return '正在连接'
  if (!healthState.connected) return healthState.sourceLabel || '未连接'
  if (healthState.sourceCode === 'real') return '已连接 · 真实 MOM'
  return '模拟数据 · 演示'
})

const modeExplanation = computed(() => {
  if (!healthState.ready) return '正在检查后端服务与数据源连通性…'
  if (!healthState.connected) {
    return '后端服务暂不可达，已加载的历史视图仍可浏览。恢复连接后可重新发起分析。'
  }
  if (healthState.sourceCode === 'real') {
    return '当前直连真实 MOM 生产质量数据库，所有统计、趋势与异常均基于实时产线记录。'
  }
  return '当前处于模拟演示数据源，适合体验完整排查与报告流程；分析结论仅用于功能演示，不代表真实产线状态。'
})

const lastCheckedLabel = computed(() => {
  if (!healthState.lastCheckedAt) return ''
  return new Date(healthState.lastCheckedAt).toLocaleTimeString('zh-CN', { hour12: false })
})

const showRunningChip = computed(
  () => runningAnalysisCount.value > 0 && route.path !== '/',
)

async function checkHealth() {
  if (checking.value) return
  checking.value = true
  try {
    const res = await getHealth()
    healthState.sourceCode = (res.data_source === 'real' ? 'real' : res.data_source ? 'mock' : '') as '' | 'real' | 'mock'
    healthState.sourceLabel = res.data_source_label
    healthState.connected = !!res.data?.provider?.connected
    healthState.message = res.data?.provider?.message || res.message || ''
    healthState.lastCheckedAt = Date.now()
  } catch (e: any) {
    healthState.connected = false
    healthState.sourceCode = ''
    healthState.sourceLabel = '后端未连接'
    healthState.message = e?.message || '无法访问服务'
    healthState.lastCheckedAt = Date.now()
  } finally {
    healthState.ready = true
    checking.value = false
  }
}

function goBackToRunning() {
  if (currentId.value) router.push({ path: '/', query: { c: currentId.value } })
  else router.push('/')
}

async function onLogout() {
  await doLogout()
  await router.replace('/login')
}

function onDocClick(ev: MouseEvent) {
  const target = ev.target as HTMLElement
  if (!target.closest('.conn-wrap')) connOpen.value = false
}

onMounted(() => {
  checkHealth()
  document.addEventListener('click', onDocClick)
  healthTimer = window.setInterval(() => {
    if (!document.hidden) checkHealth()
  }, 30000)
})

onBeforeUnmount(() => {
  document.removeEventListener('click', onDocClick)
  if (healthTimer != null) {
    window.clearInterval(healthTimer)
    healthTimer = null
  }
})
</script>

<template>
  <div class="app-header-wrap">
    <header class="app-header">
      <div class="app-header-left">
        <button
          class="header-menu-btn"
          type="button"
          data-qa="mobile-menu-toggle"
          :aria-label="mobileSidebarOpen ? '收起导航菜单' : '展开导航菜单'"
          :aria-expanded="mobileSidebarOpen"
          @click="toggleSidebar"
        >
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
            <path v-if="mobileSidebarOpen" d="M5 5L15 15M15 5L5 15" stroke-linecap="round" />
            <path v-else d="M3.5 5.5H16.5M3.5 10H16.5M3.5 14.5H16.5" stroke-linecap="round" />
          </svg>
        </button>
        <button class="brand" type="button" @click="router.push('/')">
          <span class="brand-mark" aria-hidden="true"></span>
          <span class="brand-text">Quality AI Copilot</span>
        </button>
        <nav v-if="pageBreadcrumb.length" class="header-crumb" aria-label="当前位置">
          <template v-for="(item, idx) in pageBreadcrumb" :key="idx">
            <span class="crumb-sep" aria-hidden="true">/</span>
            <button
              v-if="item.to"
              type="button"
              class="crumb-link"
              @click="router.push(item.to)"
            >{{ item.label }}</button>
            <span v-else class="crumb-current">{{ item.label }}</span>
          </template>
        </nav>
      </div>

      <button
        type="button"
        class="header-cmd-trigger"
        data-qa="header-cmd-trigger"
        title="打开指令与意图面板"
        @click="openCommandPalette()"
      >
        <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
          <circle cx="9" cy="9" r="6" />
          <path d="M13.5 13.5L17 17" stroke-linecap="round" />
        </svg>
        <span class="cmd-placeholder">搜索指令、会话或直接输入质量问题…</span>
        <kbd>{{ cmdShortcut }}</kbd>
      </button>

      <div class="app-header-right">
        <button
          v-if="showRunningChip"
          type="button"
          class="live-job-chip"
          title="后台有分析正在执行，点击返回查看"
          @click="goBackToRunning"
        >
          <i class="live-dot" aria-hidden="true"></i>
          <span>{{ runningAnalysisLabel || '分析进行中' }}</span>
        </button>

        <div class="conn-wrap">
          <button
            type="button"
            class="conn conn-btn"
            :class="!healthState.connected ? 'is-down' : healthState.sourceCode === 'real' ? 'is-real' : 'is-mock'"
            :aria-expanded="connOpen"
            :aria-label="statusText"
            :title="statusText"
            @click.stop="connOpen = !connOpen"
          >
            <i></i><span class="conn-text">{{ statusText }}</span>
          </button>
          <div v-if="connOpen" class="conn-popover" @click.stop>
            <div class="conn-pop-head">
              <strong>{{ statusText }}</strong>
              <span v-if="lastCheckedLabel" class="conn-pop-time">检查于 {{ lastCheckedLabel }}</span>
            </div>
            <p class="conn-pop-desc">{{ modeExplanation }}</p>
            <p v-if="healthState.message" class="conn-pop-msg">{{ healthState.message }}</p>
            <div class="conn-pop-foot">
              <button type="button" class="conn-pop-refresh" :disabled="checking" @click="checkHealth">
                {{ checking ? '检查中…' : '立即刷新状态' }}
              </button>
            </div>
          </div>
        </div>

        <button
          class="ghost-link"
          type="button"
          :class="{ on: route.path.startsWith('/pull-force') || route.path.startsWith('/detail') }"
          @click="router.push('/pull-force')"
        >ML 预测预警</button>

        <button
          type="button"
          class="header-kbd-btn"
          title="键盘快捷键说明 (?)"
          aria-label="键盘快捷键说明"
          @click="shortcutHelpOpen = true"
        >?</button>

        <template v-if="authEnabled && currentUser">
          <span class="conn user-pill">
            {{ currentUser.display_name }} · {{ currentUser.role_label }}
          </span>
          <button class="ghost-link" type="button" @click="onLogout">退出</button>
        </template>
      </div>
    </header>

    <div v-if="healthState.ready && !healthState.connected" class="offline-strip" role="alert">
      <span>后端服务当前未连接（{{ healthState.message || '网络不可达' }}），新分析暂不可用。</span>
      <button type="button" :disabled="checking" @click="checkHealth">
        {{ checking ? '重连中…' : '重新连接' }}
      </button>
    </div>
  </div>
</template>
