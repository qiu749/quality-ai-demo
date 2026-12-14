<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ChatDotRound, Clock, Collection, Fold, Expand, MagicStick, Memo, Plus, Setting, Warning } from '@element-plus/icons-vue'
import { authEnabled, authenticated, authLoaded, canOpenAdminConsole } from '../../stores/auth'
import { runningAnalysisCount, workspacePulse } from '../../stores/context'
import {
  conversations,
  currentId,
  draftSession,
  enterDraft,
  isDraft,
  refreshConversations,
  removeConversationOptimistic,
  renameCurrent,
  sessionReady,
} from '../../stores/session'
import {
  activeModule,
  closeMobileSidebar,
  isMobileViewport,
  mobileSidebarOpen,
  moduleFromPath,
  pathForModule,
  sidebarCollapsed,
  toggleSidebar,
  type ModuleId,
} from '../../stores/ui'
import { scheduleUndoable, showToast } from '../../stores/undo'

const router = useRouter()
const route = useRoute()
const editingId = ref('')
const draftTitle = ref('')
const menuId = ref('')
const historyQuery = ref('')
const renameInputRef = ref<HTMLInputElement[] | null>(null)

const BASE_NAV: Array<{ id: ModuleId; label: string; icon: any; path: string; shortcut: string }> = [
  { id: 'analysis', label: '智能分析', icon: ChatDotRound, path: '/', shortcut: 'G A' },
  { id: 'risks', label: '风险事件', icon: Warning, path: '/risks', shortcut: 'G R' },
  { id: 'schedules', label: '自动巡检', icon: Clock, path: '/schedules', shortcut: 'G S' },
  { id: 'knowledge', label: '知识库', icon: Collection, path: '/knowledge', shortcut: 'G K' },
  { id: 'skills', label: '技能库', icon: MagicStick, path: '/skills', shortcut: 'G L' },
  { id: 'memories', label: '长期记忆', icon: Memo, path: '/memories', shortcut: 'G M' },
]

const NAV = computed(() =>
  canOpenAdminConsole.value
    ? [...BASE_NAV, { id: 'admin' as ModuleId, label: '用户与审计', icon: Setting, path: '/admin', shortcut: '' }]
    : BASE_NAV,
)

const filteredConversations = computed(() => {
  const q = historyQuery.value.trim().toLowerCase()
  if (!q) return conversations.value
  return conversations.value.filter((c) => String(c.title || '').toLowerCase().includes(q))
})

const groups = computed(() => groupByDate(filteredConversations.value))

function badgeFor(id: ModuleId): { text: string; tone: 'danger' | 'warn' | 'live' } | null {
  if (id === 'analysis' && runningAnalysisCount.value > 0) {
    return { text: '运行中', tone: 'live' }
  }
  if (id === 'risks' && workspacePulse.pendingRisks > 0) {
    return {
      text: workspacePulse.pendingRisks > 99 ? '99+' : String(workspacePulse.pendingRisks),
      tone: workspacePulse.highRisks > 0 ? 'danger' : 'warn',
    }
  }
  if (id === 'schedules' && workspacePulse.failedRuns > 0) {
    return { text: `${workspacePulse.failedRuns} 异常`, tone: 'danger' }
  }
  return null
}

function onNew() {
  closeMobileSidebar()
  if (isDraft.value) {
    if (route.path !== '/') router.push({ path: '/' })
    return
  }
  enterDraft()
  router.push({ path: '/' })
}

function goModule(id: ModuleId) {
  closeMobileSidebar()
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
  closeMobileSidebar()
  router.push({ path: '/', query: { c: id } })
}

function startRename(item: any) {
  editingId.value = item.id
  draftTitle.value = item.title
  menuId.value = ''
  nextTick(() => {
    const el = Array.isArray(renameInputRef.value) ? renameInputRef.value[0] : (renameInputRef.value as any)
    el?.focus?.()
    el?.select?.()
  })
}

function cancelRename() {
  editingId.value = ''
  draftTitle.value = ''
}

async function commitRename() {
  const id = editingId.value
  const title = draftTitle.value.trim()
  const prevTitle = conversations.value.find((c) => c.id === id)?.title || ''
  editingId.value = ''
  if (!id || !title || title === prevTitle) return
  try {
    await renameCurrent(id, title)
    scheduleUndoable({
      message: `已重命名为「${title}」`,
      duration: 4200,
      onUndo: async () => {
        if (prevTitle) await renameCurrent(id, prevTitle)
      },
    })
  } catch (e: any) {
    showToast({ message: e?.response?.data?.message || '重命名失败，已恢复原标题', tone: 'danger' })
  }
}

function deleteWithUndo(item: any) {
  menuId.value = ''
  const title = item.title || '该会话'
  const handle = removeConversationOptimistic(item.id)
  if (handle.wasActive && route.path === '/') {
    router.replace({ path: '/' })
  }
  scheduleUndoable({
    message: `已删除会话「${title}」`,
    detail: '5 秒内可撤销，撤销后完整恢复记录',
    onUndo: () => {
      handle.restore()
      if (handle.wasActive) {
        router.replace({ path: '/', query: { c: item.id } })
      }
    },
    onCommit: () => handle.commit(),
  })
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
    const raw = row.updated_at || row.created_at || ''
    const d = new Date(raw.endsWith('Z') ? raw : raw + 'Z')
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
  if (!authLoaded.value || (authEnabled.value && !authenticated.value)) return
  try { await refreshConversations() } catch { conversations.value = []; sessionReady.value = true }
})

watch(
  () => [authLoaded.value, authEnabled.value, authenticated.value],
  async ([loaded, enabled, authed]) => {
    if (loaded && (!enabled || authed) && !sessionReady.value) {
      try { await refreshConversations() } catch { conversations.value = []; sessionReady.value = true }
    }
  },
)
onBeforeUnmount(() => document.removeEventListener('click', closeMenu))
</script>

<template>
  <aside
    class="app-sidebar"
    data-qa="session-sidebar"
    :inert="isMobileViewport && !mobileSidebarOpen"
    :aria-hidden="isMobileViewport && !mobileSidebarOpen ? 'true' : undefined"
  >
    <div class="app-sidebar-top">
      <div class="app-sidebar-tools">
        <button
          class="app-icon-btn"
          type="button"
          data-qa="toggle-sidebar"
          :title="isMobileViewport ? '收起导航抽屉' : (sidebarCollapsed ? '展开侧栏 (⌘B)' : '收起侧栏 (⌘B)')"
          @click="toggleSidebar"
        >
          <el-icon><Expand v-if="!isMobileViewport && sidebarCollapsed" /><Fold v-else /></el-icon>
        </button>
      </div>
      <button class="app-new-btn" type="button" data-qa="new-conversation" title="新建分析 (⌘⇧O)" @click="onNew">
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
        :title="item.shortcut ? `${item.label} (${item.shortcut})` : item.label"
        @click="goModule(item.id)"
      >
        <el-icon><component :is="item.icon" /></el-icon>
        <span class="label">{{ item.label }}</span>
        <span
          v-if="badgeFor(item.id)"
          class="nav-badge"
          :class="`is-${badgeFor(item.id)?.tone}`"
        >
          {{ badgeFor(item.id)?.text }}
        </span>
      </button>
    </div>

    <div class="app-sidebar-history" data-qa="session-history">
      <div v-if="conversations.length > 5" class="sidebar-search">
        <input
          v-model="historyQuery"
          type="search"
          placeholder="筛选历史会话…"
          aria-label="筛选历史会话"
        />
      </div>

      <div v-if="draftSession && !currentId" class="app-history-label">草稿</div>
      <button
        v-if="draftSession && !currentId"
        class="app-conv on"
        type="button"
        data-qa="draft-session"
        @click="closeMobileSidebar(); router.push({ path: '/' })"
      >
        <span class="app-conv-title">{{ draftSession.title }}</span>
        <span class="app-conv-meta">尚未发送，不会写入记录</span>
      </button>

      <!-- Polished skeleton loading state -->
      <div v-if="!sessionReady" class="sidebar-skeleton">
        <div v-for="i in 4" :key="i" class="sb-sk-item">
          <span class="sb-sk-line" :style="{ width: `${58 + ((i * 19) % 32)}%` }"></span>
          <span class="sb-sk-sub"></span>
        </div>
      </div>

      <!-- Empty / Filtered empty edge state -->
      <div v-else-if="!groups.length && !draftSession" class="sidebar-empty">
        <template v-if="historyQuery.trim()">
          没有匹配「{{ historyQuery }}」的会话
          <button type="button" class="sb-clear-btn" @click="historyQuery = ''">清空筛选</button>
        </template>
        <template v-else>
          暂无历史分析，发送首条问题后自动归档
        </template>
      </div>

      <template v-else v-for="group in groups" :key="group.label">
        <div class="app-history-label">{{ group.label }}</div>
        <TransitionGroup name="conv-list" tag="div">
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
                ref="renameInputRef"
                class="rename-input"
                v-model="draftTitle"
                @click.stop
                @keydown.enter.prevent="commitRename"
                @keydown.esc.prevent="cancelRename"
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
              <button type="button" class="danger" @click="deleteWithUndo(item)">删除</button>
            </div>
          </div>
        </TransitionGroup>
      </template>
    </div>
  </aside>
</template>
