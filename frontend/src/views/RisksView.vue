<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { getRiskEvent, getRiskOverview, listRiskEvents, updateRiskEvent } from '../api/client'
import { ruleLabel } from '../components/report/normalize'
import DataTable from '../components/ui/DataTable.vue'
import DetailDrawer from '../components/ui/DetailDrawer.vue'
import EmptyState from '../components/ui/EmptyState.vue'
import ErrorState from '../components/ui/ErrorState.vue'
import FilterBar from '../components/ui/FilterBar.vue'
import LoadingState from '../components/ui/LoadingState.vue'
import PageHeader from '../components/ui/PageHeader.vue'
import StatusBadge from '../components/ui/StatusBadge.vue'
import { useListKeyboardNav } from '../composables/useHotkeys'
import { registerPageCommands } from '../stores/commands'
import { refreshWorkspacePulse, setPageBreadcrumb } from '../stores/context'
import { enterDraft, setInvestigationContext } from '../stores/session'
import { scheduleUndoable, showToast } from '../stores/undo'

const props = defineProps<{ id?: string }>()
const route = useRoute()
const router = useRouter()

const records = ref<any[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const loading = ref(false)
const error = ref('')
const saving = ref('')
const focused = ref<any>(null)
const drawerOpen = ref(false)
const scrollY = ref(0)

const overview = reactive({
  pending_count: 0,
  tracking_count: 0,
  high_count: 0,
  closed_count: 0,
})

const filters = reactive({
  status: '',
  severity: '',
  scenario: '',
  source: '',
  q: '',
})

const STATUS_LABELS: Record<string, string> = {
  pending: '待确认',
  tracking: '跟踪中',
  closed: '已关闭',
}

const hasActiveFilters = computed(
  () => !!(filters.status || filters.severity || filters.scenario || filters.source || filters.q.trim()),
)

const { activeIndex } = useListKeyboardNav(records, {
  enabled: () => !drawerOpen.value,
  onOpen: (row) => openDrawer(row.id),
})

function fmt(ts?: string) {
  if (!ts) return '—'
  const d = new Date(ts.endsWith('Z') ? ts : ts)
  if (Number.isNaN(d.getTime())) return ts
  return d.toLocaleString('zh-CN', { hour12: false, timeZone: 'Asia/Shanghai' })
}

function currentId() {
  return props.id || (typeof route.params.id === 'string' ? route.params.id : '')
}

function resetFilters() {
  filters.status = ''
  filters.severity = ''
  filters.scenario = ''
  filters.source = ''
  filters.q = ''
  load(false)
}

function toggleMetricFilter(kind: 'pending' | 'tracking' | 'high' | 'closed') {
  if (kind === 'high') {
    filters.severity = filters.severity === 'high' ? '' : 'high'
  } else {
    filters.status = filters.status === kind ? '' : kind
  }
  load(false)
}

async function load(keepPage = true) {
  loading.value = true
  error.value = ''
  if (!keepPage) page.value = 1
  try {
    const res = await listRiskEvents({
      status: filters.status || undefined,
      severity: filters.severity || undefined,
      scenario: filters.scenario || undefined,
      source: filters.source || undefined,
      q: filters.q || undefined,
      page: page.value,
      page_size: pageSize.value,
    })
    records.value = res.data?.records || []
    total.value = res.data?.total ?? records.value.length
    const ov = res.data?.overview
    if (ov) Object.assign(overview, ov)
    const rid = currentId()
    if (rid) await openDrawer(rid, false)
    else {
      drawerOpen.value = false
      focused.value = null
    }
  } catch (e: any) {
    error.value = e?.message || '无法读取风险事件'
  } finally {
    loading.value = false
  }
}

async function openDrawer(id: string, pushRoute = true) {
  scrollY.value = document.querySelector('.app-main.is-workspace')?.scrollTop || 0
  try {
    const one = records.value.find((r) => r.id === id)
    focused.value = one || (await getRiskEvent(id)).data
    drawerOpen.value = !!focused.value
    if (focused.value) {
      setPageBreadcrumb([{ label: '风险事件', to: '/risks' }, { label: focused.value.title }])
    }
    if (pushRoute && route.path !== `/risks/${id}`) router.replace(`/risks/${id}`)
  } catch {
    focused.value = null
    drawerOpen.value = false
    error.value = '风险事件不存在或无法读取'
  }
}

function closeDrawer() {
  drawerOpen.value = false
  focused.value = null
  setPageBreadcrumb([{ label: '风险事件' }])
  if (route.path !== '/risks') router.replace('/risks')
  requestAnimationFrame(() => {
    const main = document.querySelector('.app-main.is-workspace') as HTMLElement | null
    if (main) main.scrollTop = scrollY.value
  })
}

function adjustOverviewCount(oldStatus: string, newStatus: string) {
  const key = (s: string) => (s === 'pending' ? 'pending_count' : s === 'tracking' ? 'tracking_count' : s === 'closed' ? 'closed_count' : null)
  const k1 = key(oldStatus)
  const k2 = key(newStatus)
  if (k1 && k1 !== k2) overview[k1] = Math.max(0, Number(overview[k1]) - 1)
  if (k2 && k1 !== k2) overview[k2] = Number(overview[k2]) + 1
}

async function applyStatusChange(row: any, nextStatus: string, withUndo = true) {
  if (!row?.id || row.status === nextStatus) return
  const prevStatus = row.status
  const prevLabel = row.status_label
  const nextLabel = STATUS_LABELS[nextStatus] || nextStatus

  // Optimistic update: instant table, drawer, and overview update
  records.value = records.value.map((r) =>
    r.id === row.id ? { ...r, status: nextStatus, status_label: nextLabel } : r,
  )
  if (focused.value?.id === row.id) {
    focused.value = { ...focused.value, status: nextStatus, status_label: nextLabel }
  }
  adjustOverviewCount(prevStatus, nextStatus)

  saving.value = row.id
  try {
    const res = await updateRiskEvent(row.id, nextStatus)
    const updated = res.data
    records.value = records.value.map((r) => (r.id === row.id ? { ...r, ...updated } : r))
    if (focused.value?.id === row.id) focused.value = { ...focused.value, ...updated }
    getRiskOverview()
      .then((ov) => {
        if (ov.data) Object.assign(overview, ov.data)
      })
      .catch(() => {})
    refreshWorkspacePulse(true).catch(() => {})

    if (withUndo) {
      scheduleUndoable({
        message: `已将「${row.title}」设为${nextLabel}`,
        tone: nextStatus === 'closed' ? 'default' : 'success',
        onUndo: async () => {
          await applyStatusChange({ ...row, status: nextStatus, status_label: nextLabel }, prevStatus, false)
        },
      })
    }
  } catch (e: any) {
    // Rollback on server rejection
    records.value = records.value.map((r) =>
      r.id === row.id ? { ...r, status: prevStatus, status_label: prevLabel } : r,
    )
    if (focused.value?.id === row.id) {
      focused.value = { ...focused.value, status: prevStatus, status_label: prevLabel }
    }
    adjustOverviewCount(nextStatus, prevStatus)
    showToast({
      message: e?.response?.data?.message || e?.message || '更新风险状态失败，已回滚',
      tone: 'danger',
    })
  } finally {
    saving.value = ''
  }
}

function setStatus(row: any, status: string) {
  applyStatusChange(row, status, true)
}

function continueInvestigate(row: any) {
  if (!row) return
  const prompt = [
    `请继续调查风险「${row.title}」。`,
    row.object && row.object !== row.title ? `对象：${row.object}。` : '',
    row.check_item ? `测量项目：${row.check_item}。` : '',
    row.evidence ? `已有证据：${row.evidence}` : '',
    row.id ? `（风险编号 ${row.id}）` : '',
  ].filter(Boolean).join('')
  const obj = row.object_display && row.object_display !== '—'
    ? row.object_display
    : (row.object && row.object !== row.title ? row.object : '')
  if (row.conversation_id) {
    setInvestigationContext({ riskId: row.id, riskTitle: row.title, object: obj, scenario: row.scenario, prompt, conversationId: row.conversation_id })
    router.push({ path: '/', query: { c: row.conversation_id } })
    return
  }
  enterDraft()
  setInvestigationContext({ riskId: row.id, riskTitle: row.title, object: obj, scenario: row.scenario, prompt })
  router.push({ path: '/' })
}

function openSchedule(row: any) {
  if (!row?.schedule_task_id) return
  router.push('/schedules/' + row.schedule_task_id)
}

let unregisterCmds: (() => void) | null = null

onMounted(() => {
  load()
  unregisterCmds = registerPageCommands('risks', () => [
    {
      id: 'risks-pending',
      title: '仅看待确认风险',
      subtitle: `当前待确认 ${overview.pending_count} 项`,
      group: 'context',
      keywords: ['pending', '待确认', '风险'],
      run: () => {
        filters.status = 'pending'
        load(false)
      },
    },
    {
      id: 'risks-high',
      title: '仅看高严重程度风险',
      subtitle: `当前高风险 ${overview.high_count} 项`,
      group: 'context',
      keywords: ['high', '高风险', '严重'],
      run: () => {
        filters.severity = 'high'
        load(false)
      },
    },
    {
      id: 'risks-reset',
      title: '清空风险筛选条件',
      subtitle: '显示全部风险事件',
      group: 'context',
      keywords: ['reset', 'clear', '重置', '清空'],
      run: resetFilters,
    },
  ])
})

onBeforeUnmount(() => {
  unregisterCmds?.()
})

watch(() => [props.id, route.params.id], () => {
  const rid = currentId()
  if (rid) openDrawer(rid, false)
  else if (drawerOpen.value) {
    drawerOpen.value = false
    focused.value = null
  }
})
</script>

<template>
  <section class="page-block" data-qa="risks-page">
    <PageHeader title="风险事件" description="由分析或定时巡检识别出的质量风险。相同风险会更新已有事件，而不是每天重复新建；点击下方指标可直接筛选。" />

    <!-- Self-explanatory interactive metric filter pills -->
    <div class="metric-pills" data-qa="risk-metrics">
      <button
        type="button"
        class="metric-pill is-warn"
        :class="{ on: filters.status === 'pending' }"
        @click="toggleMetricFilter('pending')"
      >
        <span>待确认</span>
        <strong>{{ overview.pending_count }}</strong>
      </button>
      <button
        type="button"
        class="metric-pill"
        :class="{ on: filters.status === 'tracking' }"
        @click="toggleMetricFilter('tracking')"
      >
        <span>跟踪中</span>
        <strong>{{ overview.tracking_count }}</strong>
      </button>
      <button
        type="button"
        class="metric-pill is-danger"
        :class="{ on: filters.severity === 'high' }"
        @click="toggleMetricFilter('high')"
      >
        <span>高风险</span>
        <strong>{{ overview.high_count }}</strong>
      </button>
      <button
        type="button"
        class="metric-pill is-ok"
        :class="{ on: filters.status === 'closed' }"
        @click="toggleMetricFilter('closed')"
      >
        <span>已关闭</span>
        <strong>{{ overview.closed_count }}</strong>
      </button>
    </div>

    <FilterBar>
      <el-select v-model="filters.status" clearable placeholder="状态" style="width: 124px" @change="load(false)">
        <el-option label="待确认" value="pending" />
        <el-option label="跟踪中" value="tracking" />
        <el-option label="已关闭" value="closed" />
      </el-select>
      <el-select v-model="filters.severity" clearable placeholder="严重程度" style="width: 124px" @change="load(false)">
        <el-option label="高" value="high" />
        <el-option label="中" value="medium" />
        <el-option label="低" value="low" />
      </el-select>
      <el-select v-model="filters.scenario" clearable placeholder="场景" style="width: 132px" @change="load(false)">
        <el-option label="LED 封装" value="led" />
        <el-option label="SMT 演示" value="smt" />
      </el-select>
      <el-input v-model="filters.source" clearable placeholder="数据来源" style="width: 150px" @change="load(false)" @keyup.enter="load(false)" />
      <div data-hotkey-search>
        <el-input v-model="filters.q" clearable placeholder="搜索名称 / 对象（按 / 聚焦）" style="width: 220px" @change="load(false)" @keyup.enter="load(false)" />
      </div>
      <button v-if="hasActiveFilters" type="button" class="filter-reset-btn" @click="resetFilters">清空筛选</button>
      <span class="kb-hint"><kbd>J</kbd><kbd>K</kbd> 选择 · <kbd>↵</kbd> 详情</span>
    </FilterBar>

    <ErrorState v-if="error" :text="error" @retry="load()" />
    <LoadingState v-else-if="loading && !records.length" variant="table" text="正在加载风险事件…" />
    <EmptyState
      v-else-if="!records.length"
      :filtered="hasActiveFilters"
      :title="hasActiveFilters ? '没有符合筛选条件的风险' : '当前没有质量风险事件'"
      :text="hasActiveFilters ? '可以尝试放宽状态、严重程度或关键词筛选。' : '在智能分析或自动巡检中发现异常波动或超限时，风险会自动归集到这里。'"
      :action-label="hasActiveFilters ? '' : '发起一次风险扫描'"
      @reset="resetFilters"
      @action="router.push('/')"
    />
    <DataTable v-else :rows="records" :loading="loading" :active-index="activeIndex" @row-click="(row) => openDrawer(row.id)">
      <el-table-column prop="title" label="名称" min-width="180">
        <template #default="{ row }">
          <button class="text-action" type="button" @click.stop="openDrawer(row.id)">{{ row.title }}</button>
        </template>
      </el-table-column>
      <el-table-column label="场景" width="92">
        <template #default="{ row }">{{ row.scenario_label || row.scenario || '—' }}</template>
      </el-table-column>
      <el-table-column label="对象" min-width="110" show-overflow-tooltip>
        <template #default="{ row }">{{ row.object_display || row.object || '—' }}</template>
      </el-table-column>
      <el-table-column label="严重程度" width="88" align="center">
        <template #default="{ row }"><StatusBadge :status="row.severity" :label="row.severity_label" /></template>
      </el-table-column>
      <el-table-column label="状态" width="96" align="center">
        <template #default="{ row }"><StatusBadge :status="row.status" :label="row.status_label" /></template>
      </el-table-column>
      <el-table-column label="数据来源" width="104" show-overflow-tooltip>
        <template #default="{ row }">{{ row.evidence_source || '—' }}</template>
      </el-table-column>
      <el-table-column label="最近发现" width="156">
        <template #default="{ row }">{{ fmt(row.last_seen_at) }}</template>
      </el-table-column>
      <el-table-column label="出现次数" width="84" align="center" prop="occurrence_count" />
      <el-table-column label="操作" width="150" fixed="right" align="center">
        <template #default="{ row }">
          <el-button link type="primary" @click.stop="continueInvestigate(row)">AI 调查</el-button>
          <el-button v-if="row.status === 'pending'" link type="warning" @click.stop="setStatus(row, 'tracking')">跟踪</el-button>
          <el-button v-else-if="row.status !== 'closed'" link type="info" @click.stop="setStatus(row, 'closed')">关闭</el-button>
          <el-button v-else link type="info" @click.stop="openDrawer(row.id)">详情</el-button>
        </template>
      </el-table-column>
    </DataTable>
    <div style="display:flex;justify-content:flex-end;padding:12px 0 0">
      <el-pagination
        v-if="total > pageSize"
        background
        layout="total, prev, pager, next"
        :total="total"
        :page-size="pageSize"
        :current-page="page"
        @current-change="(p: number) => { page = p; load() }"
      />
    </div>

    <DetailDrawer :open="drawerOpen" :title="focused?.title || '风险详情'" @close="closeDrawer">
      <template v-if="focused">
        <p class="doc-kicker">
          <StatusBadge :status="focused.status" :label="focused.status_label" />
          · {{ focused.kind }} · 严重程度 {{ focused.severity_label }}
        </p>
        <div class="doc-actions">
          <el-button
            type="primary"
            data-qa="continue-investigate"
            @click="continueInvestigate(focused)"
          >继续 AI 调查</el-button>
          <el-button
            v-if="focused.status !== 'tracking'"
            :disabled="saving === focused.id"
            data-qa="status-tracking"
            @click="setStatus(focused, 'tracking')"
          >确认并跟踪</el-button>
          <el-button
            v-if="focused.status !== 'closed'"
            :disabled="saving === focused.id"
            data-qa="status-closed"
            @click="setStatus(focused, 'closed')"
          >关闭风险</el-button>
          <el-button
            v-if="focused.status === 'closed'"
            :disabled="saving === focused.id"
            @click="setStatus(focused, 'pending')"
          >重新打开</el-button>
          <el-button v-if="focused.schedule_task_id" data-qa="open-schedule" @click="openSchedule(focused)">查看巡检任务</el-button>
          <el-button v-if="focused.analysis_id" data-qa="open-report" @click="router.push('/analysis/' + focused.analysis_id)">查看关联报告</el-button>
        </div>
        <section>
          <h3 class="section-title">基本信息</h3>
          <dl class="doc-fields">
            <div><dt>场景</dt><dd>{{ focused.scenario_label || focused.scenario || '—' }}</dd></div>
            <div><dt>风险对象</dt><dd>{{ focused.object_display || focused.object || '—' }}</dd></div>
            <div><dt>测量项目</dt><dd>{{ ruleLabel(focused.check_item) || '—' }}</dd></div>
            <div><dt>规则类型</dt><dd>{{ ruleLabel(focused.rule_label) || '—' }}</dd></div>
            <div><dt>数据来源</dt><dd>{{ focused.evidence_source || '—' }}</dd></div>
            <div><dt>发现时间</dt><dd>{{ fmt(focused.first_seen_at) }}</dd></div>
            <div><dt>最近更新</dt><dd>{{ fmt(focused.last_seen_at) }}</dd></div>
            <div><dt>出现次数</dt><dd>{{ focused.occurrence_count ?? '—' }}</dd></div>
          </dl>
        </section>
        <section>
          <h3 class="section-title">证据</h3>
          <p>{{ focused.evidence || '暂无证据摘要。' }}</p>
        </section>
        <section v-if="focused.details">
          <h3 class="section-title">AI 分析</h3>
          <p v-if="focused.details.phenomenon">{{ focused.details.phenomenon }}</p>
          <p v-if="focused.details.cause || focused.details.possible_causes"><strong>可能原因：</strong>{{ focused.details.cause || focused.details.possible_causes }}</p>
          <p v-if="focused.details.suggestion || focused.details.recommended_checks"><strong>建议核查：</strong>{{ focused.details.suggestion || focused.details.recommended_checks }}</p>
        </section>
        <section>
          <h3 class="section-title">历史</h3>
          <p>首次发现于 {{ fmt(focused.first_seen_at) }}，之后共出现 {{ focused.occurrence_count }} 次，最近一次为 {{ focused.relation_label || '—' }}。</p>
          <p v-if="!focused.conversation_id" class="note">没有关联的分析会话。继续调查将开启新的分析草稿，不会预先写库。</p>
        </section>
      </template>
    </DetailDrawer>
  </section>
</template>

<style scoped>
.section-title { margin: 20px 0 8px; font-size: 16px; font-weight: 650; }
.text-action { border: 0; background: none; padding: 0; color: var(--brand, #163a5f); font-weight: 600; text-align: left; line-height: 1.45; }
.note { color: var(--muted); font-size: 13px; }
</style>
