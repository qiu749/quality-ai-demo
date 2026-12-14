<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import DOMPurify from 'dompurify'
import { marked } from 'marked'
import {
  analyzeQuality,
  cancelAnalysisJob,
  compactConversation,
  getAnalysisJob,
  getConversationContext,
  getRiskDashboard,
  listSkills,
  respondAnalysisJob,
  retryAnalysisJob,
  type RiskDashboardData,
  type RiskDashboardEvent,
  type RiskDashboardSummary,
} from '../api/client'
import HitlPrompt from '../components/HitlPrompt.vue'
import ReportRenderer from '../components/report/ReportRenderer.vue'
import ToolActivity from '../components/ToolActivity.vue'
import LoadingState from '../components/ui/LoadingState.vue'
import RiskTrendPanel from '../components/workbench/RiskTrendPanel.vue'
import { authEnabled, authenticated, authLoaded, canAccessScenario, hasPerm } from '../stores/auth'
import { registerPageCommands } from '../stores/commands'
import {
  currentScene,
  healthState,
  pendingWorkbenchAction,
  refreshWorkspacePulse,
  setPageBreadcrumb,
  setRunningAnalysis,
} from '../stores/context'
import {
  commitDraftIfNeeded,
  conversations,
  currentConversation,
  currentId,
  currentThreadId,
  enterDraft,
  investigationContext,
  openConversation,
  pendingPrompt,
  refreshConversations,
} from '../stores/session'
import { scheduleUndoable, showToast } from '../stores/undo'

type RangeKey = '24h' | '7d' | 'custom'
type JobStatus = '' | 'queued' | 'running' | 'waiting_input' | 'cancelling' | 'completed' | 'failed' | 'cancelled'

const LIVE_STATUSES = ['queued', 'running', 'waiting_input', 'cancelling']

interface Turn {
  id: string
  role: 'user' | 'assistant'
  text: string
  streamingText?: string
  jobId?: string
  status?: JobStatus
  message?: string
  result?: any
  error?: string
  steps?: any[]
  plan?: any
  intentMode?: 'chat' | 'analysis'
  pendingInteraction?: any
  hitlSubmitting?: boolean
  hitlError?: string
}

interface SlashCmd {
  id: string
  cmd: string
  label: string
  desc: string
  run: () => void
}

const LED_SUGGESTIONS = [
  { task: '分析近期生产质量', hint: '看当前窗口的检验状况、覆盖度与主要异常', tag: '全局体检' },
  { task: '识别潜在质量风险', hint: '即使合格率很高，也检查过程漂移与规格裕量', tag: '风险扫描' },
  { task: '对比不同设备质量表现', hint: '按机台横向对比均值、波动与异常频次', tag: '机台对比' },
  { task: '分析拉力、推力质量趋势', hint: '关注金线拉力/推力是否靠近规格下限', tag: '过程趋势' },
]

const SMT_SUGGESTIONS = [
  { task: '分析近 24 小时 SMT 焊接质量概览', hint: '统计 AOI/SPI 检验合格率与主要不良分布', tag: '全局体检' },
  { task: '识别 SMT 产线潜在不良风险', hint: '检查虚焊、桥连、偏位等异常聚集趋势', tag: '风险扫描' },
  { task: '对比不同贴片机与产线质量表现', hint: '定位高不良机台与班次波动差异', tag: '设备对比' },
  { task: '排查异常批次与不良根因线索', hint: '结合工艺参数与知识库快速定位排查方向', tag: '根因线索' },
]

const scene = ref<'led' | 'smt'>(currentScene.value || 'led')
const rangeKey = ref<RangeKey>('7d')
const startTime = ref('')
const endTime = ref('')
const customStart = ref('')
const customEnd = ref('')
const input = ref('')
const draft = ref('')
const rangeOpen = ref(false)
const rangeError = ref('')
const skillOpen = ref(false)
const selectedSkill = ref('')
const planMode = ref(false)
const availableSkills = ref<any[]>([])
const contextStats = ref<any | null>(null)
const compacting = ref(false)
const turns = ref<Turn[]>([])
const activeJobId = ref('')
const activePolls = new Map<string, number>()
const activeStreams = new Map<string, EventSource>()
const threadWrapRef = ref<HTMLElement | null>(null)
const landingScrollRef = ref<HTMLElement | null>(null)
const landingComposerRef = ref<HTMLElement | null>(null)
const landingTextareaRef = ref<HTMLTextAreaElement | null>(null)
const followTextareaRef = ref<HTMLTextAreaElement | null>(null)
const route = useRoute()
const router = useRouter()
const loadingSession = ref(false)
const sending = ref(false)
const skipRestoreFor = ref('')
const turnsCache = new Map<string, Turn[]>()
const jobOwners = new Map<string, { sessionId: string; turnId: string }>()
const showScrollBottom = ref(false)
const slashActiveIdx = ref(0)

// Workbench dashboard state (landing view)
type DashboardStatus = 'loading' | 'ready' | 'forbidden' | 'error'
type KpiKey = 'today_new_count' | 'pending_count' | 'tracking_count' | 'open_high_count'

const dashboardStatus = ref<DashboardStatus>('loading')
const dashboardData = ref<RiskDashboardData | null>(null)
const dashboardError = ref('')
const dashboardRefreshing = ref(false)
const selectedDay = ref<string | null>(null)
const dayEvents = ref<RiskDashboardEvent[]>([])
const dayTotal = ref(0)
const dayHasMore = ref(false)
const dayLoading = ref(false)
const dayError = ref('')
const lastAutoFilledPrompt = ref('')
const appendedRiskSnippet = ref('')
const composerHighlighted = ref(false)
const changedKpis = ref<Partial<Record<KpiKey, boolean>>>({})

let dashboardReqSeq = 0
let dashboardAbort: AbortController | null = null
let dayReqSeq = 0
let dayAbort: AbortController | null = null
let nextRequestEpoch = 0
let latestAppliedEpoch = 0
let latestDayAppliedEpoch = 0
let composerHighlightTimer: number | null = null
let kpiHighlightTimer: number | null = null

const canAccessLed = computed(() => canAccessScenario('led'))
const canAccessSmt = computed(() => canAccessScenario('smt'))
const canReadRisks = computed(() => hasPerm('risk:read'))

const shanghaiDateLabel = computed(() => {
  const raw = dashboardData.value?.today
  try {
    const dt = raw ? new Date(`${raw}T12:00:00+08:00`) : new Date()
    const parts = new Intl.DateTimeFormat('zh-CN', {
      timeZone: 'Asia/Shanghai',
      year: 'numeric',
      month: 'numeric',
      day: 'numeric',
      weekday: 'short',
    }).formatToParts(dt)
    const get = (t: string) => parts.find((p) => p.type === t)?.value || ''
    return `${get('year')}年${get('month')}月${get('day')}日 · ${get('weekday')}`
  } catch {
    return raw || ''
  }
})

const updatedTimeLabel = computed(() => {
  const sh = dashboardData.value?.generated_at_shanghai || ''
  if (sh.length >= 19) return `更新于 ${sh.slice(11, 19)}`
  if (sh.length >= 16) return `更新于 ${sh.slice(11, 16)}`
  return ''
})

const summaryMetrics = computed<RiskDashboardSummary>(() => {
  return (
    dashboardData.value?.summary || {
      today_new_count: 0,
      pending_count: 0,
      tracking_count: 0,
      open_high_count: 0,
      open_count: 0,
      closed_count: 0,
      total_count: 0,
      trend_7d_total: 0,
      trend_30d_total: 0,
    }
  )
})

const priorityEvents = computed<RiskDashboardEvent[]>(() => dashboardData.value?.priority_events || [])
const topPriorityRisk = computed<RiskDashboardEvent | null>(() => priorityEvents.value[0] || null)

const activeFocusRisk = computed<RiskDashboardEvent | null>(() => {
  const ctxId = investigationContext.value?.riskId
  if (ctxId && (!investigationContext.value?.scenario || investigationContext.value.scenario === scene.value)) {
    const hit =
      priorityEvents.value.find((e) => e.id === ctxId) ||
      dayEvents.value.find((e) => e.id === ctxId)
    if (hit) return hit
  }
  return topPriorityRisk.value
})

interface DynamicSuggestion {
  id: string
  label: string
  prompt: string
  risk?: RiskDashboardEvent
}

const dynamicSuggestions = computed<DynamicSuggestion[]>(() => {
  const risk = activeFocusRisk.value
  if (dashboardStatus.value === 'ready' && risk) {
    const obj = risk.object_display && risk.object_display !== '—' ? risk.object_display : ''
    const checkItem = risk.check_item && risk.check_item !== risk.title ? risk.check_item : ''
    const subject = obj || risk.title
    const shortTitle = risk.title.length > 18 ? `${risk.title.slice(0, 18)}…` : risk.title
    const list: DynamicSuggestion[] = []
    if (obj && checkItem) {
      list.push({
        id: `dyn-margin-${risk.id}`,
        label: `核查 ${obj} ${checkItem} 波动与裕量`,
        prompt: `请围绕风险「${risk.title}」，重点核查对象 ${obj} 的 ${checkItem} 近期波动、离群分布及规格裕量。`,
        risk,
      })
    } else {
      list.push({
        id: `dyn-trend-${risk.id}`,
        label: `核查「${subject.length > 14 ? subject.slice(0, 14) + '…' : subject}」近期趋势`,
        prompt: `请围绕风险「${risk.title}」${obj ? `（对象：${obj}）` : ''}，核查近期数据趋势、异常集中时段及样本覆盖情况。`,
        risk,
      })
    }
    list.push({
      id: `dyn-compare-${risk.id}`,
      label: obj ? `对比 ${obj} 与同类对象差异` : '对比同类设备与批次表现',
      prompt: `请对比${obj ? `对象 ${obj}` : `风险「${risk.title}」涉及对象`}与同类机台/批次的质量表现，判断是否为局部工艺或设备偏移。`,
      risk,
    })
    list.push({
      id: `dyn-sop-${risk.id}`,
      label: `对照 SOP 排查「${shortTitle}」`,
      prompt: `请结合工艺知识库与历史案例，针对风险「${risk.title}」${obj ? `（对象：${obj}）` : ''}给出待验证原因与现场核查清单。`,
      risk,
    })
    return list
  }
  if (scene.value === 'smt') {
    return [
      {
        id: 'empty-smt-scan',
        label: '扫描近 24 小时 SMT 潜在漂移',
        prompt: '扫描近 24 小时 SMT 产线焊接检验记录，检查是否存在虚焊、桥连或偏位聚集趋势。',
      },
      {
        id: 'empty-smt-line',
        label: '横向对比各贴片产线合格率',
        prompt: '按产线与设备横向对比近期 SMT 检验合格率及主要不良占比。',
      },
    ]
  }
  return [
    {
      id: 'empty-led-scan',
      label: '扫描近 7 天拉力/推力规格裕量',
      prompt: '扫描近 7 天 LED 封装拉力与推力检验数据，识别接近规格下限或波动放大的潜在风险。',
    },
    {
      id: 'empty-led-equip',
      label: '横向对比焊线/固晶机台表现',
      prompt: '按机台与产品型号横向对比近 7 天拉力、推力均值与离散度。',
    },
  ]
})

const hasUnsyncedRiskPrompt = computed(() => {
  const ctxPrompt = String(investigationContext.value?.prompt || '').trim()
  if (!ctxPrompt) return false
  const cur = input.value.trim()
  return cur.length > 0 && cur !== ctxPrompt && !cur.includes(ctxPrompt)
})

const started = computed(() => turns.value.length > 0)
const lastAssistant = computed(() => [...turns.value].reverse().find((t) => t.role === 'assistant'))
const analyzing = computed(() => LIVE_STATUSES.includes(lastAssistant.value?.status || ''))
const canSend = computed(() => !analyzing.value && !sending.value && !!(draft.value.trim() || (!started.value && input.value.trim())))
const activeSuggestions = computed(() => (scene.value === 'smt' ? SMT_SUGGESTIONS : LED_SUGGESTIONS))

const activeText = computed(() => (started.value ? draft.value : input.value))

// Self-explanatory intent hint when user writes complex multi-part/patrol query
const smartIntentHint = computed<{ label: string; actionLabel: string; run: () => void } | null>(() => {
  const txt = activeText.value.trim()
  if (txt.length < 8 || txt.startsWith('/')) return null
  if (!planMode.value && /(对比|根因|深挖|全面|排查|趋势|为什么|原因)/.test(txt)) {
    return {
      label: '复杂排查建议先看计划',
      actionLabel: '开启规划模式',
      run: () => {
        planMode.value = true
        showToast({ message: '已开启规划模式：将先生成排查计划卡片供确认', duration: 2400 })
      },
    }
  }
  return null
})

// Keyboard-first inline "/" Slash Command Menu
const slashQuery = computed(() => {
  const t = activeText.value
  if (!t.startsWith('/') || t.includes('\n')) return null
  return t.slice(1).trim().toLowerCase()
})

const slashCommands = computed<SlashCmd[]>(() => {
  const base: SlashCmd[] = [
    {
      id: 'plan',
      cmd: '/plan',
      label: planMode.value ? '关闭规划模式' : '开启规划模式',
      desc: '先输出排查计划卡片，审批后再逐步执行',
      run: () => {
        planMode.value = !planMode.value
        showToast({ message: planMode.value ? '已开启规划模式' : '已关闭规划模式', duration: 2200 })
      },
    },
    {
      id: '24h',
      cmd: '/24h',
      label: '数据窗口：近 24 小时',
      desc: '聚焦最近一天的产线波动与异常',
      run: () => {
        applyPreset('24h')
        showToast({ message: '数据窗口已切换为近 24 小时', duration: 2000 })
      },
    },
    {
      id: '7d',
      cmd: '/7d',
      label: '数据窗口：近 7 天',
      desc: '观察一周内的设备趋势与批次漂移',
      run: () => {
        applyPreset('7d')
        showToast({ message: '数据窗口已切换为近 7 天', duration: 2000 })
      },
    },
    {
      id: 'led',
      cmd: '/led',
      label: '场景：LED 封装',
      desc: '切换至 LED 封装质量数据与近 7 天窗口',
      run: () => {
        if (onScene('led')) {
          showToast({ message: '已切换至 LED 封装场景', duration: 2000 })
        }
      },
    },
    {
      id: 'smt',
      cmd: '/smt',
      label: '场景：SMT 演示',
      desc: '切换至 SMT 演示数据与近 24 小时窗口',
      run: () => {
        if (onScene('smt')) {
          showToast({ message: '已切换至 SMT 演示场景', duration: 2000 })
        }
      },
    },
  ]

  if (contextStats.value?.can_compact) {
    base.push({
      id: 'compact',
      cmd: '/compact',
      label: '压缩当前对话上下文',
      desc: '保留最近 2 轮完整内容，更早轮次折叠为滚动摘要',
      run: () => {
        handleManualCompact()
      },
    })
  }

  for (const sk of sceneSkills.value.slice(0, 6)) {
    base.push({
      id: `skill-${sk.name}`,
      cmd: `/skill ${sk.name}`,
      label: `技能：${sk.title || sk.name}`,
      desc: sk.description || '指定按该 SOP 技能流程分析',
      run: () => {
        selectedSkill.value = sk.name
        showToast({ message: `已指定技能「${sk.title || sk.name}」`, duration: 2200 })
      },
    })
  }

  if (selectedSkill.value) {
    base.push({
      id: 'skill-auto',
      cmd: '/skill auto',
      label: '恢复技能：自动匹配',
      desc: '由助手根据提问意图自动选择最合适技能',
      run: () => {
        selectedSkill.value = ''
        showToast({ message: '已恢复自动匹配技能', duration: 2000 })
      },
    })
  }

  return base
})

const filteredSlashCommands = computed(() => {
  if (slashQuery.value === null) return []
  const q = slashQuery.value
  if (!q) return slashCommands.value.slice(0, 8)
  return slashCommands.value
    .filter((c) => `${c.cmd} ${c.label} ${c.desc}`.toLowerCase().includes(q))
    .slice(0, 8)
})

const slashMenuVisible = computed(() => slashQuery.value !== null && filteredSlashCommands.value.length > 0)

watch(filteredSlashCommands, () => {
  slashActiveIdx.value = 0
})

function runSlashCommand(cmd: SlashCmd) {
  if (started.value) draft.value = ''
  else input.value = ''
  cmd.run()
  nextTick(() => {
    ;(started.value ? followTextareaRef.value : landingTextareaRef.value)?.focus()
  })
}

function onComposerKeydown(e: KeyboardEvent, isFollow: boolean) {
  if (slashMenuVisible.value) {
    const len = filteredSlashCommands.value.length
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      slashActiveIdx.value = (slashActiveIdx.value + 1) % len
      return
    }
    if (e.key === 'ArrowUp') {
      e.preventDefault()
      slashActiveIdx.value = (slashActiveIdx.value - 1 + len) % len
      return
    }
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      const hit = filteredSlashCommands.value[slashActiveIdx.value]
      if (hit) runSlashCommand(hit)
      return
    }
    if (e.key === 'Escape') {
      e.preventDefault()
      if (isFollow) draft.value = ''
      else input.value = ''
      return
    }
  }
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
    e.preventDefault()
    if (isFollow) submitFollow()
    else submitLanding()
  }
}

function hasReport(turn?: Turn) {
  if (!turn?.result) return false
  if (turn.result.response_type === 'chat') return false
  const report = turn.result.report
  return !!(report && typeof report === 'object' && Object.keys(report).length > 0)
}

function stripLeakedMarkup(raw: string): string {
  if (!raw || !raw.includes('<')) return raw || ''
  return raw
    .replace(/<tool_calls(?::[\w-]+)?>[\s\S]*?<\/tool_calls(?::[\w-]+)?>/gi, '')
    .replace(/<tool_call(?::[\w-]+)?>[\s\S]*?<\/tool_call(?::[\w-]+)?>/gi, '')
    .replace(/<function_calls?>[\s\S]*?<\/function_calls?>/gi, '')
    .replace(/<invoke\b[^>]*>[\s\S]*?<\/invoke>/gi, '')
    .replace(/<think(?:ing)?>[\s\S]*?<\/think(?:ing)?>/gi, '')
    .replace(/<(?:tool_calls?|function_calls?|think(?:ing)?)(?::[\w-]+)?>[\s\S]*$/i, '')
    .replace(/<\/?(?:tool_calls?|arg_key|arg_value|function_calls?|invoke|think(?:ing)?)(?::[\w-]+)?>/gi, '')
    .replace(/\n{3,}/g, '\n\n')
    .trim()
}

function chatReplyText(turn?: Turn) {
  if (!turn) return ''
  return stripLeakedMarkup(turn.result?.reply || turn.text || '')
}

function chatReplyHtml(turn?: Turn): string {
  const raw = chatReplyText(turn)
  if (!raw) return ''
  const html = marked.parse(raw, { async: false, breaks: true }) as string
  return DOMPurify.sanitize(html)
}

function streamingHtml(turn?: Turn): string {
  const raw = stripLeakedMarkup(turn?.streamingText || '').replace(/^(?:\*\*)?报告标题(?:\*\*)?\s*[:：].*\n+/, '')
  if (!raw.trim()) return ''
  const html = marked.parse(raw, { async: false, breaks: true }) as string
  return DOMPurify.sanitize(html)
}

function onThreadScroll() {
  const el = threadWrapRef.value
  if (!el) return
  showScrollBottom.value = el.scrollHeight - el.scrollTop - el.clientHeight > 180
}

function scrollThreadToBottom(force = false) {
  const el = threadWrapRef.value
  if (!el) return
  const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 180
  if (force || nearBottom) {
    el.scrollTo({ top: el.scrollHeight, behavior: force ? 'smooth' : 'auto' })
    showScrollBottom.value = false
  }
}

function chatKnowledge(turn?: Turn): Array<{ title: string; source_label?: string; page?: number | null }> {
  const list = turn?.result?.knowledge
  if (!Array.isArray(list)) return []
  const seen = new Set<string>()
  const out: Array<{ title: string; source_label?: string; page?: number | null }> = []
  for (const item of list) {
    const title = String(item?.title || item?.rel_path || '').trim()
    if (!title) continue
    const key = `${title}:${item?.page ?? ''}`
    if (seen.has(key)) continue
    seen.add(key)
    out.push({ title, source_label: item?.source_label, page: item?.page })
  }
  return out.slice(0, 5)
}

function recalledMemories(turn?: Turn): Array<{ id: string; category_label?: string; content: string }> {
  const list = turn?.result?.recalled_memories
  if (!Array.isArray(list)) return []
  return list.filter((m) => m && m.content).slice(0, 4)
}

function usedSkills(turn?: Turn): Array<{ name: string; title: string }> {
  const list = turn?.result?.used_skills
  if (!Array.isArray(list)) return []
  return list.filter((s) => s && (s.title || s.name)).slice(0, 4)
}

const sceneSkills = computed(() =>
  availableSkills.value.filter((s) => s.enabled !== false && (s.scenario === scene.value || s.scenario === 'general')),
)

const selectedSkillLabel = computed(() => {
  if (!selectedSkill.value) return '技能：自动'
  const hit = availableSkills.value.find((s) => s.name === selectedSkill.value)
  return `技能：${hit?.title || selectedSkill.value}`
})

async function loadSkillsList() {
  try {
    const res = await listSkills({ include_disabled: false })
    availableSkills.value = res.data?.records || []
  } catch {
    availableSkills.value = []
  }
}

function formatTokenCount(n: number): string {
  const val = Number(n || 0)
  if (val >= 1_000_000) return `${(val / 1_000_000).toFixed(val % 1_000_000 === 0 ? 0 : 1)}M`
  if (val >= 1_000) return `${(val / 1_000).toFixed(1)}K`
  return String(val)
}

const contextRatio = computed(() => {
  const s = contextStats.value
  if (!s || !s.context_window) return 0
  return Math.min(100, Math.max(2, Math.round((Number(s.total_tokens || 0) / Number(s.context_window)) * 100)))
})

const contextPillLabel = computed(() => {
  const s = contextStats.value
  if (!s) return ''
  return `${formatTokenCount(s.total_tokens)} / ${formatTokenCount(s.context_window)}`
})

const contextPillTitle = computed(() => {
  const s = contextStats.value
  if (!s) return ''
  const parts = [
    `当前有效上下文约 ${s.total_tokens} tokens（占窗口 ${contextRatio.value}%，自动压缩阈值 ${s.compact_trigger_tokens}）`,
  ]
  if (s.has_summary) parts.push(`已启用滚动摘要（摘要约 ${s.summary_tokens} tokens）`)
  return parts.join('\n')
})

async function loadContextStats(convId?: string) {
  const id = convId || currentId.value
  if (!id) {
    contextStats.value = null
    return
  }
  try {
    const res = await getConversationContext(id)
    if (res.ok && res.data && (id === currentId.value || !currentId.value)) {
      contextStats.value = res.data
    }
  } catch {
    /* ignore */
  }
}

async function handleManualCompact() {
  if (!currentId.value || compacting.value || analyzing.value) return
  compacting.value = true
  try {
    const res = await compactConversation(currentId.value)
    if (res.ok && res.data) {
      contextStats.value = res.data
      showToast({
        message: res.data.compacted ? `上下文已压缩，释放 ~${formatTokenCount(res.data.tokens_saved || 0)} tokens` : '当前上下文较精简，暂无需压缩',
        tone: res.data.compacted ? 'success' : 'default',
      })
    }
  } catch {
    showToast({ message: '上下文压缩失败，请稍后重试', tone: 'danger' })
  } finally {
    compacting.value = false
  }
}

function chatSuggestions(turn?: Turn): string[] {
  const list = turn?.result?.suggestions
  return Array.isArray(list) ? list.filter((x) => typeof x === 'string' && x.trim()) : []
}

function toUtcZ(d: Date) {
  return new Date(d).toISOString().replace(/\.\d{3}Z$/, 'Z')
}

function fromUtcToLocalInput(iso: string) {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

function applyPreset(key: RangeKey, keepOpen = false) {
  rangeKey.value = key
  rangeError.value = ''
  if (key === 'custom') {
    if (!customStart.value || !customEnd.value) {
      customStart.value = fromUtcToLocalInput(startTime.value)
      customEnd.value = fromUtcToLocalInput(endTime.value)
    }
    if (!keepOpen) rangeOpen.value = false
    return
  }
  const end = new Date()
  end.setSeconds(0, 0)
  const start = new Date(end)
  if (key === '24h') start.setHours(start.getHours() - 24)
  else start.setDate(start.getDate() - 7)
  startTime.value = toUtcZ(start)
  endTime.value = toUtcZ(end)
  customStart.value = fromUtcToLocalInput(startTime.value)
  customEnd.value = fromUtcToLocalInput(endTime.value)
  if (!keepOpen) rangeOpen.value = false
}

function applyCustom(): boolean {
  if (!customStart.value || !customEnd.value) {
    rangeError.value = ''
    return true
  }
  const s = new Date(customStart.value)
  const e = new Date(customEnd.value)
  if (Number.isNaN(s.getTime()) || Number.isNaN(e.getTime())) {
    rangeError.value = '时间格式无效，请重新选择'
    return false
  }
  if (s.getTime() > e.getTime()) {
    rangeError.value = '开始时间不能晚于结束时间'
    return false
  }
  rangeError.value = ''
  startTime.value = toUtcZ(s)
  endTime.value = toUtcZ(e)
  rangeKey.value = 'custom'
  return true
}

function prefersReducedMotion(): boolean {
  if (typeof window === 'undefined' || !window.matchMedia) return false
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

function isAbortError(err: any): boolean {
  return err?.code === 'ERR_CANCELED' || err?.name === 'CanceledError' || err?.name === 'AbortError'
}

function hasManualDraft(): boolean {
  const cur = input.value.trim()
  if (!cur) return false
  return cur !== lastAutoFilledPrompt.value.trim()
}

function stripAppendedSnippetFromInput() {
  const snippet = appendedRiskSnippet.value.trim()
  appendedRiskSnippet.value = ''
  if (!snippet || !input.value) return
  if (input.value.includes(`\n${snippet}`)) {
    input.value = input.value.replace(`\n${snippet}`, '').trimEnd()
  } else if (input.value.includes(`${snippet}\n`)) {
    input.value = input.value.replace(`${snippet}\n`, '').trimStart()
  } else if (input.value.trim() === snippet) {
    input.value = ''
  } else if (input.value.includes(snippet)) {
    input.value = input.value.replace(snippet, '').trim()
  }
}

function enrichTaskWithInvestigationContext(rawText: string): string {
  const text = rawText.trim()
  const ctx = investigationContext.value
  if (!text || !ctx || (!ctx.riskId && !ctx.riskTitle)) return text
  if (ctx.scenario && ctx.scenario !== scene.value) return text
  const riskId = ctx.riskId ? String(ctx.riskId).trim() : ''
  if (riskId && text.includes(riskId)) return text
  const title = ctx.riskTitle ? String(ctx.riskTitle).trim() : ''
  const obj = ctx.object && ctx.object !== '—' && ctx.object !== title ? String(ctx.object).trim() : ''
  const parts: string[] = []
  if (title) parts.push(`关联风险：${title}`)
  if (obj) parts.push(`对象：${obj}`)
  if (riskId) parts.push(`风险编号：${riskId}`)
  if (!parts.length) return text
  return `${text}\n（${parts.join('；')}）`
}

function validateBeforeSend(rawText: string): boolean {
  const text = rawText.trim()
  if (!text || analyzing.value || sending.value) return false
  if (rangeKey.value === 'custom' && !applyCustom()) {
    rangeOpen.value = true
    return false
  }
  return true
}

function triggerComposerHighlight() {
  if (composerHighlightTimer != null) {
    window.clearTimeout(composerHighlightTimer)
    composerHighlightTimer = null
  }
  composerHighlighted.value = true
  composerHighlightTimer = window.setTimeout(() => {
    composerHighlighted.value = false
    composerHighlightTimer = null
  }, 680)
}

function scrollComposerIntoViewIfNeeded() {
  const composerEl = landingComposerRef.value
  const scrollEl = landingScrollRef.value
  if (!composerEl || !scrollEl) return
  const cRect = composerEl.getBoundingClientRect()
  const sRect = scrollEl.getBoundingClientRect()
  const fullyVisible = cRect.top >= sRect.top + 8 && cRect.bottom <= sRect.bottom - 8
  if (!fullyVisible) {
    composerEl.scrollIntoView({
      behavior: prefersReducedMotion() ? 'auto' : 'smooth',
      block: 'nearest',
    })
  }
}

function highlightChangedKpis(prev: RiskDashboardSummary, next: RiskDashboardSummary) {
  const keys: KpiKey[] = ['today_new_count', 'pending_count', 'tracking_count', 'open_high_count']
  const diff: Partial<Record<KpiKey, boolean>> = {}
  let anyChanged = false
  for (const k of keys) {
    if (Number(prev[k] ?? 0) !== Number(next[k] ?? 0)) {
      diff[k] = true
      anyChanged = true
    }
  }
  if (!anyChanged) return
  if (kpiHighlightTimer != null) {
    window.clearTimeout(kpiHighlightTimer)
    kpiHighlightTimer = null
  }
  changedKpis.value = diff
  kpiHighlightTimer = window.setTimeout(() => {
    changedKpis.value = {}
    kpiHighlightTimer = null
  }, 640)
}

function clearTrendDay() {
  dayReqSeq += 1
  latestDayAppliedEpoch = 0
  if (dayAbort) {
    dayAbort.abort()
    dayAbort = null
  }
  selectedDay.value = null
  dayEvents.value = []
  dayTotal.value = 0
  dayHasMore.value = false
  dayLoading.value = false
  dayError.value = ''
}

function applyDashboardSnapshot(nextData: RiskDashboardData, targetScene: 'led' | 'smt', reqEpoch: number) {
  if (reqEpoch < latestAppliedEpoch) return
  latestAppliedEpoch = reqEpoch
  if (dashboardData.value?.scenario === targetScene && dashboardData.value.summary) {
    highlightChangedKpis(dashboardData.value.summary, nextData.summary)
  }
  dashboardData.value = nextData
  dashboardStatus.value = 'ready'
}

async function loadDashboard(isManualRefresh = false) {
  const targetScene = scene.value
  const seq = ++dashboardReqSeq
  const reqEpoch = ++nextRequestEpoch
  if (dashboardAbort) {
    dashboardAbort.abort()
    dashboardAbort = null
  }

  if (!canReadRisks.value || !canAccessScenario(targetScene)) {
    clearTrendDay()
    dashboardData.value = null
    dashboardStatus.value = 'forbidden'
    dashboardError.value = !canReadRisks.value
      ? '当前角色缺少风险看板只读权限（risk:read）'
      : `当前账号未获授权访问「${targetScene === 'smt' ? 'SMT 演示' : 'LED 封装'}」场景`
    dashboardRefreshing.value = false
    return
  }

  const sameScene = dashboardData.value?.scenario === targetScene
  const keepDay = sameScene ? selectedDay.value : null
  const daySeqSnapshot = dayReqSeq
  if (!sameScene) {
    clearTrendDay()
    latestAppliedEpoch = 0
    dashboardData.value = null
    dashboardStatus.value = 'loading'
    dashboardRefreshing.value = false
  } else if (!dashboardData.value) {
    dashboardStatus.value = 'loading'
    dashboardRefreshing.value = false
  } else {
    dashboardRefreshing.value = true
  }
  dashboardError.value = ''

  const controller = new AbortController()
  dashboardAbort = controller

  try {
    const res = await getRiskDashboard(
      {
        scenario: targetScene,
        day: keepDay || undefined,
        priority_limit: 8,
        day_limit: 20,
      },
      controller.signal,
    )
    if (seq !== dashboardReqSeq || targetScene !== scene.value) return
    if (!res.ok || !res.data) {
      const msg = res.message || '无法加载风险工作台数据'
      if (!sameScene || !dashboardData.value) {
        dashboardStatus.value = 'error'
        dashboardError.value = msg
      } else {
        showToast({ message: msg, tone: 'danger' })
      }
      return
    }
    applyDashboardSnapshot(res.data, targetScene, reqEpoch)
    if (
      keepDay &&
      res.data.selected_day === keepDay &&
      selectedDay.value === keepDay &&
      daySeqSnapshot === dayReqSeq &&
      reqEpoch >= latestDayAppliedEpoch
    ) {
      latestDayAppliedEpoch = reqEpoch
      dayEvents.value = res.data.day_events || []
      dayTotal.value = Number(res.data.day_total || 0)
      dayHasMore.value = Boolean(res.data.day_has_more)
      dayError.value = ''
      dayLoading.value = false
    }
    if (isManualRefresh) {
      refreshWorkspacePulse(true).catch(() => {})
    }
  } catch (e: any) {
    if (isAbortError(e)) {
      if (seq === dashboardReqSeq && targetScene === scene.value && dashboardStatus.value === 'loading') {
        dashboardStatus.value = dashboardData.value ? 'ready' : 'error'
        if (!dashboardData.value) dashboardError.value = '请求已取消，请重试'
      }
      return
    }
    if (seq !== dashboardReqSeq || targetScene !== scene.value) return
    const status = e?.response?.status
    if (status === 403) {
      clearTrendDay()
      dashboardData.value = null
      dashboardStatus.value = 'forbidden'
      dashboardError.value = e?.response?.data?.detail || e?.response?.data?.message || '当前账号无权查看该场景风险看板'
      return
    }
    dashboardStatus.value = 'error'
    dashboardError.value =
      e?.response?.data?.message ||
      e?.message ||
      (healthState.ready && !healthState.connected ? '后端服务当前未连接，请恢复连接后重试' : '无法加载风险工作台数据，请稍后重试')
  } finally {
    if (dashboardAbort === controller) {
      dashboardAbort = null
    }
    if (seq === dashboardReqSeq) {
      dashboardRefreshing.value = false
    }
  }
}

async function selectTrendDay(dayStr: string) {
  const targetScene = scene.value
  if (!canReadRisks.value || !canAccessScenario(targetScene)) {
    clearTrendDay()
    dashboardData.value = null
    dashboardStatus.value = 'forbidden'
    dashboardError.value = !canReadRisks.value
      ? '当前角色缺少风险看板只读权限（risk:read）'
      : `当前账号未获授权访问「${targetScene === 'smt' ? 'SMT 演示' : 'LED 封装'}」场景`
    return
  }
  const seq = ++dayReqSeq
  const reqEpoch = ++nextRequestEpoch
  latestDayAppliedEpoch = 0
  if (dayAbort) {
    dayAbort.abort()
    dayAbort = null
  }
  selectedDay.value = dayStr
  dayEvents.value = []
  dayTotal.value = 0
  dayHasMore.value = false
  dayError.value = ''
  dayLoading.value = true

  const controller = new AbortController()
  dayAbort = controller

  try {
    const res = await getRiskDashboard(
      {
        scenario: targetScene,
        day: dayStr,
        priority_limit: 8,
        day_limit: 20,
      },
      controller.signal,
    )
    if (seq !== dayReqSeq || targetScene !== scene.value || selectedDay.value !== dayStr) return
    if (!res.ok || !res.data) {
      dayError.value = res.message || '无法加载当日新增事件'
      return
    }
    if (reqEpoch >= latestDayAppliedEpoch) {
      latestDayAppliedEpoch = reqEpoch
      dayEvents.value = res.data.day_events || []
      dayTotal.value = Number(res.data.day_total || 0)
      dayHasMore.value = Boolean(res.data.day_has_more)
      dayError.value = ''
    }
    applyDashboardSnapshot(res.data, targetScene, reqEpoch)
  } catch (e: any) {
    if (isAbortError(e)) {
      if (seq === dayReqSeq && targetScene === scene.value && selectedDay.value === dayStr) {
        dayError.value = '加载已取消，请重试'
      }
      return
    }
    if (seq !== dayReqSeq || targetScene !== scene.value || selectedDay.value !== dayStr) return
    if (e?.response?.status === 403) {
      clearTrendDay()
      dashboardData.value = null
      dashboardStatus.value = 'forbidden'
      dashboardError.value =
        e?.response?.data?.detail || e?.response?.data?.message || '当前账号无权查看该场景风险看板'
      return
    }
    dayError.value = e?.response?.data?.message || e?.message || '无法加载当日新增事件'
  } finally {
    if (dayAbort === controller) {
      dayAbort = null
    }
    if (seq === dayReqSeq) {
      dayLoading.value = false
    }
  }
}

function retrySelectedDay() {
  if (selectedDay.value) {
    selectTrendDay(selectedDay.value)
  }
}

function buildRiskPrompt(item: RiskDashboardEvent): string {
  const obj = item.object_display && item.object_display !== '—' ? item.object_display : ''
  return [
    `请排查风险「${item.title}」。`,
    obj ? `涉及对象：${obj}。` : '',
    item.check_item && item.check_item !== item.title ? `测量项目：${item.check_item}。` : '',
    item.evidence ? `已有线索：${item.evidence}` : '',
    item.id ? `（风险编号 ${item.id}）` : '',
  ]
    .filter(Boolean)
    .join('')
}

function associateRiskForAi(item: RiskDashboardEvent, customPrompt?: string) {
  stripAppendedSnippetFromInput()
  const prompt = (customPrompt || buildRiskPrompt(item)).trim()
  const obj = item.object_display && item.object_display !== '—' ? item.object_display : ''
  const keepManual = hasManualDraft()
  investigationContext.value = {
    riskId: item.id,
    riskTitle: item.title,
    object: obj,
    severityLabel: item.severity_label || '',
    scenario: scene.value,
    prompt,
  }
  if (!keepManual) {
    input.value = prompt
    lastAutoFilledPrompt.value = prompt
    appendedRiskSnippet.value = ''
  } else {
    showToast({
      message: `已关联风险「${item.title}」，保留当前草稿并在发送时附带该风险`,
      duration: 2600,
    })
  }
  triggerComposerHighlight()
  nextTick(() => {
    landingTextareaRef.value?.focus({ preventScroll: true })
    scrollComposerIntoViewIfNeeded()
  })
}

function applyAttachedRiskPrompt() {
  const ctxPrompt = String(investigationContext.value?.prompt || '').trim()
  if (!ctxPrompt) return
  if (!hasManualDraft()) {
    input.value = ctxPrompt
    lastAutoFilledPrompt.value = ctxPrompt
    appendedRiskSnippet.value = ''
  } else {
    const prevInput = input.value
    const prevSnippet = appendedRiskSnippet.value
    const cur = prevInput.trim()
    if (!cur.includes(ctxPrompt)) {
      input.value = `${prevInput.trimEnd()}\n${ctxPrompt}`
      appendedRiskSnippet.value = ctxPrompt
      scheduleUndoable({
        message: '已将建议问题追加到草稿末尾',
        duration: 4200,
        onUndo: () => {
          input.value = prevInput
          appendedRiskSnippet.value = prevSnippet
        },
      })
    }
  }
  triggerComposerHighlight()
  nextTick(() => {
    landingTextareaRef.value?.focus({ preventScroll: true })
  })
}

function applyDynamicSuggestion(item?: DynamicSuggestion) {
  if (!item) return
  if (item.risk) {
    associateRiskForAi(item.risk, item.prompt)
    return
  }
  if (!hasManualDraft()) {
    input.value = item.prompt
    lastAutoFilledPrompt.value = item.prompt
    appendedRiskSnippet.value = ''
  } else {
    showToast({ message: '已保留当前手写草稿，清空后可填入建议问题', duration: 2200 })
  }
  triggerComposerHighlight()
  nextTick(() => {
    landingTextareaRef.value?.focus({ preventScroll: true })
    scrollComposerIntoViewIfNeeded()
  })
}

function openRiskDetail(item: RiskDashboardEvent) {
  if (!item?.id) return
  router.push(`/risks/${item.id}`)
}

function formatPriorityTime(item: RiskDashboardEvent): string {
  const sh = item.last_seen_at_shanghai || item.first_seen_at_shanghai || ''
  if (sh.length >= 16) return sh.slice(5, 16)
  return ''
}

function severityTone(sev?: string): string {
  const s = (sev || '').toLowerCase()
  if (s === 'high') return 'is-high'
  if (s === 'medium') return 'is-medium'
  return 'is-low'
}

function onKpiTodayClick() {
  const today = dashboardData.value?.today
  if (!today || dashboardStatus.value !== 'ready') return
  if (selectedDay.value === today) clearTrendDay()
  else selectTrendDay(today)
}

function onScene(next: 'led' | 'smt'): boolean {
  if (next === scene.value) return true
  if (!canAccessScenario(next)) {
    showToast({
      message: `当前账号未获授权访问「${next === 'smt' ? 'SMT 演示' : 'LED 封装'}」场景`,
      tone: 'danger',
    })
    return false
  }
  if (investigationContext.value && investigationContext.value.scenario !== next) {
    investigationContext.value = null
  }
  if (!hasManualDraft() && lastAutoFilledPrompt.value) {
    input.value = ''
    lastAutoFilledPrompt.value = ''
  }
  stripAppendedSnippetFromInput()
  scene.value = next
  currentScene.value = next
  if (selectedSkill.value) {
    const valid = availableSkills.value.some(
      (s) => s.name === selectedSkill.value && (s.scenario === next || s.scenario === 'general'),
    )
    if (!valid) selectedSkill.value = ''
  }
  applyPreset(next === 'smt' ? '24h' : '7d')
  latestAppliedEpoch = 0
  clearTrendDay()
  if (!started.value) {
    loadDashboard()
  }
  return true
}

function rangeLabel() {
  if (rangeKey.value === '24h') return '近 24 小时'
  if (rangeKey.value === '7d') return '近 7 天'
  const a = customStart.value || fromUtcToLocalInput(startTime.value)
  const b = customEnd.value || fromUtcToLocalInput(endTime.value)
  const fmt = (s: string) => (s ? s.replace('T', ' ') : '—')
  return `${fmt(a)} 至 ${fmt(b)}`
}

function payload(task: string, followUpOf?: number) {
  applyCustom()
  const body: Record<string, unknown> = {
    scenario: scene.value,
    task,
    start_time: startTime.value,
    end_time: endTime.value,
    async_mode: true,
  }
  if (followUpOf) body.follow_up_of = followUpOf
  if (currentId.value) body.conversation_id = currentId.value
  if (currentThreadId.value) body.thread_id = currentThreadId.value
  if (selectedSkill.value) body.skill_name = selectedSkill.value
  if (planMode.value) body.plan_mode = true
  return body
}

function syncLiveIndicator() {
  const activeCount = activeStreams.size + activePolls.size
  const label = lastAssistant.value?.message || (activeCount > 0 ? '分析进行中' : '')
  setRunningAnalysis(activeCount, label)
}

function stopPoll(jobId?: string) {
  if (jobId) {
    const timer = activePolls.get(jobId)
    if (timer != null) {
      window.clearInterval(timer)
      activePolls.delete(jobId)
    }
    syncLiveIndicator()
    return
  }
  activePolls.forEach((timer) => window.clearInterval(timer))
  activePolls.clear()
  syncLiveIndicator()
}

function stopStream(jobId?: string) {
  if (jobId) {
    const es = activeStreams.get(jobId)
    if (es) {
      es.close()
      activeStreams.delete(jobId)
    }
    syncLiveIndicator()
    return
  }
  activeStreams.forEach((es) => es.close())
  activeStreams.clear()
  syncLiveIndicator()
}

function stopTracking(jobId?: string) {
  stopStream(jobId)
  stopPoll(jobId)
}

function findTurn(jobId: string) {
  const owner = jobOwners.get(jobId)
  if (owner) {
    const list = turnsCache.get(owner.sessionId) || (currentId.value === owner.sessionId ? turns.value : [])
    const hit = list.find((t) => t.id === owner.turnId || t.jobId === jobId)
    if (hit) return hit
  }
  return turns.value.find((t) => t.jobId === jobId)
}

function applyJobToTurn(job: any) {
  const turn = findTurn(job.job_id)
  if (!turn) return
  turn.status = job.status
  if (job.intent_mode === 'chat' || job.result?.response_type === 'chat') {
    turn.intentMode = 'chat'
  } else if (job.intent_mode === 'analysis') {
    turn.intentMode = 'analysis'
  }
  turn.message = job.progress?.message || job.message || ''
  if (job.status === 'waiting_input') {
    turn.pendingInteraction = job.pending_interaction || turn.pendingInteraction || null
    nextTick(() => scrollThreadToBottom())
  } else {
    turn.pendingInteraction = null
    turn.hitlSubmitting = false
    turn.hitlError = ''
  }
  const calls = job.result?.tool_calls || job.progress?.calls || job.result?.report?.investigation || []
  if (calls.length) {
    turn.steps = calls.map((c: any) => ({ ...c, status: c.status || 'done' }))
  }
  const nextPlan = job.result?.plan || job.plan || job.progress?.plan
  if (nextPlan && typeof nextPlan === 'object') {
    turn.plan = nextPlan
  }
  if (job.result) {
    turn.result = job.result
    if (job.result.reply) turn.text = job.result.reply
    turn.streamingText = ''
  }
  if (job.status === 'failed') turn.error = job.error ? `分析失败：${job.error}` : '分析失败，请重试。'
  if (job.status === 'cancelled') turn.error = '分析已取消。'
  if (['completed', 'failed', 'cancelled'].includes(job.status)) {
    stopTracking(job.job_id)
    if (job.status === 'completed') {
      refreshConversations().catch(() => {})
      refreshWorkspacePulse(true).catch(() => {})
      loadContextStats().catch(() => {})
      window.setTimeout(() => {
        refreshConversations().catch(() => {})
      }, 2200)
    }
  }
}

async function poll(jobId: string) {
  try {
    const res = await getAnalysisJob(jobId)
    if (res.ok) applyJobToTurn(res.data)
    else {
      stopTracking(jobId)
      const turn = findTurn(jobId)
      if (turn) {
        turn.status = 'failed'
        turn.error = res.message || '无法读取分析进度'
      }
    }
  } catch (e: any) {
    stopTracking(jobId)
    const owner = jobOwners.get(jobId)
    if (owner?.sessionId) {
      try {
        const item = await openConversation(owner.sessionId)
        const loaded = turnsFromMessages(item.messages || [])
        turnsCache.set(owner.sessionId, loaded)
        if (currentId.value === owner.sessionId) turns.value = loaded
        return
      } catch {
        /* ignore */
      }
    }
    const turn = findTurn(jobId)
    if (turn) {
      turn.status = 'failed'
      turn.error = e?.response?.data?.message || e.message || '无法读取分析进度'
    }
  }
}

function startPoll(jobId: string) {
  stopPoll(jobId)
  const timer = window.setInterval(() => poll(jobId), 450)
  activePolls.set(jobId, timer)
  syncLiveIndicator()
  poll(jobId)
}

function startStream(jobId: string) {
  if (activeStreams.has(jobId)) return
  stopPoll(jobId)
  if (typeof EventSource === 'undefined') {
    startPoll(jobId)
    return
  }
  const es = new EventSource(`/api/agent/jobs/${encodeURIComponent(jobId)}/stream`)
  activeStreams.set(jobId, es)
  syncLiveIndicator()
  let finished = false

  es.addEventListener('status', (ev: MessageEvent) => {
    const turn = findTurn(jobId)
    if (!turn) return
    try {
      const data = JSON.parse(ev.data)
      if (data.status) turn.status = data.status
      else if (turn.status === 'queued') turn.status = 'running'
      if (data.message) turn.message = data.message
      syncLiveIndicator()
    } catch {
      /* ignore */
    }
  })

  es.addEventListener('hitl_request', (ev: MessageEvent) => {
    const turn = findTurn(jobId)
    if (!turn) return
    try {
      const data = JSON.parse(ev.data)
      turn.status = 'waiting_input'
      turn.pendingInteraction = data
      turn.hitlSubmitting = false
      turn.hitlError = ''
      turn.message = data?.title || '等待你的确认…'
      syncLiveIndicator()
      nextTick(() => scrollThreadToBottom())
    } catch {
      /* ignore */
    }
  })

  es.addEventListener('hitl_resolved', () => {
    const turn = findTurn(jobId)
    if (!turn) return
    turn.pendingInteraction = null
    turn.hitlSubmitting = false
    turn.hitlError = ''
    if (turn.status === 'waiting_input') turn.status = 'running'
    turn.message = '已收到确认，正在继续分析'
    syncLiveIndicator()
  })

  es.addEventListener('plan_update', (ev: MessageEvent) => {
    const turn = findTurn(jobId)
    if (!turn) return
    try {
      const data = JSON.parse(ev.data)
      if (data && typeof data === 'object') {
        turn.plan = data
        nextTick(() => scrollThreadToBottom())
      }
    } catch {
      /* ignore */
    }
  })

  es.addEventListener('tool_start', (ev: MessageEvent) => {
    const turn = findTurn(jobId)
    if (!turn) return
    try {
      const data = JSON.parse(ev.data)
      turn.status = 'running'
      const list = [...(turn.steps || [])]
      const idx = list.findIndex((s) => s.step === data.step && s.tool === data.tool)
      const item = {
        step: data.step,
        tool: data.tool,
        label: data.label,
        arg_summary: data.arg_summary || '',
        reason: data.reason || '',
        status: 'running',
      }
      if (idx >= 0) list[idx] = { ...list[idx], ...item }
      else list.push(item)
      turn.steps = list
      nextTick(() => scrollThreadToBottom())
    } catch {
      /* ignore */
    }
  })

  es.addEventListener('tool_end', (ev: MessageEvent) => {
    const turn = findTurn(jobId)
    if (!turn) return
    try {
      const data = JSON.parse(ev.data)
      const list = [...(turn.steps || [])]
      const idx = list.findIndex((s) => s.step === data.step && s.tool === data.tool)
      const item = {
        step: data.step,
        tool: data.tool,
        label: data.label,
        arg_summary: data.arg_summary || '',
        reason: data.reason || '',
        message: data.message || '',
        source_label: data.source_label || '',
        sample_size: data.sample_size,
        duration_ms: data.duration_ms,
        status: data.status || 'done',
      }
      if (idx >= 0) list[idx] = { ...list[idx], ...item }
      else list.push(item)
      turn.steps = list
      nextTick(() => scrollThreadToBottom())
    } catch {
      /* ignore */
    }
  })

  es.addEventListener('token', (ev: MessageEvent) => {
    const turn = findTurn(jobId)
    if (!turn) return
    try {
      const data = JSON.parse(ev.data)
      if (data.delta) {
        turn.status = 'running'
        turn.streamingText = (turn.streamingText || '') + String(data.delta)
        nextTick(() => scrollThreadToBottom())
      }
    } catch {
      /* ignore */
    }
  })

  es.addEventListener('reset_stream', () => {
    const turn = findTurn(jobId)
    if (turn) turn.streamingText = ''
  })

  es.addEventListener('done', (ev: MessageEvent) => {
    finished = true
    stopStream(jobId)
    try {
      const data = JSON.parse(ev.data)
      if (data.job) applyJobToTurn(data.job)
      else poll(jobId)
    } catch {
      poll(jobId)
    }
  })

  es.onerror = () => {
    if (finished) return
    stopStream(jobId)
    startPoll(jobId)
  }
}

async function startAnalysis(task: string, followUp = false) {
  const text = task.trim()
  if (!text || analyzing.value || sending.value) return
  if (rangeKey.value === 'custom' && !applyCustom()) {
    rangeOpen.value = true
    return
  }
  sending.value = true
  rangeOpen.value = false
  skillOpen.value = false
  investigationContext.value = null
  const followId = followUp
    ? [...turns.value].reverse().find((t) => t.role === 'assistant' && t.result?.analysis_id)?.result?.analysis_id
    : undefined
  const user: Turn = { id: `u-${Date.now()}`, role: 'user', text }
  const assistant: Turn = {
    id: `a-${Date.now()}`,
    role: 'assistant',
    text: '',
    status: 'queued',
    message: planMode.value ? '正在构思排查计划…' : '正在接入生产质量数据…',
    steps: [],
  }
  // Optimistic UI update: show user bubble and queued assistant immediately with 0ms latency
  turns.value.push(user, assistant)
  nextTick(() => scrollThreadToBottom(true))
  try {
    const conv = await commitDraftIfNeeded(text, scene.value)
    turnsCache.set(conv.id, turns.value)
    skipRestoreFor.value = conv.id
    if (route.query.c !== conv.id) {
      await router.replace({ path: '/', query: { ...route.query, c: conv.id } })
    } else {
      skipRestoreFor.value = ''
    }
    const res = await analyzeQuality(payload(text, followId))
    if (res.ok && res.data?.job_id) jobOwners.set(res.data.job_id, { sessionId: conv.id, turnId: assistant.id })
    const turn = turns.value.find((t) => t.id === assistant.id) || assistant
    if (!res.ok || !res.data?.job_id) {
      turn.status = 'failed'
      turn.error = res.message || '无法启动分析'
      turn.message = ''
      return
    }
    turn.jobId = res.data.job_id
    activeJobId.value = res.data.job_id
    applyJobToTurn(res.data)
    if (!['completed', 'failed', 'cancelled'].includes(res.data.status)) startStream(res.data.job_id)
  } catch (e: any) {
    const turn = turns.value.find((t) => t.id === assistant.id) || assistant
    turn.status = 'failed'
    turn.error = e?.response?.data?.message || e.message || '无法启动分析'
    turn.message = ''
  } finally {
    sending.value = false
  }
}

function submitLanding() {
  const raw = input.value.trim()
  if (!validateBeforeSend(raw)) return
  const finalTask = enrichTaskWithInvestigationContext(raw)
  input.value = ''
  lastAutoFilledPrompt.value = ''
  appendedRiskSnippet.value = ''
  startAnalysis(finalTask)
}

function submitFollow() {
  const raw = draft.value.trim()
  if (!validateBeforeSend(raw)) return
  const finalTask = enrichTaskWithInvestigationContext(raw)
  draft.value = ''
  startAnalysis(finalTask, true)
}

function handleSuggestionClick(task: string, ev?: MouseEvent) {
  // Shift+Click prefills into composer for editing; normal click executes intent immediately
  if (ev?.shiftKey) {
    if (!hasManualDraft()) {
      input.value = task
      lastAutoFilledPrompt.value = task
      appendedRiskSnippet.value = ''
    } else {
      const prevInput = input.value
      const prevSnippet = appendedRiskSnippet.value
      if (!prevInput.includes(task)) {
        input.value = `${prevInput.trimEnd()}\n${task}`
        appendedRiskSnippet.value = task
        scheduleUndoable({
          message: '已将快捷问题追加到草稿末尾',
          duration: 4200,
          onUndo: () => {
            input.value = prevInput
            appendedRiskSnippet.value = prevSnippet
          },
        })
      }
    }
    nextTick(() => landingTextareaRef.value?.focus({ preventScroll: true }))
    return
  }
  startAnalysis(task)
}

async function respondHitl(
  turn: Turn,
  resPayload: { decision: 'reply' | 'approve' | 'reject'; selected_option?: string; text?: string },
) {
  if (!turn.jobId || turn.hitlSubmitting) return
  turn.hitlSubmitting = true
  turn.hitlError = ''
  try {
    const res = await respondAnalysisJob(turn.jobId, {
      interaction_id: turn.pendingInteraction?.id,
      ...resPayload,
    })
    if (res.ok && res.data) {
      applyJobToTurn(res.data)
    } else {
      turn.hitlError = res.message || '提交确认失败，请重试'
      turn.hitlSubmitting = false
    }
  } catch (e: any) {
    turn.hitlError = e?.response?.data?.message || e?.message || '提交确认失败，请重试'
    turn.hitlSubmitting = false
  }
}

async function cancelActive(targetTurn?: Turn) {
  const jobId = targetTurn?.jobId || lastAssistant.value?.jobId || activeJobId.value
  if (!jobId) return
  const turn = targetTurn || findTurn(jobId)
  if (turn) {
    turn.status = 'cancelling'
    turn.pendingInteraction = null
    turn.hitlSubmitting = false
  }
  try {
    const res = await cancelAnalysisJob(jobId)
    if (res.ok) applyJobToTurn(res.data)
  } catch (e: any) {
    if (turn) turn.error = e?.response?.data?.message || e.message || '取消失败'
  }
}

function findPreviousUserText(turn?: Turn): string {
  if (!turn) return ''
  const idx = turns.value.findIndex((t) => t.id === turn.id)
  for (let i = idx - 1; i >= 0; i -= 1) {
    if (turns.value[i].role === 'user' && turns.value[i].text.trim()) {
      return turns.value[i].text.trim()
    }
  }
  return ''
}

function editFailedPrompt(turn?: Turn) {
  const prevText = findPreviousUserText(turn)
  if (!prevText) return
  draft.value = prevText
  nextTick(() => followTextareaRef.value?.focus())
}

async function retryActive(targetTurn?: Turn) {
  const turn = targetTurn || lastAssistant.value
  const jobId = turn?.jobId || activeJobId.value
  if (!turn) return
  if (rangeKey.value === 'custom' && !applyCustom()) {
    rangeOpen.value = true
    return
  }
  turn.status = 'queued'
  turn.error = ''
  turn.pendingInteraction = null
  turn.hitlError = ''
  turn.steps = []
  turn.plan = null
  turn.streamingText = ''
  turn.message = '正在重新开始分析'

  const bindNewJob = (job: any) => {
    turn.jobId = job.job_id
    activeJobId.value = job.job_id
    if (currentId.value) {
      jobOwners.set(job.job_id, { sessionId: currentId.value, turnId: turn.id })
    }
    applyJobToTurn(job)
    if (!['completed', 'failed', 'cancelled'].includes(job.status)) startStream(job.job_id)
  }

  try {
    if (jobId) {
      const res = await retryAnalysisJob(jobId)
      if (res.ok && res.data?.job_id) {
        bindNewJob(res.data)
        return
      }
      turn.status = 'failed'
      turn.error = res.message || '重试失败'
      return
    }
    throw { response: { status: 404 } }
  } catch (e: any) {
    if (e?.response?.status === 404) {
      const prevText = findPreviousUserText(turn)
      if (prevText) {
        try {
          const idx = turns.value.findIndex((t) => t.id === turn.id)
          const priorReport = [...turns.value.slice(0, Math.max(0, idx))]
            .reverse()
            .find((t) => t.role === 'assistant' && t.result?.analysis_id)?.result?.analysis_id
          const res = await analyzeQuality(payload(prevText, priorReport))
          if (res.ok && res.data?.job_id) {
            bindNewJob(res.data)
            return
          }
          turn.status = 'failed'
          turn.error = res.message || '重试失败'
          return
        } catch (err2: any) {
          turn.status = 'failed'
          turn.error = err2?.response?.data?.message || err2?.message || '重试失败'
          return
        }
      }
    }
    turn.status = 'failed'
    turn.error = e?.response?.data?.message || e?.message || '重试失败'
  }
}

function turnsFromMessages(messages: any[]) {
  return (messages || []).map((m) => ({
    id: m.id,
    role: m.role,
    text: m.role === 'user' ? m.text : (m.result?.reply || m.text || ''),
    jobId: m.job_id,
    status: m.status || (m.result || m.text ? 'completed' : ''),
    error: m.error || '',
    result: m.result,
    intentMode: m.result?.response_type === 'chat' ? 'chat' : 'analysis',
    pendingInteraction: m.pending_interaction || null,
    message: m.status === 'waiting_input' ? (m.pending_interaction?.title || '等待你的确认…') : '',
    plan: m.result?.plan || null,
    steps: (m.result?.tool_calls || m.result?.report?.investigation || m.result?.report?.evidence || []).map((s: any) => ({
      ...s,
      status: s.status || 'done',
    })),
  })) as Turn[]
}

async function restoreFromQuery(id?: string) {
  const convId = id || (typeof route.query.c === 'string' ? route.query.c : '')
  if (!convId) {
    if (currentId.value && turns.value.length) turnsCache.set(currentId.value, turns.value)
    turns.value = []
    currentId.value = ''
    currentThreadId.value = ''
    contextStats.value = null
    setPageBreadcrumb([])
    return
  }
  if (skipRestoreFor.value === convId) {
    skipRestoreFor.value = ''
    return
  }
  const cached = turnsCache.get(convId)
  const hasLiveStream = !!(
    cached &&
    cached.some(
      (t) =>
        LIVE_STATUSES.includes(t.status || '') &&
        t.jobId &&
        (activeStreams.has(t.jobId) || activePolls.has(t.jobId)),
    )
  )
  if (hasLiveStream && cached) {
    turns.value = cached
    currentId.value = convId
    return
  }
  loadingSession.value = true
  try {
    const item = await openConversation(convId)
    const loaded = turnsFromMessages(item.messages || [])
    const latestCached = turnsCache.get(convId)
    const serverInFlight = loaded.some((t) => LIVE_STATUSES.includes(t.status || ''))
    const cacheHasLiveStream = !!(
      latestCached &&
      latestCached.some(
        (t) =>
          LIVE_STATUSES.includes(t.status || '') &&
          t.jobId &&
          (activeStreams.has(t.jobId) || activePolls.has(t.jobId)),
      )
    )
    if (serverInFlight && cacheHasLiveStream && latestCached) {
      turns.value = latestCached
    } else {
      turns.value = loaded
      turnsCache.set(convId, loaded)
    }
    const last = [...turns.value].reverse().find((t) => t.role === 'assistant')
    if (last?.jobId && last.status && LIVE_STATUSES.includes(last.status)) {
      jobOwners.set(last.jobId, { sessionId: convId, turnId: last.id })
      startStream(last.jobId)
    }
    loadContextStats(convId).catch(() => {})
  } finally {
    loadingSession.value = false
  }
}

function clearInvestigationContext() {
  investigationContext.value = null
  if (!hasManualDraft() && lastAutoFilledPrompt.value) {
    input.value = ''
    lastAutoFilledPrompt.value = ''
  }
  stripAppendedSnippetFromInput()
}

function applyPendingPrompt() {
  if (!pendingPrompt.value) return
  const incoming = pendingPrompt.value
  pendingPrompt.value = ''
  const ctxScene = investigationContext.value?.scenario
  if (!started.value && (ctxScene === 'led' || ctxScene === 'smt') && canAccessScenario(ctxScene)) {
    scene.value = ctxScene
    currentScene.value = ctxScene
    applyPreset(ctxScene === 'smt' ? '24h' : '7d')
  }
  if (started.value) {
    draft.value = incoming
  } else if (!hasManualDraft()) {
    input.value = incoming
    lastAutoFilledPrompt.value = incoming
    appendedRiskSnippet.value = ''
  } else {
    showToast({ message: '已关联风险，保留当前手写草稿', duration: 2400 })
  }
  nextTick(() => {
    ;(started.value ? followTextareaRef.value : landingTextareaRef.value)?.focus({ preventScroll: true })
  })
}

function consumePendingWorkbenchAction() {
  const act = pendingWorkbenchAction.value
  if (!act) return
  pendingWorkbenchAction.value = null
  if (act.scene) onScene(act.scene)
  if (act.rangeKey) applyPreset(act.rangeKey)
  if (typeof act.planMode === 'boolean') planMode.value = act.planMode
  if (act.skillName !== undefined) selectedSkill.value = act.skillName
  if (act.prompt) {
    if (act.autoSubmit) {
      startAnalysis(act.prompt, started.value)
    } else {
      if (started.value) draft.value = act.prompt
      else input.value = act.prompt
      nextTick(() => {
        ;(started.value ? followTextareaRef.value : landingTextareaRef.value)?.focus()
      })
    }
  } else {
    nextTick(() => {
      ;(started.value ? followTextareaRef.value : landingTextareaRef.value)?.focus()
    })
  }
}

function onDocClick(e: MouseEvent) {
  const t = e.target as HTMLElement
  if (!t.closest('.range-wrap')) rangeOpen.value = false
  if (!t.closest('.skill-wrap')) skillOpen.value = false
}

watch(
  () => currentConversation.value?.title,
  (title) => {
    if (currentId.value && title) {
      setPageBreadcrumb([{ label: '智能分析', to: '/' }, { label: title }])
    } else if (!currentId.value) {
      setPageBreadcrumb([])
    }
  },
  { immediate: true },
)

watch(
  () => conversations.value.map((c) => c.id),
  (ids) => {
    const liveIds = new Set(ids)
    for (const [jid, owner] of [...jobOwners.entries()]) {
      if (owner.sessionId && !liveIds.has(owner.sessionId)) {
        stopTracking(jid)
        jobOwners.delete(jid)
        turnsCache.delete(owner.sessionId)
      }
    }
  },
)

watch(
  () => route.query.c,
  (id) => {
    restoreFromQuery(typeof id === 'string' ? id : '').catch(() => {})
  },
)

watch(pendingPrompt, (value) => {
  if (value) applyPendingPrompt()
})

watch(pendingWorkbenchAction, (val) => {
  if (val) consumePendingWorkbenchAction()
})

watch(started, (isStarted, wasStarted) => {
  if (!isStarted && wasStarted) {
    loadDashboard()
  }
})

watch(
  () => [authLoaded.value, authEnabled.value, authenticated.value],
  ([loaded, enabled, authed]) => {
    if (!loaded || (enabled && !authed)) return
    if (!canAccessScenario(scene.value)) {
      if (canAccessLed.value) {
        scene.value = 'led'
        currentScene.value = 'led'
      } else if (canAccessSmt.value) {
        scene.value = 'smt'
        currentScene.value = 'smt'
      }
    }
    if (!started.value && dashboardStatus.value !== 'ready') {
      loadDashboard()
    }
  },
)

let unregisterCommands: (() => void) | null = null

onMounted(async () => {
  if (!canAccessScenario(scene.value)) {
    if (canAccessLed.value) {
      scene.value = 'led'
      currentScene.value = 'led'
    } else if (canAccessSmt.value) {
      scene.value = 'smt'
      currentScene.value = 'smt'
    }
  }
  applyPreset(scene.value === 'smt' ? '24h' : '7d')
  document.addEventListener('click', onDocClick)
  loadSkillsList()
  unregisterCommands = registerPageCommands('workbench', () => {
    const cmds = [
      {
        id: 'wb-plan',
        title: planMode.value ? '关闭规划模式' : '开启规划模式',
        subtitle: '先输出排查计划卡片，审批后再逐步执行',
        group: 'context' as const,
        badge: planMode.value ? '已开启' : '未开启',
        keywords: ['plan', '规划', '计划'],
        run: () => {
          planMode.value = !planMode.value
          showToast({ message: planMode.value ? '已开启规划模式' : '已关闭规划模式' })
        },
      },
      {
        id: 'wb-scene',
        title: scene.value === 'led' ? '切换业务场景为 SMT 演示' : '切换业务场景为 LED 封装',
        subtitle: `当前场景：${scene.value === 'led' ? 'LED 封装' : 'SMT 演示'}`,
        group: 'context' as const,
        keywords: ['scene', 'led', 'smt', '场景'],
        run: () => {
          const next = scene.value === 'led' ? 'smt' : 'led'
          if (!canAccessScenario(next)) {
            showToast({ message: '当前账号未获授权访问目标场景', tone: 'danger' })
            return
          }
          onScene(next)
          showToast({ message: `已切换至 ${scene.value === 'led' ? 'LED 封装' : 'SMT 演示'}` })
        },
      },
      {
        id: 'wb-range',
        title: rangeKey.value === '24h' ? '切换时间窗口为近 7 天' : '切换时间窗口为近 24 小时',
        subtitle: `当前窗口：${rangeLabel()}`,
        group: 'context' as const,
        keywords: ['time', 'range', '24h', '7d', '时间'],
        run: () => {
          applyPreset(rangeKey.value === '24h' ? '7d' : '24h')
          showToast({ message: `时间窗口已切换为 ${rangeLabel()}` })
        },
      },
    ]
    if (contextStats.value?.can_compact) {
      cmds.push({
        id: 'wb-compact',
        title: '压缩当前对话上下文',
        subtitle: `当前占用 ${contextPillLabel.value}，保留最近 2 轮并折叠历史`,
        group: 'context' as const,
        badge: `${contextRatio.value}%`,
        keywords: ['compact', 'context', '压缩', '上下文'],
        run: () => handleManualCompact(),
      })
    }
    if (analyzing.value) {
      cmds.push({
        id: 'wb-cancel',
        title: '取消当前正在执行的分析',
        subtitle: lastAssistant.value?.message || '停止流式输出与工具调用',
        group: 'context' as const,
        badge: '运行中',
        keywords: ['cancel', 'stop', '取消', '停止'],
        run: () => cancelActive(),
      })
    }
    return cmds
  })

  try {
    await refreshConversations()
  } catch {
    /* ignore */
  }
  const qid = typeof route.query.c === 'string' ? route.query.c : ''
  if (qid) await restoreFromQuery(qid)
  else enterDraft(scene.value)
  applyPendingPrompt()
  consumePendingWorkbenchAction()
  if (!started.value) {
    loadDashboard()
  }
})

onBeforeUnmount(() => {
  unregisterCommands?.()
  stopTracking()
  document.removeEventListener('click', onDocClick)
  if (dashboardAbort) dashboardAbort.abort()
  if (dayAbort) dayAbort.abort()
  if (composerHighlightTimer != null) window.clearTimeout(composerHighlightTimer)
  if (kpiHighlightTimer != null) window.clearTimeout(kpiHighlightTimer)
})
</script>

<template>
  <div class="home">
    <!-- Loading skeleton when opening a saved conversation -->
    <section v-if="loadingSession && !started" class="home-loading-wrap">
      <div class="home-loading-inner">
        <LoadingState variant="detail" text="正在恢复分析会话…" />
      </div>
    </section>

    <section
      v-else-if="!started"
      ref="landingScrollRef"
      class="home-landing wb-landing"
      data-qa="landing"
    >
      <div class="wb-shell">
        <!-- 1. Workbench Header Row -->
        <header class="wb-header wb-enter-once" style="--wb-delay: 0ms" data-qa="workbench-header">
          <div class="wb-header-left">
            <h1 class="wb-title">质量工作台</h1>
            <span class="wb-date tabular" data-qa="workbench-date">{{ shanghaiDateLabel }}</span>
          </div>
          <div class="wb-header-right">
            <div
              class="wb-scene-seg"
              :class="{ 'is-smt': scene === 'smt' }"
              role="group"
              aria-label="业务场景切换"
            >
              <span class="wb-scene-thumb" aria-hidden="true" />
              <button
                type="button"
                :class="{ on: scene === 'led' }"
                :disabled="!canAccessLed"
                :aria-pressed="scene === 'led'"
                :title="canAccessLed ? 'LED 封装产线（拉力、推力、固晶/焊线）' : '当前账号未获授权访问 LED 封装场景'"
                data-qa="workbench-scene-led"
                @click="onScene('led')"
              >LED 封装</button>
              <button
                type="button"
                :class="{ on: scene === 'smt' }"
                :disabled="!canAccessSmt"
                :aria-pressed="scene === 'smt'"
                :title="canAccessSmt ? 'SMT 贴片与回流焊演示产线' : '当前账号未获授权访问 SMT 演示场景'"
                data-qa="workbench-scene-smt"
                @click="onScene('smt')"
              >SMT 演示</button>
            </div>
            <span v-if="updatedTimeLabel" class="wb-updated tabular" data-qa="workbench-updated-at">
              {{ updatedTimeLabel }}
            </span>
            <button
              type="button"
              class="wb-refresh-btn"
              :class="{ 'is-busy': dashboardRefreshing }"
              :disabled="dashboardRefreshing || dashboardStatus === 'loading'"
              data-qa="workbench-refresh"
              aria-label="刷新风险看板"
              @click="loadDashboard(true)"
            >
              <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">
                <path d="M16.5 10a6.5 6.5 0 1 1-1.6-4.27M16.5 3.5v3h-3" stroke-linecap="round" stroke-linejoin="round" />
              </svg>
              <span>{{ dashboardRefreshing ? '刷新中' : '刷新' }}</span>
            </button>
          </div>
        </header>

        <!-- 2. Explicit Forbidden / Unavailable States (distinct from loading & empty) -->
        <section
          v-if="dashboardStatus === 'forbidden'"
          class="wb-state-panel is-forbidden wb-enter-once"
          style="--wb-delay: 30ms"
          data-qa="dashboard-forbidden"
          role="status"
        >
          <div class="wb-state-icon" aria-hidden="true">
            <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6">
              <rect x="4" y="9" width="12" height="8" rx="2" />
              <path d="M7 9V6.5a3 3 0 0 1 6 0V9" stroke-linecap="round" />
            </svg>
          </div>
          <div class="wb-state-body">
            <h2>无当前场景风险看板权限</h2>
            <p>{{ dashboardError || '当前账号暂未获授权查看该场景的风险事件与趋势数据。' }}</p>
            <div class="wb-state-actions">
              <button
                v-if="scene === 'smt' && canAccessLed"
                type="button"
                class="wb-action-btn"
                @click="onScene('led')"
              >切换至 LED 封装</button>
              <button
                v-else-if="scene === 'led' && canAccessSmt"
                type="button"
                class="wb-action-btn"
                @click="onScene('smt')"
              >切换至 SMT 演示</button>
            </div>
          </div>
        </section>

        <section
          v-else-if="dashboardStatus === 'error'"
          class="wb-state-panel is-error wb-enter-once"
          style="--wb-delay: 30ms"
          data-qa="dashboard-error"
          role="alert"
        >
          <div class="wb-state-icon" aria-hidden="true">
            <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6">
              <circle cx="10" cy="10" r="7.5" />
              <path d="M10 6.5v4.2M10 13.5h.01" stroke-linecap="round" />
            </svg>
          </div>
          <div class="wb-state-body">
            <h2>风险看板暂不可用</h2>
            <p>{{ dashboardError || '无法读取当前场景风险统计，请检查服务状态后重试。' }}</p>
            <div class="wb-state-actions">
              <button type="button" class="wb-action-btn" @click="loadDashboard(true)">重新加载</button>
              <button type="button" class="wb-text-action" @click="router.push('/risks')">前往风险事件页</button>
            </div>
          </div>
        </section>

        <!-- 3. Unified Horizontal KPI Strip + 60/40 Main Grid (Loading or Ready) -->
        <template v-else>
          <section
            class="wb-kpi-strip wb-enter-once"
            style="--wb-delay: 30ms"
            data-qa="workbench-kpis"
            aria-label="当前场景风险指标"
          >
            <template v-if="dashboardStatus === 'loading'">
              <div class="wb-kpi-cell" v-for="i in 4" :key="i" data-qa="dashboard-loading">
                <span class="wb-sk wb-sk-label"></span>
                <span class="wb-sk wb-sk-num"></span>
              </div>
            </template>
            <template v-else>
              <button
                type="button"
                class="wb-kpi-cell is-clickable"
                :class="{
                  'is-updated': changedKpis.today_new_count,
                  'is-active': !!selectedDay && selectedDay === dashboardData?.today,
                }"
                data-qa="kpi-today-new"
                title="点击筛选或取消查看今日新增风险"
                @click="onKpiTodayClick"
              >
                <span class="wb-kpi-label">今日新增</span>
                <strong class="wb-kpi-value tabular">{{ summaryMetrics.today_new_count }}</strong>
              </button>
              <button
                type="button"
                class="wb-kpi-cell is-clickable"
                :class="{ 'is-updated': changedKpis.pending_count }"
                data-qa="kpi-pending"
                title="前往风险事件查看待确认项"
                @click="router.push('/risks')"
              >
                <span class="wb-kpi-label">待确认</span>
                <strong
                  class="wb-kpi-value tabular"
                  :class="{ 'is-warn': summaryMetrics.pending_count > 0 }"
                >{{ summaryMetrics.pending_count }}</strong>
              </button>
              <button
                type="button"
                class="wb-kpi-cell is-clickable"
                :class="{ 'is-updated': changedKpis.tracking_count }"
                data-qa="kpi-tracking"
                title="前往风险事件查看跟踪中项"
                @click="router.push('/risks')"
              >
                <span class="wb-kpi-label">跟踪中</span>
                <strong class="wb-kpi-value tabular">{{ summaryMetrics.tracking_count }}</strong>
              </button>
              <button
                type="button"
                class="wb-kpi-cell is-clickable"
                :class="{ 'is-updated': changedKpis.open_high_count }"
                data-qa="kpi-open-high"
                title="前往风险事件查看未关闭高风险"
                @click="router.push('/risks')"
              >
                <span class="wb-kpi-label">未关闭高风险</span>
                <strong
                  class="wb-kpi-value tabular"
                  :class="{ 'is-danger': summaryMetrics.open_high_count > 0 }"
                >{{ summaryMetrics.open_high_count }}</strong>
              </button>
            </template>
          </section>

          <div
            class="wb-main-grid wb-enter-once"
            style="--wb-delay: 60ms"
            data-qa="workbench-main-grid"
          >
            <!-- Left ~60%: Priority Open Risks -->
            <section class="wb-priority-panel" data-qa="priority-panel" aria-label="优先处理风险">
              <div class="wb-panel-head">
                <div class="wb-panel-title-group">
                  <h2 class="wb-panel-title">优先处理</h2>
                  <span
                    v-if="dashboardStatus === 'ready'"
                    class="wb-panel-meta tabular"
                    data-qa="priority-total-note"
                  >
                    <template v-if="dashboardData?.priority_has_more">
                      显示前 {{ priorityEvents.length }} / 共 {{ dashboardData.priority_total }} 项未关闭
                    </template>
                    <template v-else-if="(dashboardData?.priority_total || 0) > 0">
                      共 {{ dashboardData?.priority_total }} 项未关闭
                    </template>
                    <template v-else>0 项未关闭</template>
                  </span>
                </div>
                <button type="button" class="wb-text-action" @click="router.push('/risks')">
                  全部风险 →
                </button>
              </div>

              <div v-if="dashboardStatus === 'loading'" class="wb-priority-skeleton">
                <div class="wb-sk-row" v-for="i in 4" :key="i">
                  <div class="wb-sk-col">
                    <span class="wb-sk wb-sk-title" :style="{ width: `${52 + (i * 11) % 34}%` }"></span>
                    <span class="wb-sk wb-sk-meta" :style="{ width: `${36 + (i * 9) % 24}%` }"></span>
                  </div>
                  <span class="wb-sk wb-sk-btn"></span>
                </div>
              </div>

              <div v-else-if="!priorityEvents.length" class="wb-empty-panel" data-qa="dashboard-empty">
                <p class="wb-empty-title">当前暂无未关闭风险</p>
                <p class="wb-empty-desc">
                  <template v-if="summaryMetrics.closed_count > 0">
                    历史已关闭 {{ summaryMetrics.closed_count }} 项，可继续开展日常巡检或过程趋势核查。
                  </template>
                  <template v-else>
                    暂无已归集的风险事件，可通过下方 AI 质量分析扫描潜在漂移或配置自动巡检。
                  </template>
                </p>
                <div class="wb-empty-links">
                  <button
                    type="button"
                    class="wb-text-action"
                    @click="applyDynamicSuggestion(dynamicSuggestions[0])"
                  >发起风险扫描</button>
                  <button type="button" class="wb-text-action" @click="router.push('/schedules')">
                    配置自动巡检
                  </button>
                  <button type="button" class="wb-text-action" @click="router.push('/risks')">
                    查看历史台账
                  </button>
                  <button
                    v-if="scene === 'led'"
                    type="button"
                    class="wb-text-action"
                    @click="router.push('/pull-force')"
                  >ML 预测预警</button>
                </div>
              </div>

              <ul v-else class="wb-priority-list" data-qa="priority-list">
                <li
                  v-for="item in priorityEvents"
                  :key="item.id"
                  class="wb-priority-row"
                  :class="{ 'is-selected': investigationContext?.riskId === item.id }"
                  data-qa="priority-item"
                >
                  <div class="wb-row-main">
                    <div class="wb-row-title-line">
                      <span class="wb-sev-dot" :class="severityTone(item.severity)" aria-hidden="true" />
                      <span class="wb-row-title" :title="item.title">{{ item.title }}</span>
                    </div>
                    <div class="wb-row-meta">
                      <span class="wb-row-sev" :class="severityTone(item.severity)">
                        {{ item.severity_label ? `${item.severity_label}风险` : '风险' }}
                      </span>
                      <span class="wb-meta-dot" aria-hidden="true">·</span>
                      <span>{{ item.status_label || item.status }}</span>
                      <template v-if="item.object_display && item.object_display !== '—'">
                        <span class="wb-meta-dot" aria-hidden="true">·</span>
                        <span class="wb-row-obj" :title="item.object_display">{{ item.object_display }}</span>
                      </template>
                      <template v-if="formatPriorityTime(item)">
                        <span class="wb-meta-dot" aria-hidden="true">·</span>
                        <span class="tabular" :title="item.last_seen_at_shanghai || ''">{{ formatPriorityTime(item) }}</span>
                      </template>
                      <template v-if="(item.occurrence_count || 0) > 1">
                        <span class="wb-meta-dot" aria-hidden="true">·</span>
                        <span class="tabular">累计 {{ item.occurrence_count }} 次</span>
                      </template>
                    </div>
                  </div>
                  <div class="wb-row-actions">
                    <button
                      type="button"
                      class="wb-text-action"
                      data-qa="priority-detail-btn"
                      @click="openRiskDetail(item)"
                    >详情</button>
                    <button
                      type="button"
                      class="wb-text-action is-primary"
                      data-qa="priority-ai-btn"
                      @click="associateRiskForAi(item)"
                    >AI 排查</button>
                  </div>
                </li>
              </ul>
            </section>

            <!-- Right ~40%: New Risk Trend & Day Drilldown -->
            <div v-if="dashboardStatus === 'loading'" class="wb-trend-skeleton">
              <div class="wb-panel-head">
                <span class="wb-sk wb-sk-title" style="width: 110px"></span>
                <span class="wb-sk wb-sk-btn" style="width: 96px"></span>
              </div>
              <div class="wb-sk-chart"></div>
            </div>
            <RiskTrendPanel
              v-else
              :daily-trend="dashboardData?.daily_trend || []"
              :today="dashboardData?.today || ''"
              :selected-day="selectedDay"
              :day-events="dayEvents"
              :day-total="dayTotal"
              :day-has-more="dayHasMore"
              :day-loading="dayLoading"
              :day-error="dayError"
              @select-day="selectTrendDay"
              @clear-day="clearTrendDay"
              @retry-day="retrySelectedDay"
              @open-detail="openRiskDetail"
              @investigate="associateRiskForAi"
              @open-all-risks="router.push('/risks')"
            />
          </div>
        </template>

        <!-- 4. Focal Spotlight & First-Screen Editable AI Analysis Composer -->
        <section
          class="wb-ai-panel wb-enter-once"
          style="--wb-delay: 90ms"
          data-qa="workbench-ai-panel"
          aria-label="AI 质量分析"
        >
          <div class="wb-focus-bar" data-qa="workbench-focus-line">
            <div class="wb-focus-copy">
              <span
                class="wb-focus-dot"
                :class="
                  dashboardStatus === 'ready' && topPriorityRisk
                    ? severityTone(topPriorityRisk.severity)
                    : 'is-neutral'
                "
                aria-hidden="true"
              />
              <template v-if="dashboardStatus === 'loading'">
                <span class="wb-focus-label">当前重点</span>
                <span class="wb-focus-text is-muted">正在同步风险态势…</span>
              </template>
              <template v-else-if="dashboardStatus === 'forbidden'">
                <span class="wb-focus-label">当前重点</span>
                <span class="wb-focus-text is-muted">当前场景无风险看板查看权限，请联系管理员调整授权。</span>
              </template>
              <template v-else-if="dashboardStatus === 'error'">
                <span class="wb-focus-label">当前重点</span>
                <span class="wb-focus-text is-muted">风险看板数据暂不可用，可重试加载或在下方直接提问。</span>
              </template>
              <template v-else-if="topPriorityRisk">
                <span class="wb-focus-label">首要风险</span>
                <span class="wb-focus-text">
                  <strong :class="severityTone(topPriorityRisk.severity)">{{ topPriorityRisk.severity_label || '高' }}风险</strong>
                  「{{ topPriorityRisk.title }}」<template v-if="topPriorityRisk.object_display && topPriorityRisk.object_display !== '—'">· {{ topPriorityRisk.object_display }}</template>（{{ topPriorityRisk.status_label || topPriorityRisk.status }}）
                </span>
              </template>
              <template v-else>
                <span class="wb-focus-label">当前态势</span>
                <span class="wb-focus-text is-muted">无未关闭风险，可直接发起过程巡检或质量趋势查询。</span>
              </template>
            </div>
            <button
              v-if="dashboardStatus === 'ready' && topPriorityRisk && investigationContext?.riskId !== topPriorityRisk.id"
              type="button"
              class="wb-text-action is-primary wb-focus-cta"
              @click="associateRiskForAi(topPriorityRisk)"
            >带入排查 →</button>
          </div>

          <div
            v-if="dynamicSuggestions.length"
            class="wb-dyn-row"
            data-qa="dynamic-suggestions"
          >
            <span class="wb-dyn-prefix">{{ activeFocusRisk ? '建议排查' : '建议切入' }}</span>
            <button
              v-for="item in dynamicSuggestions"
              :key="item.id"
              type="button"
              class="wb-dyn-chip"
              data-qa="dynamic-suggestion"
              title="点击填入下方输入框，可编辑后由你发送"
              @click="applyDynamicSuggestion(item)"
            >{{ item.label }}</button>
          </div>

          <div
            ref="landingComposerRef"
            class="composer wb-composer"
            :class="{ 'is-plan': planMode, 'is-highlighted': composerHighlighted }"
          >
            <!-- Context attachment chip with smooth entry & explicit detach -->
            <Transition name="wb-ctx-slide">
              <div
                v-if="investigationContext?.riskTitle || investigationContext?.riskId"
                class="ctx-attach-bar wb-ctx-bar"
                data-qa="risk-context-bar"
              >
                <div class="wb-ctx-info">
                  <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">
                    <path d="M8.5 11.5l3-3M7 13l-1.5 1.5a2.12 2.12 0 0 1-3-3L4 10m9-3l1.5-1.5a2.12 2.12 0 1 1 3 3L16 10" stroke-linecap="round" />
                  </svg>
                  <span class="wb-ctx-text">
                    已关联风险：「{{ investigationContext.riskTitle || investigationContext.riskId }}」<template v-if="investigationContext.object"> · {{ investigationContext.object }}</template>
                  </span>
                </div>
                <div class="wb-ctx-actions">
                  <button
                    v-if="hasUnsyncedRiskPrompt"
                    type="button"
                    class="wb-ctx-apply"
                    data-qa="apply-risk-prompt"
                    @click="applyAttachedRiskPrompt"
                  >{{ hasManualDraft() ? '追加建议问题' : '填入建议问题' }}</button>
                  <button
                    type="button"
                    class="wb-ctx-clear"
                    data-qa="clear-risk-context"
                    @click="clearInvestigationContext"
                  >解除关联</button>
                </div>
              </div>
            </Transition>

            <!-- Inline "/" Slash Command Menu -->
            <div v-if="slashMenuVisible" class="slash-menu" role="listbox" data-qa="slash-menu">
              <div class="slash-head">快捷指令 · 输入筛选，回车执行</div>
              <button
                v-for="(item, idx) in filteredSlashCommands"
                :key="item.id"
                type="button"
                class="slash-item"
                :class="{ 'is-active': slashActiveIdx === idx }"
                @mouseenter="slashActiveIdx = idx"
                @mousedown.prevent="runSlashCommand(item)"
              >
                <code class="slash-cmd">{{ item.cmd }}</code>
                <span class="slash-label">{{ item.label }}</span>
                <span class="slash-desc">{{ item.desc }}</span>
              </button>
            </div>

            <textarea
              ref="landingTextareaRef"
              v-model="input"
              rows="2"
              data-qa="landing-input"
              data-hotkey-search
              :placeholder="scene === 'smt' ? '输入 SMT 质量分析问题，或输入 / 调出快捷指令…' : '输入质量分析或风险排查问题，例如：核查近 7 天拉力规格裕量（输入 / 调出指令）'"
              @keydown="(e) => onComposerKeydown(e, false)"
            />

            <!-- Self-explanatory active mode / intent hint strip -->
            <div v-if="planMode || smartIntentHint" class="composer-hint-strip">
              <span v-if="planMode" class="mode-explain">
                <strong>规划模式已开启</strong> · 将先输出排查计划卡片，确认后再执行数据工具
              </span>
              <span v-else-if="smartIntentHint" class="intent-nudge">
                <span>{{ smartIntentHint.label }}</span>
                <button type="button" @click="smartIntentHint.run()">{{ smartIntentHint.actionLabel }}</button>
              </span>
            </div>

            <div class="composer-bar">
              <div class="range-wrap" style="position: relative">
                <button class="menu-chip" type="button" data-qa="range-chip" @click.stop="rangeOpen = !rangeOpen; skillOpen = false">
                  {{ rangeLabel() }}
                </button>
                <div class="popover" v-if="rangeOpen" @click.stop>
                  <button type="button" :class="{ on: rangeKey === '24h' }" @click="applyPreset('24h')">
                    <strong>近 24 小时</strong>
                    <span class="pop-sub">适合班次波动与突发异常排查</span>
                  </button>
                  <button type="button" :class="{ on: rangeKey === '7d' }" @click="applyPreset('7d')">
                    <strong>近 7 天</strong>
                    <span class="pop-sub">适合观察趋势漂移与机台对比</span>
                  </button>
                  <button type="button" :class="{ on: rangeKey === 'custom' }" @click="applyPreset('custom', true)">
                    <strong>自定义时间</strong>
                    <span class="pop-sub">精确指定起止时间段</span>
                  </button>
                  <div class="custom-dates" v-if="rangeKey === 'custom'">
                    <label>开始<input type="datetime-local" v-model="customStart" @change="applyCustom" /></label>
                    <label>结束<input type="datetime-local" v-model="customEnd" @change="applyCustom" /></label>
                    <p v-if="rangeError" class="range-error">{{ rangeError }}</p>
                  </div>
                </div>
              </div>
              <div class="skill-wrap" style="position: relative">
                <button
                  class="menu-chip"
                  type="button"
                  data-qa="skill-chip"
                  @click.stop="skillOpen = !skillOpen; rangeOpen = false"
                >
                  {{ selectedSkillLabel }}
                </button>
                <div class="popover" v-if="skillOpen" style="min-width: 248px" @click.stop>
                  <button type="button" :class="{ on: !selectedSkill }" @click="selectedSkill = ''; skillOpen = false">
                    <strong>自动匹配技能</strong>
                    <span class="pop-sub">按提问意图自动加载合适 SOP</span>
                  </button>
                  <button
                    v-for="sk in sceneSkills"
                    :key="sk.name"
                    type="button"
                    :class="{ on: selectedSkill === sk.name }"
                    @click="selectedSkill = sk.name; skillOpen = false"
                  >
                    <strong>{{ sk.title }}</strong>
                    <span v-if="sk.description" class="pop-sub">{{ sk.description }}</span>
                  </button>
                  <button type="button" style="color: var(--accent-2); border-top: 1px solid var(--line); margin-top: 4px; padding-top: 6px" @click="skillOpen = false; router.push('/skills')">
                    管理 / 安装技能…
                  </button>
                </div>
              </div>
              <button
                class="menu-chip plan-toggle"
                :class="{ on: planMode }"
                type="button"
                data-qa="plan-mode-toggle"
                :title="planMode ? '已开启规划模式：先输出排查计划卡片，确认后再执行' : '开启规划模式：先审批排查计划，再逐步执行'"
                @click="planMode = !planMode"
              >
                {{ planMode ? '规划模式：开' : '规划模式' }}
              </button>
              <span class="spacer"></span>
              <span class="composer-kbd-hint"><kbd>/</kbd> 指令 · <kbd>↵</kbd> 发送</span>
              <button
                class="send"
                type="button"
                data-qa="landing-send"
                :disabled="!input.trim() || sending"
                @click="submitLanding"
                aria-label="开始分析"
              >
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 12h14M13 6l6 6-6 6" stroke-linecap="round" stroke-linejoin="round"/></svg>
              </button>
            </div>
          </div>

          <div class="wb-quick-strip" aria-label="常用分析问题">
            <button
              v-for="item in activeSuggestions"
              :key="item.task"
              type="button"
              class="wb-quick-item"
              data-qa="suggestion"
              :title="`${item.hint}（点击直接分析；按住 Shift 点击可先填入输入框编辑）`"
              @click="handleSuggestionClick(item.task, $event)"
            >
              <span class="wb-quick-title">{{ item.task }}</span>
              <span class="wb-quick-hint">{{ item.hint }}</span>
            </button>
          </div>
        </section>
      </div>
    </section>

    <section v-else class="workspace" data-qa="workspace">
      <div class="thread-wrap" ref="threadWrapRef" @scroll.passive="onThreadScroll">
        <div class="thread">
          <TransitionGroup name="turn-enter" tag="div">
            <template v-for="turn in turns" :key="turn.id">
              <div class="turn" v-if="turn.role === 'user'">
                <div class="user-bubble">{{ turn.text }}</div>
              </div>
              <div class="turn assistant" v-else>
                <ToolActivity
                  :status="turn.status"
                  :message="turn.message"
                  :steps="turn.steps"
                  :plan="turn.plan"
                  :error="turn.error"
                  :intent-mode="turn.intentMode"
                  @cancel="cancelActive(turn)"
                  @retry="retryActive(turn)"
                  @edit-prompt="editFailedPrompt(turn)"
                />

                <HitlPrompt
                  v-if="turn.status === 'waiting_input' && turn.pendingInteraction"
                  :interaction="turn.pendingInteraction"
                  :submitting="turn.hitlSubmitting"
                  :error="turn.hitlError"
                  @respond="(p) => respondHitl(turn, p)"
                  @cancel="cancelActive(turn)"
                />

                <div
                  v-if="turn.status && turn.status !== 'completed' && streamingHtml(turn)"
                  class="chat-reply is-streaming"
                  data-qa="streaming-reply"
                >
                  <div class="chat-reply-text" v-html="streamingHtml(turn)"></div>
                  <span class="stream-cursor" aria-hidden="true"></span>
                </div>

                <ReportRenderer v-if="hasReport(turn)" :result="turn.result" :steps="turn.steps" />
                <div v-else-if="turn.status === 'completed' && chatReplyText(turn)" class="chat-reply" data-qa="chat-reply">
                  <div class="chat-reply-text" v-html="chatReplyHtml(turn)"></div>
                  <div v-if="chatKnowledge(turn).length" class="chat-citations">
                    <span class="chat-cite-label">参考知识：</span>
                    <span v-for="(k, idx) in chatKnowledge(turn)" :key="idx" class="chat-cite-pill">
                      {{ k.title }}<template v-if="k.page"> · 第 {{ k.page }} 页</template>
                    </span>
                  </div>
                  <div v-if="usedSkills(turn).length" class="chat-citations">
                    <span class="chat-cite-label">已启用技能：</span>
                    <button
                      v-for="s in usedSkills(turn)"
                      :key="s.name"
                      type="button"
                      class="chat-cite-pill"
                      style="border:0;cursor:pointer"
                      @click="router.push('/skills')"
                    >
                      {{ s.title }}
                    </button>
                  </div>
                  <div v-if="recalledMemories(turn).length" class="chat-citations">
                    <span class="chat-cite-label">参考记忆：</span>
                    <button
                      v-for="m in recalledMemories(turn)"
                      :key="m.id"
                      type="button"
                      class="chat-cite-pill"
                      style="border:0;cursor:pointer"
                      :title="m.content + '（点击管理长期记忆）'"
                      @click="router.push('/memories')"
                    >
                      {{ m.category_label || '记忆' }} · {{ m.content.length > 24 ? m.content.slice(0, 24) + '…' : m.content }}
                    </button>
                  </div>
                  <div v-if="chatSuggestions(turn).length" class="chat-suggestions">
                    <button
                      v-for="item in chatSuggestions(turn)"
                      :key="item"
                      type="button"
                      class="chat-suggest-chip"
                      :disabled="analyzing || sending"
                      @click="startAnalysis(item, true)"
                    >
                      {{ item }}
                    </button>
                  </div>
                </div>
              </div>
            </template>
          </TransitionGroup>
        </div>
      </div>

      <!-- Spatial continuity: floating jump-to-bottom button -->
      <Transition name="cmd-fade">
        <button
          v-if="showScrollBottom"
          type="button"
          class="scroll-bottom-btn"
          @click="scrollThreadToBottom(true)"
        >
          <span v-if="analyzing" class="sb-live-dot" aria-hidden="true"></span>
          {{ analyzing ? '正在生成 · 回到底部' : '回到底部 ↓' }}
        </button>
      </Transition>
    </section>

    <div class="dock" v-if="started">
      <div class="composer docked" :class="{ 'is-plan': planMode }">
        <div v-if="investigationContext?.riskTitle || investigationContext?.riskId" class="ctx-attach-bar">
          <span>关联风险上下文：「{{ investigationContext.riskTitle || investigationContext.riskId }}」</span>
          <button type="button" @click="clearInvestigationContext" aria-label="清除关联上下文">×</button>
        </div>

        <div v-if="slashMenuVisible" class="slash-menu" role="listbox" data-qa="slash-menu">
          <div class="slash-head">快捷指令 · 输入筛选，回车执行</div>
          <button
            v-for="(item, idx) in filteredSlashCommands"
            :key="item.id"
            type="button"
            class="slash-item"
            :class="{ 'is-active': slashActiveIdx === idx }"
            @mouseenter="slashActiveIdx = idx"
            @mousedown.prevent="runSlashCommand(item)"
          >
            <code class="slash-cmd">{{ item.cmd }}</code>
            <span class="slash-label">{{ item.label }}</span>
            <span class="slash-desc">{{ item.desc }}</span>
          </button>
        </div>

        <textarea
          ref="followTextareaRef"
          v-model="draft"
          rows="2"
          :disabled="analyzing"
          data-hotkey-search
          placeholder="继续追问，例如：再看一下不同产品的测量值裕量（输入 / 调出指令）"
          @keydown="(e) => onComposerKeydown(e, true)"
        />
        <div class="composer-bar">
          <div class="seg">
            <button type="button" :class="{ on: scene === 'led' }" @click="onScene('led')">LED</button>
            <button type="button" :class="{ on: scene === 'smt' }" @click="onScene('smt')">SMT 演示</button>
          </div>
          <div class="range-wrap" style="position: relative">
            <button class="menu-chip" type="button" data-qa="range-chip" @click.stop="rangeOpen = !rangeOpen; skillOpen = false">{{ rangeLabel() }}</button>
            <div class="popover" v-if="rangeOpen" @click.stop>
              <button type="button" :class="{ on: rangeKey === '24h' }" @click="applyPreset('24h')">
                <strong>近 24 小时</strong>
                <span class="pop-sub">班次波动与突发异常</span>
              </button>
              <button type="button" :class="{ on: rangeKey === '7d' }" @click="applyPreset('7d')">
                <strong>近 7 天</strong>
                <span class="pop-sub">趋势漂移与机台对比</span>
              </button>
              <button type="button" :class="{ on: rangeKey === 'custom' }" @click="applyPreset('custom', true)">
                <strong>自定义时间</strong>
                <span class="pop-sub">精确起止时间段</span>
              </button>
              <div class="custom-dates" v-if="rangeKey === 'custom'">
                <label>开始<input type="datetime-local" v-model="customStart" @change="applyCustom" /></label>
                <label>结束<input type="datetime-local" v-model="customEnd" @change="applyCustom" /></label>
                <p v-if="rangeError" class="range-error">{{ rangeError }}</p>
              </div>
            </div>
          </div>
          <div class="skill-wrap" style="position: relative">
            <button
              class="menu-chip"
              type="button"
              data-qa="skill-chip"
              @click.stop="skillOpen = !skillOpen; rangeOpen = false"
            >
              {{ selectedSkillLabel }}
            </button>
            <div class="popover" v-if="skillOpen" style="min-width: 248px" @click.stop>
              <button type="button" :class="{ on: !selectedSkill }" @click="selectedSkill = ''; skillOpen = false">
                <strong>自动匹配技能</strong>
                <span class="pop-sub">按提问意图自动加载合适 SOP</span>
              </button>
              <button
                v-for="sk in sceneSkills"
                :key="sk.name"
                type="button"
                :class="{ on: selectedSkill === sk.name }"
                @click="selectedSkill = sk.name; skillOpen = false"
              >
                <strong>{{ sk.title }}</strong>
                <span v-if="sk.description" class="pop-sub">{{ sk.description }}</span>
              </button>
              <button type="button" style="color: var(--accent-2); border-top: 1px solid var(--line); margin-top: 4px; padding-top: 6px" @click="skillOpen = false; router.push('/skills')">
                管理 / 安装技能…
              </button>
            </div>
          </div>
          <button
            class="menu-chip plan-toggle"
            :class="{ on: planMode }"
            type="button"
            data-qa="plan-mode-toggle"
            :title="planMode ? '已开启规划模式：先输出排查计划卡片，确认后再执行' : '开启规划模式：先审批排查计划，再逐步执行'"
            @click="planMode = !planMode"
          >
            {{ planMode ? '规划模式：开' : '规划模式' }}
          </button>
          <span class="spacer"></span>
          <span
            v-if="contextStats"
            class="ctx-pill"
            :class="{ 'is-summarized': contextStats.has_summary, 'is-high': contextRatio >= 75 }"
            :title="contextPillTitle"
          >
            <span class="ctx-bar" aria-hidden="true"><i :style="{ width: `${contextRatio}%` }"></i></span>
            <span>{{ contextPillLabel }}</span>
            <template v-if="contextStats.has_summary"> · 已摘要</template>
          </span>
          <button
            v-if="contextStats?.can_compact"
            class="menu-chip ctx-compact-btn"
            type="button"
            :disabled="compacting || analyzing"
            title="保留最近 2 轮完整对话，将更早轮次折叠进滚动工作摘要"
            @click="handleManualCompact"
          >
            {{ compacting ? '压缩中…' : '压缩上下文' }}
          </button>
          <button class="send" type="button" :disabled="!canSend || !draft.trim()" @click="submitFollow" aria-label="发送">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 12h14M13 6l6 6-6 6" stroke-linecap="round" stroke-linejoin="round"/></svg>
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
/* Workbench landing overrides: completely isolated from legacy centered .home-landing styles */
.home-landing.wb-landing {
  display: block;
  align-items: stretch;
  justify-content: flex-start;
  padding: 14px 24px 24px;
  background: #f3f6fa;
  overflow-y: auto;
  overflow-x: hidden;
  width: 100%;
  height: 100%;
  min-height: 0;
}

.wb-shell {
  width: 100%;
  max-width: 1360px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}

.tabular {
  font-variant-numeric: tabular-nums;
}

/* One-time subtle section entrance (240ms --ease-out, never replayed on refresh) */
@keyframes wb-section-in {
  from {
    opacity: 0;
    transform: translateY(4px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}
.wb-enter-once {
  animation: wb-section-in 240ms var(--ease-out) both;
  animation-delay: var(--wb-delay, 0ms);
}

/* 1. Header Row */
.wb-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  min-height: 36px;
  flex-wrap: wrap;
}
.wb-header-left {
  display: flex;
  align-items: baseline;
  gap: 12px;
  min-width: 0;
  flex-wrap: wrap;
}
.home-landing.wb-landing .wb-title {
  margin: 0;
  font-size: 18px;
  font-weight: 650;
  letter-spacing: -0.02em;
  color: #152238;
  text-align: left;
  line-height: 1.3;
}
.wb-date {
  font-size: 12.5px;
  color: #64748b;
  white-space: nowrap;
}
.wb-header-right {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

/* Single LED/SMT sliding segmented control (180ms --ease-out) */
.wb-scene-seg {
  position: relative;
  display: grid;
  grid-template-columns: 1fr 1fr;
  background: #e7edf5;
  border-radius: 8px;
  padding: 2px;
  isolation: isolate;
}
.wb-scene-thumb {
  position: absolute;
  top: 2px;
  bottom: 2px;
  left: 2px;
  width: calc(50% - 2px);
  border-radius: 6px;
  background: #ffffff;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.08);
  transform: translateX(0);
  transition: transform 180ms var(--ease-out);
  z-index: 0;
  pointer-events: none;
}
.wb-scene-seg.is-smt .wb-scene-thumb {
  transform: translateX(100%);
}
.wb-scene-seg button {
  position: relative;
  z-index: 1;
  border: 0;
  background: transparent;
  padding: 5px 12px;
  border-radius: 6px;
  font-size: 12.5px;
  font-weight: 500;
  color: #5c6b80;
  white-space: nowrap;
  transition: color 180ms var(--ease-out), transform 120ms var(--ease-out);
}
.wb-scene-seg button:hover:not(:disabled) {
  color: #152238;
}
.wb-scene-seg button:active:not(:disabled) {
  transform: scale(0.98);
}
.wb-scene-seg button.on {
  color: #163a5f;
  font-weight: 600;
}
.wb-scene-seg button:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.wb-scene-seg button:focus-visible {
  outline: 2px solid rgba(27, 70, 117, 0.45);
  outline-offset: 1px;
}

.wb-updated {
  font-size: 12px;
  color: #7b8aa0;
  white-space: nowrap;
}
.wb-refresh-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 30px;
  padding: 0 10px;
  border: 0;
  border-radius: 7px;
  background: #ffffff;
  color: #1b4675;
  font-size: 12.5px;
  font-weight: 550;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.05);
  transition: background-color 120ms var(--ease-out), color 120ms var(--ease-out), transform 120ms var(--ease-out);
}
.wb-refresh-btn svg {
  width: 14px;
  height: 14px;
  flex: none;
}
.wb-refresh-btn:hover:not(:disabled) {
  background: #edf4fb;
  color: #123152;
}
.wb-refresh-btn:active:not(:disabled) {
  transform: scale(0.97);
}
.wb-refresh-btn:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.wb-refresh-btn:focus-visible {
  outline: 2px solid rgba(27, 70, 117, 0.45);
  outline-offset: 2px;
}
.wb-refresh-btn.is-busy svg {
  animation: wb-spin 0.8s linear infinite;
}
@keyframes wb-spin {
  to {
    transform: rotate(360deg);
  }
}

/* 2. Forbidden / Error State Panels */
.wb-state-panel {
  display: flex;
  align-items: flex-start;
  gap: 14px;
  background: #ffffff;
  border-radius: 10px;
  padding: 18px 20px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}
.wb-state-icon {
  width: 34px;
  height: 34px;
  border-radius: 8px;
  display: grid;
  place-items: center;
  flex: none;
  background: #eef2f7;
  color: #5c6b80;
}
.wb-state-panel.is-error .wb-state-icon {
  background: #fef2f2;
  color: #c03221;
}
.wb-state-icon svg {
  width: 18px;
  height: 18px;
}
.wb-state-body h2 {
  margin: 0 0 4px;
  font-size: 14.5px;
  font-weight: 600;
  color: #152238;
}
.wb-state-body p {
  margin: 0;
  font-size: 13px;
  color: #5c6b80;
  line-height: 1.55;
}
.wb-state-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 10px;
  flex-wrap: wrap;
}
.wb-action-btn {
  height: 30px;
  padding: 0 12px;
  border: 0;
  border-radius: 7px;
  background: #163a5f;
  color: #ffffff;
  font-size: 12.5px;
  font-weight: 550;
  transition: background-color 120ms var(--ease-out), transform 120ms var(--ease-out);
}
.wb-action-btn:hover {
  background: #1e4d7a;
}
.wb-action-btn:active {
  transform: scale(0.98);
}

/* 3. Unified Horizontal KPI Strip (shared surface, hairline separators, tabular alignment) */
.wb-kpi-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  background: #ffffff;
  border-radius: 10px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
  overflow: hidden;
}
.wb-kpi-cell {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  justify-content: center;
  gap: 3px;
  padding: 12px 18px;
  border: 0;
  background: transparent;
  text-align: left;
  min-height: 58px;
  transition: background-color 120ms var(--ease-out);
}
.wb-kpi-cell + .wb-kpi-cell::before {
  content: '';
  position: absolute;
  left: 0;
  top: 12px;
  bottom: 12px;
  width: 1px;
  background: #e7edf4;
}
.wb-kpi-cell.is-clickable:hover {
  background: #f7faff;
}
.wb-kpi-cell.is-clickable:active {
  background: #eff5fc;
}
.wb-kpi-cell.is-clickable:focus-visible {
  outline: 2px solid rgba(27, 70, 117, 0.45);
  outline-offset: -2px;
}
.wb-kpi-cell.is-active {
  background: #f0f5fc;
}
.wb-kpi-cell.is-updated {
  animation: wb-kpi-flash 640ms var(--ease-out);
}
@keyframes wb-kpi-flash {
  0% {
    background: #e4effb;
  }
  100% {
    background: transparent;
  }
}
.wb-kpi-label {
  font-size: 12px;
  font-weight: 500;
  color: #64748b;
  line-height: 1.25;
}
.wb-kpi-value {
  font-size: 22px;
  font-weight: 650;
  letter-spacing: -0.025em;
  color: #152238;
  line-height: 1.15;
}
.wb-kpi-value.is-warn {
  color: #c26a11;
}
.wb-kpi-value.is-danger {
  color: #c03221;
}

/* 4. Main 60/40 Workspace Grid */
.wb-main-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.5fr) minmax(0, 1fr);
  gap: 12px;
  align-items: start;
}

.wb-priority-panel,
.wb-trend-skeleton {
  background: #ffffff;
  border-radius: 10px;
  padding: 16px 18px;
  min-width: 0;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}
.wb-panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}
.wb-panel-title-group {
  display: flex;
  align-items: baseline;
  gap: 8px;
  min-width: 0;
  flex-wrap: wrap;
}
.wb-panel-title {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: #152238;
  letter-spacing: -0.01em;
}
.wb-panel-meta {
  font-size: 12px;
  color: #64748b;
}

.wb-text-action {
  border: 0;
  background: transparent;
  padding: 3px 6px;
  border-radius: 5px;
  font-size: 12.5px;
  font-weight: 550;
  color: #1b4675;
  white-space: nowrap;
  transition: background-color 120ms var(--ease-out), color 120ms var(--ease-out), transform 120ms var(--ease-out);
}
.wb-text-action:hover {
  background: #edf4fb;
  color: #123152;
}
.wb-text-action:active {
  transform: scale(0.97);
}
.wb-text-action:focus-visible {
  outline: 2px solid rgba(27, 70, 117, 0.45);
  outline-offset: 1px;
}
.wb-text-action.is-primary {
  font-weight: 600;
}

/* Priority List: event title first, muted secondary metadata, no tag spam */
.wb-priority-list {
  list-style: none;
  margin: 0;
  padding: 0;
  max-height: 224px;
  overflow-y: auto;
}
.wb-priority-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 9px 6px;
  border-top: 1px solid #eef2f7;
  border-radius: 6px;
  transition: background-color 120ms var(--ease-out);
}
.wb-priority-row:first-child {
  border-top: 0;
  padding-top: 5px;
}
.wb-priority-row:hover {
  background: #f6f9fc;
}
.wb-priority-row.is-selected {
  background: #eef4fb;
}
.wb-row-main {
  min-width: 0;
  flex: 1;
}
.wb-row-title-line {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.wb-sev-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  flex: none;
  background: #94a3b8;
}
.wb-sev-dot.is-high {
  background: #c03221;
}
.wb-sev-dot.is-medium {
  background: #c26a11;
}
.wb-row-title {
  font-size: 13.5px;
  font-weight: 600;
  color: #152238;
  line-height: 1.35;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.wb-row-meta {
  display: flex;
  align-items: center;
  gap: 5px;
  margin-top: 3px;
  padding-left: 14px;
  font-size: 12px;
  color: #64748b;
  flex-wrap: wrap;
}
.wb-row-sev.is-high {
  color: #c03221;
  font-weight: 550;
}
.wb-row-sev.is-medium {
  color: #c26a11;
  font-weight: 550;
}
.wb-row-sev.is-low {
  color: #64748b;
}
.wb-meta-dot {
  color: #cbd5e1;
}
.wb-row-obj {
  max-width: 180px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.wb-row-actions {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex: none;
}

/* Empty State inside Priority Panel */
.wb-empty-panel {
  padding: 18px 4px 10px;
}
.wb-empty-title {
  margin: 0 0 4px;
  font-size: 13.5px;
  font-weight: 600;
  color: #152238;
}
.wb-empty-desc {
  margin: 0 0 12px;
  font-size: 12.5px;
  color: #64748b;
  line-height: 1.55;
}
.wb-empty-links {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

/* 5. Focal Spotlight & AI Analysis Panel */
.wb-ai-panel {
  background: #ffffff;
  border-radius: 10px;
  padding: 14px 18px 16px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
  overflow: visible;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.wb-focus-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 24px;
}
.wb-focus-copy {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex: 1;
  font-size: 13px;
  line-height: 1.4;
}
.wb-focus-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex: none;
  background: #94a3b8;
}
.wb-focus-dot.is-high {
  background: #c03221;
}
.wb-focus-dot.is-medium {
  background: #c26a11;
}
.wb-focus-dot.is-neutral {
  background: #1b4675;
}
.wb-focus-label {
  font-size: 12px;
  font-weight: 600;
  color: #5c6b80;
  flex: none;
}
.wb-focus-text {
  color: #152238;
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.wb-focus-text.is-muted {
  color: #5c6b80;
  font-weight: 450;
}
.wb-focus-text strong.is-high {
  color: #c03221;
  font-weight: 600;
}
.wb-focus-text strong.is-medium {
  color: #c26a11;
  font-weight: 600;
}
.wb-focus-cta {
  flex: none;
}

/* Dynamic investigation chips */
.wb-dyn-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.wb-dyn-prefix {
  font-size: 12px;
  color: #7b8aa0;
  margin-right: 2px;
  flex: none;
}
.wb-dyn-chip {
  border: 0;
  background: #f0f5fc;
  color: #1b4675;
  border-radius: 6px;
  padding: 4px 10px;
  font-size: 12px;
  font-weight: 500;
  line-height: 1.35;
  transition: background-color 120ms var(--ease-out), color 120ms var(--ease-out), transform 120ms var(--ease-out);
}
.wb-dyn-chip:hover {
  background: #e1ecf9;
  color: #123152;
}
.wb-dyn-chip:active {
  transform: scale(0.98);
}
.wb-dyn-chip:focus-visible {
  outline: 2px solid rgba(27, 70, 117, 0.45);
  outline-offset: 1px;
}

/* Real composer adapted cleanly to full-width workbench */
.wb-composer {
  width: 100%;
  max-width: none;
  border-radius: 10px;
  border: 1px solid #d5dfe9;
  background: #fafcff;
  box-shadow: none;
  padding: 4px 6px 6px;
  overflow: visible;
  transition: border-color 180ms var(--ease-out), background-color 180ms var(--ease-out), box-shadow 180ms var(--ease-out);
}
.wb-composer:focus-within {
  background: #ffffff;
  border-color: #1b4675;
  box-shadow: 0 0 0 3px rgba(27, 70, 117, 0.1);
}
.wb-composer.is-plan {
  border-color: rgba(27, 70, 117, 0.45);
}
.wb-composer.is-highlighted {
  background: #ffffff;
  border-color: #1b4675;
  box-shadow: 0 0 0 3px rgba(27, 70, 117, 0.16);
}
.wb-composer textarea {
  padding: 10px 12px 6px;
  min-height: 52px;
  font-size: 14px;
  line-height: 1.5;
}
.wb-composer .composer-bar {
  padding: 2px 6px 2px 8px;
  flex-wrap: wrap;
}
.wb-composer .popover {
  z-index: 32;
}
.wb-composer .send {
  width: 34px;
  height: 34px;
  background: #163a5f;
  transition: background-color 120ms var(--ease-out), transform 120ms var(--ease-out), opacity 120ms var(--ease-out);
}
.wb-composer .send:hover:not(:disabled) {
  background: #1e4d7a;
}
.wb-composer .send:active:not(:disabled) {
  transform: scale(0.96);
}

/* Context attach bar smooth entry (180ms --ease-out) */
.wb-ctx-slide-enter-active,
.wb-ctx-slide-leave-active {
  transition: opacity 180ms var(--ease-out), transform 180ms var(--ease-out);
}
.wb-ctx-slide-enter-from,
.wb-ctx-slide-leave-to {
  opacity: 0;
  transform: translateY(-4px);
}
.wb-ctx-bar {
  margin: 4px 6px 2px;
  padding: 6px 10px;
  border-radius: 7px;
  background: #edf4fb;
  color: #163a5f;
  font-size: 12px;
}
.wb-ctx-info {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  flex: 1;
}
.wb-ctx-info svg {
  width: 14px;
  height: 14px;
  flex: none;
  color: #1b4675;
}
.wb-ctx-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.wb-ctx-actions {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex: none;
}
.wb-ctx-apply,
.wb-ctx-clear {
  width: auto;
  height: auto;
  border: 0;
  background: transparent;
  padding: 2px 6px;
  border-radius: 5px;
  font-size: 12px;
  font-weight: 550;
  color: #1b4675;
  white-space: nowrap;
  transition: background-color 120ms var(--ease-out);
}
.wb-ctx-apply:hover,
.wb-ctx-clear:hover {
  background: rgba(22, 58, 95, 0.1);
}

/* Original Quick Questions Strip (quiet, clean, zero card clutter) */
.wb-quick-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
  padding-top: 2px;
}
.wb-quick-item {
  border: 0;
  border-radius: 7px;
  background: #f6f9fc;
  padding: 8px 10px;
  text-align: left;
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  transition: background-color 120ms var(--ease-out), transform 120ms var(--ease-out);
}
.wb-quick-item:hover {
  background: #edf4fb;
}
.wb-quick-item:active {
  transform: scale(0.99);
}
.wb-quick-item:focus-visible {
  outline: 2px solid rgba(27, 70, 117, 0.45);
  outline-offset: 1px;
}
.wb-quick-title {
  font-size: 12.5px;
  font-weight: 550;
  color: #152238;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.wb-quick-hint {
  font-size: 11.5px;
  color: #64748b;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* Skeletons */
.wb-sk {
  display: block;
  border-radius: 5px;
  background: linear-gradient(90deg, #edf1f6 25%, #f6f9fc 50%, #edf1f6 75%);
  background-size: 200% 100%;
  animation: wb-shimmer 1.3s ease-in-out infinite;
}
@keyframes wb-shimmer {
  0% {
    background-position: 200% 0;
  }
  100% {
    background-position: -200% 0;
  }
}
.wb-sk-label {
  width: 68px;
  height: 11px;
}
.wb-sk-num {
  width: 44px;
  height: 22px;
  margin-top: 4px;
}
.wb-priority-skeleton {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 6px 0;
}
.wb-sk-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.wb-sk-col {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.wb-sk-title {
  height: 13px;
}
.wb-sk-meta {
  height: 10px;
}
.wb-sk-btn {
  width: 72px;
  height: 18px;
  flex: none;
}
.wb-sk-chart {
  height: 158px;
  border-radius: 8px;
  background: #f3f6fa;
}

/* Responsive: 1280px, tablet <=980px, mobile 390px */
@media (max-width: 1280px) {
  .home-landing.wb-landing {
    padding: 12px 18px 20px;
  }
  .wb-kpi-cell {
    padding: 11px 14px;
  }
  .wb-quick-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 980px) {
  .wb-main-grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .wb-priority-list {
    max-height: none;
  }
  .wb-kpi-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .wb-kpi-cell:nth-child(3)::before {
    display: none;
  }
  .wb-kpi-cell:nth-child(n + 3) {
    border-top: 1px solid #e7edf4;
  }
}

@media (max-width: 520px) {
  .home-landing.wb-landing {
    padding: 10px 12px 24px;
  }
  .wb-header {
    gap: 8px;
  }
  .wb-header-right {
    width: 100%;
    justify-content: space-between;
  }
  .wb-updated {
    display: none;
  }
  .wb-kpi-cell {
    padding: 10px 12px;
    min-height: 52px;
  }
  .wb-kpi-value {
    font-size: 20px;
  }
  .wb-priority-panel,
  .wb-ai-panel {
    padding: 13px 12px;
  }
  .wb-priority-row {
    flex-direction: column;
    align-items: flex-start;
    gap: 5px;
    padding: 9px 2px;
  }
  .wb-row-actions {
    padding-left: 14px;
  }
  .wb-focus-bar {
    flex-direction: column;
    align-items: flex-start;
    gap: 4px;
  }
  .wb-focus-text {
    white-space: normal;
  }
  .wb-ctx-bar {
    flex-direction: column;
    align-items: flex-start;
    gap: 6px;
  }
  .wb-ctx-text {
    white-space: normal;
  }
  .wb-composer .popover {
    max-width: calc(100vw - 36px);
  }
  .wb-quick-strip {
    grid-template-columns: minmax(0, 1fr);
  }
}

/* Local reduced-motion support: disable new animations & smooth scrolling, retain static feedback */
@media (prefers-reduced-motion: reduce) {
  .home-landing.wb-landing {
    scroll-behavior: auto !important;
  }
  .wb-enter-once,
  .wb-kpi-cell.is-updated,
  .wb-refresh-btn.is-busy svg,
  .wb-sk {
    animation: none !important;
  }
  .wb-scene-thumb,
  .wb-scene-seg button,
  .wb-refresh-btn,
  .wb-action-btn,
  .wb-kpi-cell,
  .wb-text-action,
  .wb-priority-row,
  .wb-dyn-chip,
  .wb-composer,
  .wb-composer .send,
  .wb-ctx-apply,
  .wb-ctx-clear,
  .wb-quick-item,
  .wb-ctx-slide-enter-active,
  .wb-ctx-slide-leave-active {
    transition: none !important;
  }
}
</style>
