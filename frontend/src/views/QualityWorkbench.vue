<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import DOMPurify from 'dompurify'
import { marked } from 'marked'
import {
  analyzeQuality,
  cancelAnalysisJob,
  getAnalysisJob,
  retryAnalysisJob,
} from '../api/client'
import ReportRenderer from '../components/report/ReportRenderer.vue'
import ToolActivity from '../components/ToolActivity.vue'
import {
  commitDraftIfNeeded,
  currentId,
  currentThreadId,
  enterDraft,
  openConversation,
  pendingPrompt,
  refreshConversations,
} from '../stores/session'

type RangeKey = '24h' | '7d' | 'custom'
type JobStatus = '' | 'queued' | 'running' | 'cancelling' | 'completed' | 'failed' | 'cancelled'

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
  intentMode?: 'chat' | 'analysis'
}

const SUGGESTIONS = [
  { task: '分析近期生产质量', hint: '看当前窗口的检验状况与局限' },
  { task: '识别潜在质量风险', hint: '即使合格率很高，也检查过程波动' },
  { task: '对比不同设备质量表现', hint: '找出设备之间的差异' },
  { task: '分析拉力、推力质量趋势', hint: '关注测量值是否靠近规格下限' },
]

const scene = ref<'led' | 'smt'>('led')
const rangeKey = ref<RangeKey>('7d')
const startTime = ref('')
const endTime = ref('')
const customStart = ref('')
const customEnd = ref('')
const input = ref('')
const draft = ref('')
const rangeOpen = ref(false)
const turns = ref<Turn[]>([])
const activeJobId = ref('')
let pollTimer: number | null = null
let activeEventSource: EventSource | null = null
const threadWrapRef = ref<HTMLElement | null>(null)
const route = useRoute()
const router = useRouter()
const loadingSession = ref(false)
const sending = ref(false)
const skipRestoreFor = ref('')
const turnsCache = new Map<string, Turn[]>()
const jobOwners = new Map<string, { sessionId: string; turnId: string }>()

const started = computed(() => turns.value.length > 0)
const lastAssistant = computed(() => [...turns.value].reverse().find((t) => t.role === 'assistant'))
const analyzing = computed(() => ['queued', 'running', 'cancelling'].includes(lastAssistant.value?.status || ''))
const canSend = computed(() => !analyzing.value && !sending.value && !!(draft.value.trim() || (!started.value && input.value.trim())))

function hasReport(turn?: Turn) {
  if (!turn?.result) return false
  if (turn.result.response_type === 'chat') return false
  const report = turn.result.report
  return !!(report && typeof report === 'object' && Object.keys(report).length > 0)
}

function chatReplyText(turn?: Turn) {
  if (!turn) return ''
  return turn.result?.reply || turn.text || ''
}

function chatReplyHtml(turn?: Turn): string {
  const raw = chatReplyText(turn)
  if (!raw) return ''
  const html = marked.parse(raw, { async: false, breaks: true }) as string
  return DOMPurify.sanitize(html)
}

function streamingHtml(turn?: Turn): string {
  const raw = (turn?.streamingText || '').replace(/^(?:\*\*)?报告标题(?:\*\*)?\s*[:：].*\n+/, '')
  if (!raw.trim()) return ''
  const html = marked.parse(raw, { async: false, breaks: true }) as string
  return DOMPurify.sanitize(html)
}

function scrollThreadToBottom() {
  const el = threadWrapRef.value
  if (!el) return
  const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 180
  if (nearBottom) {
    el.scrollTop = el.scrollHeight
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

function applyCustom() {
  if (!customStart.value || !customEnd.value) return
  startTime.value = toUtcZ(new Date(customStart.value))
  endTime.value = toUtcZ(new Date(customEnd.value))
  rangeKey.value = 'custom'
}

function onScene(next: 'led' | 'smt') {
  scene.value = next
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
  return body
}

function stopPoll() {
  if (pollTimer != null) {
    window.clearInterval(pollTimer)
    pollTimer = null
  }
}

function stopStream() {
  if (activeEventSource) {
    activeEventSource.close()
    activeEventSource = null
  }
}

function stopTracking() {
  stopStream()
  stopPoll()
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
  const calls = job.result?.tool_calls || job.progress?.calls || job.result?.report?.investigation || []
  if (calls.length) {
    turn.steps = calls.map((c: any) => ({ ...c, status: c.status || 'done' }))
  }
  if (job.result) {
    turn.result = job.result
    if (job.result.reply) turn.text = job.result.reply
    turn.streamingText = ''
  }
  if (job.status === 'failed') turn.error = job.error ? `分析失败：${job.error}` : '分析失败，请重试。'
  if (job.status === 'cancelled') turn.error = '分析已取消。'
  if (['completed', 'failed', 'cancelled'].includes(job.status)) {
    stopTracking()
    if (job.status === 'completed') {
      refreshConversations().catch(() => {})
      // LLM 异步生成会话标题后，延迟再刷新一次侧边栏标题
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
      const turn = findTurn(jobId)
      if (turn) {
        turn.status = 'failed'
        turn.error = res.message || '无法读取分析进度'
      }
    }
  } catch (e: any) {
    const turn = findTurn(jobId)
    if (turn) {
      turn.status = 'failed'
      turn.error = e?.response?.data?.message || e.message || '无法读取分析进度'
    }
  }
}

function startPoll(jobId: string) {
  stopPoll()
  pollTimer = window.setInterval(() => poll(jobId), 450)
  poll(jobId)
}

function startStream(jobId: string) {
  stopTracking()
  if (typeof EventSource === 'undefined') {
    startPoll(jobId)
    return
  }
  const es = new EventSource(`/api/agent/jobs/${encodeURIComponent(jobId)}/stream`)
  activeEventSource = es
  let finished = false

  es.addEventListener('status', (ev: MessageEvent) => {
    const turn = findTurn(jobId)
    if (!turn) return
    try {
      const data = JSON.parse(ev.data)
      if (turn.status === 'queued') turn.status = 'running'
      if (data.message) turn.message = data.message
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
      nextTick(scrollThreadToBottom)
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
      nextTick(scrollThreadToBottom)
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
        nextTick(scrollThreadToBottom)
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
    stopStream()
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
    stopStream()
    // SSE 连接断开时无缝回退轮询，保证不丢结果
    startPoll(jobId)
  }
}

async function startAnalysis(task: string, followUp = false) {
  const text = task.trim()
  if (!text || analyzing.value || sending.value) return
  sending.value = true
  rangeOpen.value = false
  const followId = followUp
    ? [...turns.value].reverse().find((t) => t.role === 'assistant' && t.result?.analysis_id)?.result?.analysis_id
    : undefined
  const user: Turn = { id: `u-${Date.now()}`, role: 'user', text }
  const assistant: Turn = {
    id: `a-${Date.now()}`,
    role: 'assistant',
    text: '',
    status: 'queued',
    message: '正在处理',
    steps: [],
  }
  try {
    const conv = await commitDraftIfNeeded(text, scene.value)
    // 必须先写入 turns 与缓存，再切换路由查询参数，避免 watch(route.query.c) 触发 restoreFromQuery 用空消息覆盖首轮对话
    turns.value.push(user, assistant)
    turnsCache.set(conv.id, turns.value)
    skipRestoreFor.value = conv.id
    if (route.query.c !== conv.id) {
      await router.replace({ path: '/', query: { ...route.query, c: conv.id } })
    } else {
      skipRestoreFor.value = ''
    }
    if (turns.value.length === 2) await nextTick()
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
  startAnalysis(text)
  input.value = ''
}

function submitFollow() {
  const text = draft.value.trim()
  if (!text) return
  startAnalysis(text, true)
  draft.value = ''
}

async function cancelActive() {
  const jobId = lastAssistant.value?.jobId || activeJobId.value
  if (!jobId) return
  const turn = findTurn(jobId)
  if (turn) turn.status = 'cancelling'
  try {
    const res = await cancelAnalysisJob(jobId)
    if (res.ok) applyJobToTurn(res.data)
  } catch (e: any) {
    if (turn) turn.error = e?.response?.data?.message || e.message || '取消失败'
  }
}

async function retryActive() {
  const jobId = lastAssistant.value?.jobId || activeJobId.value
  if (!jobId) return
  const turn = lastAssistant.value
  if (turn) {
    turn.status = 'queued'
    turn.error = ''
    turn.message = '正在重新开始分析'
  }
  try {
    const res = await retryAnalysisJob(jobId)
    if (!res.ok || !res.data?.job_id) {
      if (turn) {
        turn.status = 'failed'
        turn.error = res.message || '重试失败'
      }
      return
    }
    if (turn) turn.jobId = res.data.job_id
    activeJobId.value = res.data.job_id
    applyJobToTurn(res.data)
    if (!['completed', 'failed', 'cancelled'].includes(res.data.status)) startStream(res.data.job_id)
  } catch (e: any) {
    if (turn) {
      turn.status = 'failed'
      turn.error = e?.response?.data?.message || e.message || '重试失败'
    }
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
    message: '',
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
    return
  }
  if (skipRestoreFor.value === convId) {
    skipRestoreFor.value = ''
    return
  }
  const cached = turnsCache.get(convId)
  if (cached && cached.some((t) => ['queued', 'running', 'cancelling'].includes(t.status || ''))) {
    turns.value = cached
    return
  }
  loadingSession.value = true
  try {
    const item = await openConversation(convId)
    const loaded = turnsFromMessages(item.messages || [])
    const latestCached = turnsCache.get(convId)
    if (
      latestCached &&
      (latestCached.length > loaded.length ||
        latestCached.some((t) => ['queued', 'running', 'cancelling'].includes(t.status || '')))
    ) {
      turns.value = latestCached
    } else {
      turns.value = loaded
      turnsCache.set(convId, loaded)
    }
    const last = [...turns.value].reverse().find((t) => t.role === 'assistant')
    if (last?.jobId && last.status && ['queued', 'running', 'cancelling'].includes(last.status)) {
      startStream(last.jobId)
    }
  } finally {
    loadingSession.value = false
  }
}

function onDocClick(e: MouseEvent) {
  const t = e.target as HTMLElement
  if (!t.closest('.range-wrap')) rangeOpen.value = false
}

watch(
  () => route.query.c,
  (id) => {
    restoreFromQuery(typeof id === 'string' ? id : '').catch(() => {})
  },
)

onMounted(async () => {
  applyPreset('7d')
  document.addEventListener('click', onDocClick)
  try {
    await refreshConversations()
  } catch {
    /* ignore */
  }
  const qid = typeof route.query.c === 'string' ? route.query.c : ''
  if (qid) await restoreFromQuery(qid)
  else enterDraft()
  applyPendingPrompt()
})

function applyPendingPrompt() {
  if (!pendingPrompt.value) return
  if (started.value) draft.value = pendingPrompt.value
  else input.value = pendingPrompt.value
  pendingPrompt.value = ''
}

watch(pendingPrompt, (value) => {
  if (value) applyPendingPrompt()
})

onBeforeUnmount(() => {
  stopTracking()
  document.removeEventListener('click', onDocClick)
})
</script>

<template>
  <div class="home">
    <section v-if="!started" class="home-landing" data-qa="landing">
      <h1>质量分析助手</h1>
      <p class="lede">基于 MOM 生产质量数据，发现异常、调查问题并识别潜在风险。</p>

      <div class="composer">
        <textarea
          v-model="input"
          rows="3"
          data-qa="landing-input"
          placeholder="描述你想了解的质量问题，例如：近一周拉力是否在接近规格下限？"
          @keydown.enter.exact.prevent="submitLanding"
        />
        <div class="composer-bar">
          <div class="seg" aria-label="业务场景">
            <button type="button" :class="{ on: scene === 'led' }" @click="onScene('led')">LED</button>
            <button type="button" :class="{ on: scene === 'smt' }" @click="onScene('smt')">SMT 演示</button>
          </div>
          <div class="range-wrap" style="position: relative">
            <button class="menu-chip" type="button" data-qa="range-chip" @click.stop="rangeOpen = !rangeOpen">
              {{ rangeLabel() }}
            </button>
            <div class="popover" v-if="rangeOpen" @click.stop>
              <button type="button" :class="{ on: rangeKey === '24h' }" @click="applyPreset('24h')">近 24 小时</button>
              <button type="button" :class="{ on: rangeKey === '7d' }" @click="applyPreset('7d')">近 7 天</button>
              <button type="button" :class="{ on: rangeKey === 'custom' }" @click="applyPreset('custom', true)">自定义时间</button>
              <div class="custom-dates" v-if="rangeKey === 'custom'">
                <label>开始<input type="datetime-local" v-model="customStart" @change="applyCustom" /></label>
                <label>结束<input type="datetime-local" v-model="customEnd" @change="applyCustom" /></label>
              </div>
            </div>
          </div>
          <span class="spacer"></span>
          <button class="send" type="button" :disabled="!input.trim()" @click="submitLanding" aria-label="开始分析">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 12h14M13 6l6 6-6 6" stroke-linecap="round" stroke-linejoin="round"/></svg>
          </button>
        </div>
      </div>

      <div class="suggest">
        <button v-for="item in SUGGESTIONS" :key="item.task" type="button" data-qa="suggestion" @click="startAnalysis(item.task)">
          {{ item.task }}
          <span>{{ item.hint }}</span>
        </button>
      </div>
    </section>

    <section v-else class="workspace" data-qa="workspace">
      <div class="thread-wrap" ref="threadWrapRef">
        <div class="thread">
          <template v-for="turn in turns" :key="turn.id">
            <div class="turn" v-if="turn.role === 'user'">
              <div class="user-bubble">{{ turn.text }}</div>
            </div>
            <div class="turn assistant" v-else>
              <ToolActivity
                :status="turn.status"
                :message="turn.message"
                :steps="turn.steps"
                :error="turn.error"
                :intent-mode="turn.intentMode"
                @cancel="cancelActive"
                @retry="retryActive"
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
        </div>
      </div>
    </section>

    <div class="dock" v-if="started">
      <div class="composer docked">
        <textarea
          v-model="draft"
          rows="2"
          :disabled="analyzing"
          placeholder="继续追问，例如：再看一下不同产品的测量值裕量"
          @keydown.enter.exact.prevent="submitFollow"
        />
        <div class="composer-bar">
          <div class="seg">
            <button type="button" :class="{ on: scene === 'led' }" @click="onScene('led')">LED</button>
            <button type="button" :class="{ on: scene === 'smt' }" @click="onScene('smt')">SMT 演示</button>
          </div>
          <div class="range-wrap" style="position: relative">
            <button class="menu-chip" type="button" data-qa="range-chip" @click.stop="rangeOpen = !rangeOpen">{{ rangeLabel() }}</button>
            <div class="popover" v-if="rangeOpen" @click.stop>
              <button type="button" :class="{ on: rangeKey === '24h' }" @click="applyPreset('24h')">近 24 小时</button>
              <button type="button" :class="{ on: rangeKey === '7d' }" @click="applyPreset('7d')">近 7 天</button>
              <button type="button" :class="{ on: rangeKey === 'custom' }" @click="applyPreset('custom', true)">自定义时间</button>
              <div class="custom-dates" v-if="rangeKey === 'custom'">
                <label>开始<input type="datetime-local" v-model="customStart" @change="applyCustom" /></label>
                <label>结束<input type="datetime-local" v-model="customEnd" @change="applyCustom" /></label>
              </div>
            </div>
          </div>
          <span class="spacer"></span>
          <button class="send" type="button" :disabled="!canSend || !draft.trim()" @click="submitFollow" aria-label="发送">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 12h14M13 6l6 6-6 6" stroke-linecap="round" stroke-linejoin="round"/></svg>
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
