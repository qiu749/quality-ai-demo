<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { deleteSchedule, listSchedules, runSchedule, updateSchedule } from '../api/client'
import ScheduleFormDialog from '../components/ScheduleFormDialog.vue'
import EmptyState from '../components/ui/EmptyState.vue'
import ErrorState from '../components/ui/ErrorState.vue'
import LoadingState from '../components/ui/LoadingState.vue'
import StatusBadge from '../components/ui/StatusBadge.vue'
import { useListKeyboardNav } from '../composables/useHotkeys'
import { registerPageCommands } from '../stores/commands'
import { pendingScheduleDraft, refreshWorkspacePulse } from '../stores/context'
import { scheduleUndoable, showToast } from '../stores/undo'

const router = useRouter()
const records = ref<any[]>([])
const overview = ref({ enabled_task_count: 0, today_run_count: 0, failed_run_count: 0, open_risk_count: 0 })
const filter = ref('all')
const error = ref('')
const loading = ref(false)
const formOpen = ref(false)
const editing = ref<any | null>(null)
const menuId = ref('')
const runningId = ref('')

const FILTERS = [
  { id: 'all', label: '全部任务' },
  { id: 'enabled', label: '已启用' },
  { id: 'paused', label: '已暂停' },
  { id: 'failed', label: '执行异常' },
]

const visible = computed(() => records.value)

const { activeIndex } = useListKeyboardNav(visible, {
  enabled: () => !formOpen.value,
  onOpen: (row) => openDetail(row),
})

function fmt(ts?: string) {
  if (!ts) return '—'
  const d = new Date(ts.endsWith('Z') ? ts : ts)
  if (Number.isNaN(d.getTime())) return ts
  return d.toLocaleString('zh-CN', { hour12: false, timeZone: 'Asia/Shanghai' })
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const res = await listSchedules(filter.value === 'all' ? {} : { status: filter.value })
    records.value = res.data?.records || []
    if (res.data?.overview) overview.value = res.data.overview
  } catch (e: any) {
    error.value = e?.response?.data?.message || e?.message || '无法读取巡检任务'
  } finally {
    loading.value = false
  }
}

function openCreate(prefill: any = null) {
  editing.value = prefill
  formOpen.value = true
}

function openEdit(row: any) {
  menuId.value = ''
  editing.value = row
  formOpen.value = true
}

function openDetail(row: any) {
  menuId.value = ''
  router.push(`/schedules/${row.id}`)
}

async function toggle(row: any, withUndo = true) {
  menuId.value = ''
  const prevEnabled = !!row.enabled
  const nextEnabled = !prevEnabled
  // Optimistic toggle
  row.enabled = nextEnabled
  row.task_status_label = nextEnabled ? '已启用' : '已暂停'
  overview.value.enabled_task_count = Math.max(0, (overview.value.enabled_task_count || 0) + (nextEnabled ? 1 : -1))
  try {
    await updateSchedule(row.id, { enabled: nextEnabled })
    refreshWorkspacePulse(true).catch(() => {})
    if (withUndo) {
      scheduleUndoable({
        message: nextEnabled ? `已恢复巡检任务「${row.name}」` : `已暂停巡检任务「${row.name}」`,
        onUndo: () => toggle(row, false),
      })
    }
  } catch (e: any) {
    // Rollback
    row.enabled = prevEnabled
    row.task_status_label = prevEnabled ? '已启用' : '已暂停'
    overview.value.enabled_task_count = Math.max(0, (overview.value.enabled_task_count || 0) + (prevEnabled ? 1 : -1))
    showToast({ message: e?.response?.data?.message || '更新任务状态失败，已回滚', tone: 'danger' })
  }
}

async function runNow(row: any) {
  menuId.value = ''
  runningId.value = row.id
  showToast({ message: `正在启动「${row.name}」巡检…`, duration: 2200 })
  try {
    await runSchedule(row.id)
    await load()
    router.push(`/schedules/${row.id}`)
  } catch (e: any) {
    showToast({ message: e?.response?.data?.message || e?.message || '无法立即执行', tone: 'danger' })
  } finally {
    runningId.value = ''
  }
}

function removeWithUndo(row: any) {
  menuId.value = ''
  const idx = records.value.findIndex((r) => r.id === row.id)
  if (idx < 0) return
  const snapshot = records.value[idx]
  const wasEnabled = !!snapshot.enabled
  // Optimistic removal without blocking window.confirm
  records.value = records.value.filter((r) => r.id !== row.id)
  if (wasEnabled) overview.value.enabled_task_count = Math.max(0, (overview.value.enabled_task_count || 0) - 1)

  const restore = () => {
    if (!records.value.some((r) => r.id === snapshot.id)) {
      const next = [...records.value]
      next.splice(Math.min(idx, next.length), 0, snapshot)
      records.value = next
      if (wasEnabled) overview.value.enabled_task_count = (overview.value.enabled_task_count || 0) + 1
    }
  }

  scheduleUndoable({
    message: `已删除巡检任务「${snapshot.name}」`,
    detail: '5 秒内可撤销；确认后历史执行记录将同步清理',
    onUndo: restore,
    onCommit: async () => {
      try {
        await deleteSchedule(snapshot.id)
        refreshWorkspacePulse(true).catch(() => {})
      } catch (e) {
        restore()
        throw e
      }
    },
  })
}

function consumePendingScheduleDraft() {
  const draft = pendingScheduleDraft.value
  if (!draft) return
  pendingScheduleDraft.value = null
  openCreate({
    name: draft.name || '',
    instruction: draft.instruction || '',
    scenario: draft.scenario || 'led',
    window_spec: draft.window_spec || '24h',
  })
}

function onDocClick() {
  menuId.value = ''
}

let unregisterCmds: (() => void) | null = null

watch(pendingScheduleDraft, (val) => {
  if (val) consumePendingScheduleDraft()
})

onMounted(() => {
  load()
  consumePendingScheduleDraft()
  document.addEventListener('click', onDocClick)
  unregisterCmds = registerPageCommands('schedules', () => [
    {
      id: 'sched-create',
      title: '创建新的自动巡检任务',
      subtitle: '配置分析指令、执行频率与 ML 雷达前置触发',
      group: 'context',
      keywords: ['create', 'new', '创建', '新建', '巡检'],
      run: () => openCreate(),
    },
    {
      id: 'sched-failed',
      title: '筛选执行异常的巡检任务',
      subtitle: `当前失败执行 ${overview.value.failed_run_count ?? 0} 次`,
      group: 'context',
      keywords: ['failed', 'error', '失败', '异常'],
      run: () => {
        filter.value = 'failed'
        load()
      },
    },
  ])
})
onBeforeUnmount(() => {
  unregisterCmds?.()
  document.removeEventListener('click', onDocClick)
})
</script>

<template>
  <section class="page-block biz-page" data-qa="schedules-page">
    <div class="page-head">
      <div>
        <h1>自动质量巡检</h1>
        <p>让 AI 按计划或由 ML 风险雷达自动唤醒，持续关注生产质量变化。</p>
      </div>
      <button class="btn primary" type="button" data-qa="create-task" @click="openCreate()">创建任务</button>
    </div>

    <div class="metric-pills" data-qa="schedule-metrics">
      <button
        type="button"
        class="metric-pill is-ok"
        :class="{ on: filter === 'enabled' }"
        @click="filter = filter === 'enabled' ? 'all' : 'enabled'; load()"
      >
        <span>已启用任务</span>
        <strong>{{ overview.enabled_task_count ?? '—' }}</strong>
      </button>
      <span class="metric-pill is-static">
        <span>今日已执行</span>
        <strong>{{ overview.today_run_count ?? '—' }}</strong>
      </span>
      <button
        type="button"
        class="metric-pill is-danger"
        :class="{ on: filter === 'failed' }"
        @click="filter = filter === 'failed' ? 'all' : 'failed'; load()"
      >
        <span>失败执行</span>
        <strong>{{ overview.failed_run_count ?? '—' }}</strong>
      </button>
      <button
        type="button"
        class="metric-pill is-warn"
        @click="router.push('/risks')"
      >
        <span>待关注风险</span>
        <strong>{{ overview.open_risk_count ?? '—' }}</strong>
      </button>
    </div>

    <div class="sched-filter-row">
      <nav class="text-filters" data-qa="schedule-filters">
        <button
          v-for="item in FILTERS"
          :key="item.id"
          type="button"
          :class="{ on: filter === item.id }"
          @click="filter = item.id; load()"
        >{{ item.label }}</button>
      </nav>
      <span class="kb-hint"><kbd>J</kbd><kbd>K</kbd> 选择 · <kbd>↵</kbd> 详情</span>
    </div>

    <ErrorState v-if="error" :text="error" @retry="load" />
    <LoadingState v-else-if="loading && !records.length" variant="table" text="正在加载巡检任务…" />
    <EmptyState
      v-else-if="!visible.length"
      data-qa="schedules-empty"
      :filtered="filter !== 'all'"
      :title="filter !== 'all' ? '当前状态下没有巡检任务' : '还没有自动巡检任务'"
      :text="filter !== 'all' ? '可以切换回「全部任务」查看其他巡检计划。' : '创建一个巡检任务后，AI 会按计划持续分析质量数据并归集新增风险。'"
      :action-label="filter === 'all' ? '创建首个巡检任务' : ''"
      reset-label="查看全部任务"
      @reset="filter = 'all'; load()"
      @action="openCreate()"
    />

    <div class="row-list" v-if="visible.length" data-qa="task-list">
      <div class="row-head task-head">
        <span>任务</span>
        <span>状态</span>
        <span>场景 / 计划</span>
        <span>最近执行</span>
        <span>下次执行</span>
        <span></span>
      </div>
      <TransitionGroup name="conv-list" tag="div">
        <div
          v-for="(row, idx) in visible"
          :key="row.id"
          class="row-item task-row"
          :class="{ 'is-open': menuId === row.id, 'is-active': activeIndex === idx }"
          data-qa="task-card"
          role="button"
          tabindex="0"
          @click="openDetail(row)"
          @keydown.enter="openDetail(row)"
        >
          <div class="row-title-block">
            <strong class="row-title">{{ row.name }}</strong>
            <span class="quiet">
              分析{{ row.window_label || '近期数据' }}
              <template v-if="row.ml_radar_trigger"> · ML 雷达触发(≥{{ Math.round(row.ml_min_risk_score || 55) }})</template>
            </span>
          </div>
          <span>
            <StatusBadge :status="row.enabled ? 'enabled' : 'paused'" :label="row.task_status_label || (row.enabled ? '已启用' : '已暂停')" />
          </span>
          <span>{{ row.scenario_label || (row.scenario === 'smt' ? 'SMT 演示' : 'LED 封装') }} · {{ row.schedule_label || row.frequency }}</span>
          <span class="clip">
            {{ row.last_run_at_shanghai || fmt(row.last_run_at) }}
            <template v-if="row.last_run_status_label"> · {{ row.last_run_status_label }}</template>
            <template v-if="row.last_risk_result_label"> · {{ row.last_risk_result_label }}</template>
          </span>
          <span>{{ row.enabled ? (row.next_run_time_shanghai || fmt(row.next_run_time)) : '已暂停' }}</span>
          <div class="row-more" @click.stop>
            <button class="icon-btn" type="button" data-qa="task-more" title="更多操作" @click="menuId = menuId === row.id ? '' : row.id">···</button>
            <div v-if="menuId === row.id" class="conv-menu task-menu">
              <button type="button" :disabled="runningId === row.id" @click="runNow(row)">立即执行</button>
              <button type="button" @click="openEdit(row)">编辑</button>
              <button type="button" @click="toggle(row)">{{ row.enabled ? '暂停' : '恢复' }}</button>
              <button type="button" class="danger" @click="removeWithUndo(row)">删除</button>
            </div>
          </div>
        </div>
      </TransitionGroup>
    </div>

    <ScheduleFormDialog
      :open="formOpen"
      :task="editing"
      @close="formOpen = false"
      @saved="load(); refreshWorkspacePulse(true); showToast({ message: editing?.id ? '巡检任务已更新' : '巡检任务已创建', tone: 'success' })"
    />
  </section>
</template>

<style scoped>
.sched-filter-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  border-bottom: 1px solid var(--line);
  margin-bottom: 10px;
}
.sched-filter-row .text-filters {
  border-bottom: 0;
  margin-bottom: 0;
}
</style>
