<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { getHealth } from '../../api/client'

const router = useRouter()
const route = useRoute()
const sourceLabel = ref('正在连接')
const sourceCode = ref('')
const connected = ref(false)
const healthMessage = ref('')
const ready = ref(false)

const statusText = computed(() => {
  if (!ready.value) return '正在连接'
  if (!connected.value) return sourceLabel.value || '未连接'
  if (sourceCode.value === 'real') return '已连接 · 真实 MOM'
  return '模拟数据 · 演示'
})

onMounted(async () => {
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
      <span
        class="conn"
        :class="!connected ? 'is-down' : sourceCode === 'real' ? 'is-real' : 'is-mock'"
        :title="healthMessage"
      >
        <i></i>{{ statusText }}
      </span>
      <button
        class="ghost-link"
        type="button"
        :class="{ on: route.path.startsWith('/pull-force') || route.path.startsWith('/detail') }"
        @click="router.push('/pull-force')"
      >拉力预测</button>
    </div>
  </header>
</template>
