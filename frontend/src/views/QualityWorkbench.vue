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
  listSkills,
  respondAnalysisJob,
  retryAnalysisJob,
} from '../api/client'
import HitlPrompt from '../components/HitlPrompt.vue'
import ReportRenderer from '../components/report/ReportRenderer.vue'
import ToolActivity from '../components/ToolActivity.vue'
import LoadingState from '../components/ui/LoadingState.vue'
import { registerPageCommands } from '../stores/commands'
import {
  currentScene,
  pendingWorkbenchAction,
  refreshWorkspacePulse,
  setPageBreadcrumb,
  setRunningAnalysis,
  workspacePulse,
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
import { showToast } from '../stores/undo'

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
        onScene('led')
        showToast({ message: '已切换至 LED 封装场景', duration: 2000 })
      },
    },
    {
      id: 'smt',
      cmd: '/smt',
      label: '场景：SMT 演示',
      desc: '切换至 SMT 演示数据与近 24 小时窗口',
      run: () => {
        onScene('smt')
        showToast({ message: '已切换至 SMT 演示场景', duration: 2000 })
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

function onScene(next: 'led' | 'smt') {
  scene.value = next
  currentScene.value = next
  applyPreset(next === 'smt' ? '24h' : '7d')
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
  const text = input.value.trim()
  if (!text) return
  input.value = ''
  startAnalysis(text)
}

function submitFollow() {
  const text = draft.value.trim()
  if (!text) return
  draft.value = ''
  startAnalysis(text, true)
}

function handleSuggestionClick(task: string, ev?: MouseEvent) {
  // Shift+Click prefills into composer for editing; normal click executes intent immediately
  if (ev?.shiftKey) {
    input.value = task
    nextTick(() => landingTextareaRef.value?.focus())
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
}

function applyPendingPrompt() {
  if (!pendingPrompt.value) return
  if (started.value) draft.value = pendingPrompt.value
  else input.value = pendingPrompt.value
  pendingPrompt.value = ''
  nextTick(() => {
    ;(started.value ? followTextareaRef.value : landingTextareaRef.value)?.focus()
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

let unregisterCommands: (() => void) | null = null

onMounted(async () => {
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
          onScene(scene.value === 'led' ? 'smt' : 'led')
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
})

onBeforeUnmount(() => {
  unregisterCommands?.()
  stopTracking()
  document.removeEventListener('click', onDocClick)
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

    <section v-else-if="!started" class="home-landing" data-qa="landing">
      <!-- Context-aware live operational pulse -->
      <div v-if="workspacePulse.loaded && (workspacePulse.pendingRisks > 0 || workspacePulse.enabledSchedules > 0)" class="landing-pulse">
        <button
          v-if="workspacePulse.pendingRisks > 0"
          type="button"
          class="pulse-chip is-warn"
          @click="startAnalysis('排查当前待确认的质量风险，按严重程度给出核查优先级')"
        >
          <i class="pulse-dot"></i>
          <span>{{ workspacePulse.pendingRisks }} 项待确认风险</span>
          <span class="pulse-cta">一键排查 →</span>
        </button>
        <button
          v-if="workspacePulse.enabledSchedules > 0"
          type="button"
          class="pulse-chip"
          @click="router.push('/schedules')"
        >
          <span>{{ workspacePulse.enabledSchedules }} 项自动巡检运行中</span>
        </button>
      </div>

      <h1>质量分析助手</h1>
      <p class="lede">
        基于 MOM 生产质量数据，发现异常、调查问题并识别潜在风险。
      </p>

      <div class="composer" :class="{ 'is-plan': planMode }">
        <!-- Context attachment chip when coming from a Risk -->
        <div v-if="investigationContext?.riskTitle || investigationContext?.riskId" class="ctx-attach-bar">
          <span>正在围绕风险「{{ investigationContext.riskTitle || investigationContext.riskId }}」继续调查</span>
          <button type="button" @click="clearInvestigationContext" aria-label="清除关联上下文">×</button>
        </div>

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
          rows="3"
          data-qa="landing-input"
          data-hotkey-search
          :placeholder="scene === 'smt' ? '描述 SMT 产线质量问题，或输入 / 调出快捷指令…' : '描述你想了解的质量问题，例如：近一周拉力是否在接近规格下限？（输入 / 调出指令）'"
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
          <div class="seg" aria-label="业务场景">
            <button type="button" :class="{ on: scene === 'led' }" title="LED 封装产线（拉力、推力、固晶/焊线）" @click="onScene('led')">LED</button>
            <button type="button" :class="{ on: scene === 'smt' }" title="SMT 贴片与回流焊演示产线" @click="onScene('smt')">SMT 演示</button>
          </div>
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
          <button class="send" type="button" :disabled="!input.trim()" @click="submitLanding" aria-label="开始分析">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 12h14M13 6l6 6-6 6" stroke-linecap="round" stroke-linejoin="round"/></svg>
          </button>
        </div>
      </div>

      <div class="suggest">
        <button
          v-for="item in activeSuggestions"
          :key="item.task"
          type="button"
          data-qa="suggestion"
          title="点击直接分析；按住 Shift 点击可先填入输入框编辑"
          @click="handleSuggestionClick(item.task, $event)"
        >
          <div class="suggest-head">
            <strong>{{ item.task }}</strong>
            <em class="suggest-tag">{{ item.tag }}</em>
          </div>
          <span>{{ item.hint }}</span>
        </button>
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
