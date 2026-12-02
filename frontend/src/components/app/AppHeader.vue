<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { getHealth } from '../../api/client'
import { authEnabled, currentUser, doLogout } from '../../stores/auth'

const router = useRouter()
const route = useRoute()
const sourceLabel = ref('正在连接')
const sourceCode = ref('')
const connected = ref(false)
const healthMessage = ref('')
const ready = ref(false)
const checking = ref(false)
let healthTimer: number | null = null

const statusText = computed(() => {
  if (!ready.value) return '正在连接'
  if (!connected.value) return sourceLabel.value || '未连接'
  if (sourceCode.value === 'real') return '已连接 · 真实 MOM'
  return '模拟数据 · 演示'
})

async function checkHealth() {
  if (checking.value) return
  checking.value = true
  try {
    const res = await getHealth()
    sourceCode.value = res.data_source
    sourceLabel.value = res.data_source_label
    connected.value = !!res.data?.provider?.connected
    healthMessage.value = res.data?.provider?.message || res.message || ''
  } catch (e: any) {
    connected.value = false
    sourceCode.value = ''
    sourceLabel.value = '后端未连接'
    healthMessage.value = e?.message || '无法访问服务'
  } finally {
    ready.value = true
    checking.value = false
  }
}

async function onLogout() {
  await doLogout()
  await router.replace('/login')
}

onMounted(() => {
  checkHealth()
  healthTimer = window.setInterval(() => {
    if (!document.hidden) checkHealth()
  }, 30000)
})

onBeforeUnmount(() => {
  if (healthTimer != null) {
    window.clearInterval(healthTimer)
    healthTimer = null
  }
})
</script>

<template>
  <header class="app-header">
    <button class="brand" type="button" @click="router.push('/')">
      <span class="brand-mark" aria-hidden="true"></span>
      <span>Quality AI Copilot</span>
    </button>
    <div class="app-header-right">
      <button
        type="button"
        class="conn conn-btn"
        :class="!connected ? 'is-down' : sourceCode === 'real' ? 'is-real' : 'is-mock'"
        :title="(healthMessage ? `${healthMessage}（点击刷新状态）` : '点击刷新连接状态')"
        @click="checkHealth"
      >
        <i></i>{{ statusText }}
      </button>
      <button
        class="ghost-link"
        type="button"
        :class="{ on: route.path.startsWith('/pull-force') || route.path.startsWith('/detail') }"
        @click="router.push('/pull-force')"
      >ML 预测预警</button>
      <template v-if="authEnabled && currentUser">
        <span class="conn" style="background: var(--soft); color: var(--ink); font-weight: 500">
          {{ currentUser.display_name }} · {{ currentUser.role_label }}
        </span>
        <button class="ghost-link" type="button" @click="onLogout">退出</button>
      </template>
    </div>
  </header>
</template>
