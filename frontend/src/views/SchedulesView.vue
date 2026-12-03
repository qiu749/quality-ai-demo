<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import { useRouter } from 'vue-router'
import { deleteSchedule, listSchedules, runSchedule, updateSchedule } from '../api/client'
import ScheduleFormDialog from '../components/ScheduleFormDialog.vue'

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

function openCreate() {
  editing.value = null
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

async function toggle(row: any) {
  menuId.value = ''
  await updateSchedule(row.id, { enabled: !row.enabled })
  await load()
}

async function runNow(row: any) {
  menuId.value = ''
  runningId.value = row.id
  try {
    await runSchedule(row.id)
    await load()
    router.push(`/schedules/${row.id}`)
  } catch (e: any) {
    error.value = e?.response?.data?.message || e?.message || '无法立即执行'
  } finally {
    runningId.value = ''
  }
}

async function remove(row: any) {
  menuId.value = ''
  if (!window.confirm(`确定删除任务「${row.name}」？历史执行记录将一并删除。`)) return
  await deleteSchedule(row.id)
  await load()
}

function onDocClick() {
  menuId.value = ''
}

onMounted(() => {
  load()
  document.addEventListener('click', onDocClick)
})
onBeforeUnmount(() => document.removeEventListener('click', onDocClick))
</script>

<template>
  <section class="page-block biz-page" data-qa="schedules-page">
    <div class="page-head">
      <div>
        <h1>自动质量巡检</h1>
        <p>让 AI 持续关注生产质量变化</p>
      </div>
      <button class="btn primary" type="button" data-qa="create-task" @click="openCreate">创建任务</button>
    </div>

    <p class="metric-line" data-qa="schedule-metrics">
      已启用 <strong>{{ overview.enabled_task_count ?? '—' }}</strong> 项任务
      · 今日已执行 <strong>{{ overview.today_run_count ?? '—' }}</strong> 次
      · 失败执行 <strong>{{ overview.failed_run_count ?? '—' }}</strong> 次
      · 待关注风险 <strong>{{ overview.open_risk_count ?? '—' }}</strong>
    </p>

    <nav class="text-filters" data-qa="schedule-filters">
      <button
        v-for="item in FILTERS"
        :key="item.id"
        type="button"
        :class="{ on: filter === item.id }"
        @click="filter = item.id; load()"
      >{{ item.label }}</button>
    </nav>

    <p v-if="error" class="error-text">{{ error }}</p>
    <p v-else-if="loading && !records.length" class="empty-copy">正在加载巡检任务…</p>
    <p v-else-if="!visible.length" class="empty-copy" data-qa="schedules-empty">
      还没有巡检任务。创建一个任务后，AI 会按计划持续分析质量数据。
      <button class="text-action" type="button" @click="openCreate">创建任务</button>
    </p>

    <div class="row-list" v-if="visible.length" data-qa="task-list">
      <div class="row-head task-head">
        <span>任务</span>
        <span>状态</span>
        <span>场景 / 计划</span>
        <span>最近执行</span>
        <span>下次执行</span>
        <span></span>
      </div>
      <div
        v-for="row in visible"
        :key="row.id"
        class="row-item task-row"
        :class="{ 'is-open': menuId === row.id }"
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
        <span>{{ row.task_status_label || (row.enabled ? '已启用' : '已暂停') }}</span>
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
            <button type="button" @click="runNow(row)">立即执行</button>
            <button type="button" @click="openEdit(row)">编辑</button>
            <button type="button" @click="toggle(row)">{{ row.enabled ? '暂停' : '恢复' }}</button>
            <button type="button" class="danger" @click="remove(row)">删除</button>
          </div>
        </div>
      </div>
    </div>

    <ScheduleFormDialog :open="formOpen" :task="editing" @close="formOpen = false" @saved="load()" />
  </section>
</template>
