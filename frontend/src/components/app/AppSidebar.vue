<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ChatDotRound, Clock, Collection, Fold, Expand, MagicStick, Memo, Plus, Setting, Warning } from '@element-plus/icons-vue'
import ConfirmDialog from '../ui/ConfirmDialog.vue'
import { canOpenAdminConsole } from '../../stores/auth'
import { activeModule, moduleFromPath, pathForModule, sidebarCollapsed, type ModuleId } from '../../stores/ui'
import {
  conversations,
  currentId,
  draftSession,
  enterDraft,
  isDraft,
  refreshConversations,
  removeConversation,
  renameCurrent,
} from '../../stores/session'

const router = useRouter()
const route = useRoute()
const editingId = ref('')
const draftTitle = ref('')
const menuId = ref('')
const confirmId = ref('')

const BASE_NAV: Array<{ id: ModuleId; label: string; icon: any; path: string }> = [
  { id: 'analysis', label: '智能分析', icon: ChatDotRound, path: '/' },
  { id: 'risks', label: '风险事件', icon: Warning, path: '/risks' },
  { id: 'schedules', label: '自动巡检', icon: Clock, path: '/schedules' },
  { id: 'knowledge', label: '知识库', icon: Collection, path: '/knowledge' },
  { id: 'skills', label: '技能库', icon: MagicStick, path: '/skills' },
  { id: 'memories', label: '长期记忆', icon: Memo, path: '/memories' },
]

const NAV = computed(() =>
  canOpenAdminConsole.value
    ? [...BASE_NAV, { id: 'admin' as ModuleId, label: '用户与审计', icon: Setting, path: '/admin' }]
    : BASE_NAV,
)

const groups = computed(() => groupByDate(conversations.value))

function onNew() {
  if (isDraft.value) {
    if (route.path !== '/') router.push({ path: '/' })
    return
  }
  enterDraft()
  router.push({ path: '/' })
}

function goModule(id: ModuleId) {
  activeModule.value = id
  const path = pathForModule(id)
  if (id === 'analysis') {
    if (currentId.value) router.push({ path: '/', query: { c: currentId.value } })
    else router.push({ path: '/' })
    return
  }
  router.push(path)
}

function onOpen(id: string) {
  menuId.value = ''
  router.push({ path: '/', query: { c: id } })
}

function startRename(item: any) {
  editingId.value = item.id
  draftTitle.value = item.title
  menuId.value = ''
}

async function commitRename() {
  const id = editingId.value
  const title = draftTitle.value.trim()
  editingId.value = ''
  if (!id || !title) return
  await renameCurrent(id, title)
}

function askDelete(id: string) {
  menuId.value = ''
  confirmId.value = id
}

async function confirmDelete() {
  const id = confirmId.value
  confirmId.value = ''
  if (!id) return
  await removeConversation(id)
  if (route.path === '/' ) router.push({ path: '/' })
}

function toggleMenu(id: string, ev?: Event) {
  ev?.stopPropagation()
  menuId.value = menuId.value === id ? '' : id
}

function closeMenu() { menuId.value = '' }

function fmt(ts?: string) {
  if (!ts) return ''
  const d = new Date(ts.endsWith('Z') ? ts : ts + 'Z')
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleString('zh-CN', { hour12: false, timeZone: 'Asia/Shanghai', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

function groupByDate(rows: any[]) {
  const today = new Date()
  const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
  const todayTs = startOfDay(today)
  const buckets: { label: string; items: any[] }[] = [
    { label: '今天', items: [] },
    { label: '昨天', items: [] },
    { label: '本周', items: [] },
    { label: '更早', items: [] },
  ]
  for (const row of rows) {
    const d = new Date((row.updated_at || row.created_at || '').endsWith('Z') ? (row.updated_at || row.created_at) : (row.updated_at || row.created_at || '') + 'Z')
    const ts = Number.isNaN(d.getTime()) ? 0 : startOfDay(d)
    if (ts === todayTs) buckets[0].items.push(row)
    else if (ts === todayTs - 86400000) buckets[1].items.push(row)
    else if (ts > todayTs - 7 * 86400000) buckets[2].items.push(row)
    else buckets[3].items.push(row)
  }
  return buckets.filter((b) => b.items.length)
}

watch(() => route.path, (p) => { activeModule.value = moduleFromPath(p) }, { immediate: true })

onMounted(async () => {
  document.addEventListener('click', closeMenu)
  try { await refreshConversations() } catch { conversations.value = [] }
})
onBeforeUnmount(() => document.removeEventListener('click', closeMenu))
</script>

<template>
  <aside class="app-sidebar" data-qa="session-sidebar">
    <div class="app-sidebar-top">
      <div class="app-sidebar-tools">
        <button
          class="app-icon-btn"
          type="button"
          data-qa="toggle-sidebar"
          :title="sidebarCollapsed ? '展开侧栏' : '收起侧栏'"
          @click="sidebarCollapsed = !sidebarCollapsed"
        >
          <el-icon><Expand v-if="sidebarCollapsed" /><Fold v-else /></el-icon>
        </button>
      </div>
      <button class="app-new-btn" type="button" data-qa="new-conversation" title="新建分析" @click="onNew">
        <el-icon><Plus /></el-icon>
        <span class="label">新建分析</span>
      </button>
      <button
        v-for="item in NAV"
        :key="item.id"
        class="app-nav-btn"
        type="button"
        :data-qa="'nav-' + item.id"
        :class="{ on: activeModule === item.id }"
        :title="item.label"
        @click="goModule(item.id)"
      >
        <el-icon><component :is="item.icon" /></el-icon>
        <span class="label">{{ item.label }}</span>
      </button>
    </div>
    <div class="app-sidebar-history" data-qa="session-history">
      <div v-if="draftSession && !currentId" class="app-history-label">草稿</div>
      <button
        v-if="draftSession && !currentId"
        class="app-conv on"
        type="button"
        data-qa="draft-session"
        @click="router.push({ path: '/' })"
      >
        <span class="app-conv-title">{{ draftSession.title }}</span>
        <span class="app-conv-meta">尚未发送，不会写入记录</span>
      </button>
      <template v-for="group in groups" :key="group.label">
        <div class="app-history-label">{{ group.label }}</div>
        <div
          v-for="item in group.items"
          :key="item.id"
          class="app-conv-item"
          :class="{ open: menuId === item.id, active: currentId === item.id && route.path === '/' }"
        >
          <button
            class="app-conv"
            type="button"
            :class="{ on: currentId === item.id && route.path === '/' }"
            @click="onOpen(item.id)"
          >
            <input
              v-if="editingId === item.id"
              class="rename-input"
              v-model="draftTitle"
              @click.stop
              @keydown.enter="commitRename"
              @blur="commitRename"
            />
            <template v-else>
              <span class="app-conv-title">{{ item.title }}</span>
              <span class="app-conv-meta">{{ fmt(item.updated_at || item.created_at) }}</span>
            </template>
          </button>
          <button class="more app-icon-btn" type="button" title="更多" @click="toggleMenu(item.id, $event)">···</button>
          <div v-if="menuId === item.id" class="app-conv-menu" @click.stop>
            <button type="button" @click="startRename(item)">重命名</button>
            <button type="button" class="danger" @click="askDelete(item.id)">删除</button>
          </div>
        </div>
      </template>
    </div>
    <ConfirmDialog
      :open="!!confirmId"
      title="删除会话"
      message="确定删除该会话？此操作不可恢复。"
      confirm-text="删除"
      danger
      @close="confirmId = ''"
      @confirm="confirmDelete"
    />
  </aside>
</template>
