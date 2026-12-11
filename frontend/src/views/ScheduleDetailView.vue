<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { getAnalysisJob, getSchedule, getScheduleRun, retryScheduleRun, runSchedule, updateSchedule } from '../api/client'
import ReportRenderer from '../components/report/ReportRenderer.vue'
import ScheduleFormDialog from '../components/ScheduleFormDialog.vue'
import EmptyState from '../components/ui/EmptyState.vue'
import ErrorState from '../components/ui/ErrorState.vue'
import LoadingState from '../components/ui/LoadingState.vue'
import { refreshWorkspacePulse, setPageBreadcrumb } from '../stores/context'
import { scheduleUndoable, showToast } from '../stores/undo'

const props = defineProps<{ id: string }>()
const route = useRoute()
const router = useRouter()

const task = ref<any>(null)
const error = ref('')
const loading = ref(false)
const tab = ref<'latest' | 'history' | 'config' | 'risks'>('latest')
const formOpen = ref(false)
const selectedRun = ref<any>(null)
const selectedOpen = ref(false)
const running = ref(false)
const progress = ref('')
const steps = ref<any[]>([])
const jobError = ref('')
let pollTimer: number | null = null

const TABS = [
  { id: 'latest', label: '最近一次分析' },
  { id: 'history', label: '执行历史' },
  { id: 'config', label: '任务配置' },
  { id: 'risks', label: '关联风险' },
] as const

const latest = computed(() => task.value?.latest_run || task.value?.last_run || null)
const latestReport = computed(() => selectedOpen.value ? selectedRun.value?.report : task.value?.latest_report)
const latestRunView = computed(() => selectedOpen.value ? selectedRun.value : latest.value)
const runs = computed(() => task.value?.runs || [])
const risks = computed(() => task.value?.risks || [])

function fmt(ts?: string) {
  if (!ts) return '—'
  const d = new Date(ts.endsWith('Z') ? ts : ts)
  if (Number.isNaN(d.getTime())) return ts
  return d.toLocaleString('zh-CN', { hour12: false, timeZone: 'Asia/Shanghai' })
}

function stopPoll() {
  if (pollTimer != null) {
    window.clearInterval(pollTimer)
    pollTimer = null
  }
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const res = await getSchedule(props.id)
    task.value = res.data
    if (task.value?.name) {
      setPageBreadcrumb([{ label: '自动巡检', to: '/schedules' }, { label: task.value.name }])
    }
    const current = res.data?.latest_run
    if (current && ['pending', 'running'].includes(current.status) && current.job_id) {
      running.value = true
      startPoll(current.job_id)
    }
  } catch (e: any) {
    error.value = e?.response?.data?.message || e?.message || '无法读取任务详情'
  } finally {
    loading.value = false
  }
}

async function poll(jobId: string) {
  try {
    const res = await getAnalysisJob(jobId)
    if (!res.ok) return
    const job = res.data
    progress.value = job.progress?.message || job.message || ''
    steps.value = job.progress?.calls || job.result?.report?.investigation || job.result?.tool_calls || []
    if (job.status === 'failed') jobError.value = job.error ? `分析失败：${job.error}` : '分析失败，请重试。'
    if (['completed', 'failed', 'cancelled'].includes(job.status)) {
      running.value = false
      stopPoll()
      await load()
    }
  } catch (e: any) {
    jobError.value = e?.message || '无法读取执行进度'
  }
}

function startPoll(jobId: string) {
  stopPoll()
  pollTimer = window.setInterval(() => poll(jobId), 800)
  poll(jobId)
}

async function runNow() {
  if (running.value) return
  running.value = true
  progress.value = '正在开始分析'
  steps.value = []
  jobError.value = ''
  tab.value = 'latest'
  selectedOpen.value = false
  try {
    const res = await runSchedule(props.id)
    if (!res.ok) {
      running.value = false
      jobError.value = res.message || '无法立即执行'
      return
    }
    const jobId = res.data?.job?.job_id
    if (jobId) startPoll(jobId)
    else {
      running.value = false
      await load()
    }
  } catch (e: any) {
    running.value = false
    jobError.value = e?.response?.data?.message || e?.message || '无法立即执行'
  }
}

async function retry(run: any) {
  selectedOpen.value = false
  running.value = true
  progress.value = '正在重新执行'
  jobError.value = ''
  tab.value = 'latest'
  try {
    const res = await retryScheduleRun(props.id, run.id)
    if (!res.ok) {
      running.value = false
      jobError.value = res.message || '无法重试'
      return
    }
    const jobId = res.data?.job?.job_id
    if (jobId) startPoll(jobId)
  } catch (e: any) {
    running.value = false
    jobError.value = e?.response?.data?.message || e?.message || '无法重试'
  }
}

async function toggle(withUndo = true) {
  if (!task.value) return
  const prevEnabled = !!task.value.enabled
  const nextEnabled = !prevEnabled
  task.value.enabled = nextEnabled
  task.value.task_status_label = nextEnabled ? '已启用' : '已暂停'
  try {
    await updateSchedule(props.id, { enabled: nextEnabled })
    refreshWorkspacePulse(true).catch(() => {})
    if (withUndo) {
      scheduleUndoable({
        message: nextEnabled ? `已恢复巡检任务「${task.value.name}」` : `已暂停巡检任务「${task.value.name}」`,
        onUndo: () => toggle(false),
      })
    }
  } catch (e: any) {
    task.value.enabled = prevEnabled
    task.value.task_status_label = prevEnabled ? '已启用' : '已暂停'
    showToast({ message: e?.response?.data?.message || '状态切换失败，已回滚', tone: 'danger' })
  }
}

async function openRun(run: any) {
  const res = await getScheduleRun(props.id, run.id)
  selectedRun.value = res.data
  selectedOpen.value = true
  tab.value = 'history'
}

function continueInvestigate() {
  const cid = latestRunView.value?.conversation_id || task.value?.conversation_id
  if (cid) router.push({ path: '/', query: { c: cid } })
}

function openRisk(row: any) {
  router.push(`/risks/${row.id}`)
}

watch(
  () => props.id,
  () => {
    selectedOpen.value = false
    selectedRun.value = null
    tab.value = 'latest'
    load()
  },
)

onMounted(() => {
  const t = typeof route.query.tab === 'string' ? route.query.tab : ''
  if (t === 'history' || t === 'config' || t === 'risks' || t === 'latest') tab.value = t
  load()
})
onBeforeUnmount(stopPoll)
</script>

<template>
  <section class="page-block biz-page" data-qa="schedule-detail">
    <button class="text-back" type="button" @click="router.push('/schedules')">← 返回任务列表</button>
    <LoadingState v-if="loading && !task" variant="detail" text="正在加载任务详情…" />
    <ErrorState v-if="error" :text="error" @retry="load" />
    <template v-if="task">
      <div class="page-head">
        <div>
          <h1>{{ task.name }}</h1>
          <p class="task-meta">
            <span class="status-pill" :class="task.enabled ? 'is-on' : 'is-off'">{{ task.task_status_label }}</span>
            <span>{{ task.scenario_label }}</span>
            <span>{{ task.schedule_label }}</span>
            <span>时区 {{ task.timezone || 'Asia/Shanghai' }}</span>
          </p>
        </div>
        <div class="head-actions">
          <button class="btn primary" type="button" data-qa="run-now" :disabled="running" @click="runNow">{{ running ? '正在执行…' : '立即执行' }}</button>
          <button class="btn ghost" type="button" @click="formOpen = true">编辑</button>
          <button class="btn ghost" type="button" @click="toggle()">{{ task.enabled ? '暂停' : '恢复' }}</button>
        </div>
      </div>

      <nav class="text-filters" data-qa="detail-tabs">
        <button v-for="item in TABS" :key="item.id" type="button" :class="{ on: tab === item.id }" @click="tab = item.id; selectedOpen = item.id === 'history' ? selectedOpen : false">{{ item.label }}</button>
      </nav>

      <div v-if="tab === 'latest'" data-qa="tab-latest">
        <div v-if="running" class="progress-card" data-qa="run-progress">
          <div class="progress-head"><strong>正在执行巡检</strong><span>{{ progress }}</span></div>
          <div class="step" v-for="(s, i) in steps" :key="i" :class="i === steps.length - 1 ? 'now' : 'done'">
            <i class="dot"></i>
            <div>{{ s.message || s.reason || s.tool || s.tool_name }}</div>
          </div>
        </div>
        <p v-if="jobError" class="error-text">{{ jobError }}</p>
        <EmptyState
          v-else-if="!running && !latest"
          data-qa="never-run"
          title="该巡检任务尚未执行"
          text="点击立即执行，查看 AI 对当前数据窗口的分析结果与风险识别。"
          action-label="立即执行"
          @action="runNow"
        />
        <template v-else-if="latest && !running">
          <div class="run-meta">
            <div><span>执行时间</span><strong>{{ latest.started_at_shanghai || fmt(latest.started_at) }}</strong></div>
            <div><span>执行耗时</span><strong>{{ latest.duration_label || '—' }}</strong></div>
            <div><span>数据范围</span><strong>{{ latest.window_label || task.window_label || '—' }}</strong></div>
            <div><span>运行状态</span><strong>{{ latest.status_label }}</strong></div>
            <div><span>风险结果</span><strong>{{ latest.risk_result_label || '—' }}</strong></div>
          </div>
          <div class="actions" v-if="latest.conversation_id">
            <button class="btn primary" type="button" data-qa="continue-investigate" @click="continueInvestigate">继续调查</button>
          </div>
          <div v-if="latest.status === 'failed'" class="fail-box" data-qa="run-failed">
            <p class="error-text">{{ latest.error_label || latest.error || '执行失败' }}</p>
            <button class="btn primary" type="button" @click="retry(latest)">重试</button>
          </div>
          <ReportRenderer v-if="latestReport" :result="latestReport" />
        </template>
      </div>

      <div v-else-if="tab === 'history'" data-qa="tab-history">
        <div v-if="selectedOpen && selectedRun" class="history-report">
          <button class="text-back" type="button" @click="selectedOpen = false">← 返回执行历史</button>
          <div class="run-meta">
            <div><span>执行时间</span><strong>{{ selectedRun.started_at_shanghai || fmt(selectedRun.started_at) }}</strong></div>
            <div><span>触发方式</span><strong>{{ selectedRun.trigger_label }}</strong></div>
            <div><span>运行状态</span><strong>{{ selectedRun.status_label }}</strong></div>
            <div><span>执行耗时</span><strong>{{ selectedRun.duration_label || '—' }}</strong></div>
            <div><span>数据范围</span><strong>{{ selectedRun.window_label || '—' }}</strong></div>
            <div><span>新增风险</span><strong>{{ selectedRun.new_risk_count ?? '—' }}</strong></div>
          </div>
          <div class="actions">
            <button class="btn primary" type="button" v-if="selectedRun.conversation_id" @click="router.push({ path: '/', query: { c: selectedRun.conversation_id } })">继续调查</button>
            <button class="btn ghost" type="button" v-if="selectedRun.status === 'failed'" @click="retry(selectedRun)">重试</button>
          </div>
          <p v-if="selectedRun.status === 'failed'" class="error-text">{{ selectedRun.error_label || selectedRun.error }}</p>
          <ReportRenderer v-if="selectedRun.report" :result="selectedRun.report" />
          <details class="details" v-if="selectedRun.logs || selectedRun.error">
            <summary>诊断信息</summary>
            <pre class="diag-pre">{{ JSON.stringify(selectedRun.logs || { error: selectedRun.error }, null, 2) }}</pre>
          </details>
        </div>
        <div v-else class="table-wrap">
          <p v-if="!runs.length" class="empty-state">还没有执行记录。</p>
          <table v-else class="data-table" data-qa="run-table">
            <thead>
              <tr>
                <th>执行时间</th>
                <th>触发方式</th>
                <th>运行状态</th>
                <th>执行耗时</th>
                <th>数据范围</th>
                <th>分析结果摘要</th>
                <th>新增风险</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="run in runs" :key="run.id" @click="openRun(run)">
                <td>{{ run.started_at_shanghai || fmt(run.started_at) }}</td>
                <td>{{ run.trigger_label }}</td>
                <td>{{ run.status_label }}</td>
                <td>{{ run.duration_label || '—' }}</td>
                <td>{{ run.window_label || '—' }}</td>
                <td class="clip">{{ run.summary || run.error_label || '—' }}</td>
                <td>{{ run.new_risk_count ?? '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div v-else-if="tab === 'config'" class="config-card" data-qa="tab-config">
        <dl class="config-grid">
          <div><dt>任务名称</dt><dd>{{ task.name }}</dd></div>
          <div><dt>业务场景</dt><dd>{{ task.scenario_label }}</dd></div>
          <div><dt>AI 分析指令</dt><dd>{{ task.instruction }}</dd></div>
          <div><dt>数据时间范围</dt><dd>{{ task.window_label }}</dd></div>
          <div><dt>执行频率</dt><dd>{{ task.schedule_label }}</dd></div>
          <div><dt>时区</dt><dd>{{ task.timezone || 'Asia/Shanghai' }}</dd></div>
          <div><dt>风险通知策略</dt><dd>{{ task.notify_policy_label }}</dd></div>
        </dl>
        <p class="note">{{ task.notify_note }}</p>
        <p class="note">{{ task.plan_summary }}</p>
        <button class="btn primary" type="button" @click="formOpen = true">编辑配置</button>
      </div>

      <div v-else data-qa="tab-risks">
        <p v-if="!risks.length" class="empty-state">该任务尚未关联风险事件。巡检发现的风险会进入风险事件中心，相同风险不会重复新建。</p>
        <div class="row-list" data-qa="related-risks">
          <div class="row-head">
            <span>风险</span>
            <span>状态</span>
            <span>关系</span>
            <span>对象</span>
            <span></span>
            <span>严重程度</span>
            <span></span>
          </div>
          <div
            v-for="row in risks"
            :key="row.id"
            class="row-item"
            data-qa="related-risk-row"
            role="button"
            tabindex="0"
            @click="openRisk(row)"
            @keydown.enter="openRisk(row)"
          >
            <strong class="row-title">{{ row.title }}</strong>
            <span>{{ row.status_label }}</span>
            <span>{{ row.relation_label }}</span>
            <span class="clip">{{ row.object || '—' }}</span>
            <span></span>
            <span class="quiet">{{ row.severity === 'high' ? '高' : row.severity === 'low' ? '低' : '中' }}</span>
            <span></span>
          </div>
        </div>
      </div>
    </template>
    <ScheduleFormDialog :open="formOpen" :task="task" @close="formOpen = false" @saved="load()" />
  </section>
</template>
