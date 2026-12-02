<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { TOOL_LABELS } from '../api/client'

export interface ActivityStep {
  step?: number
  tool?: string
  tool_name?: string
  label?: string
  arg_summary?: string
  reason?: string
  message?: string
  source_label?: string
  sample_size?: number | null
  duration_ms?: number | null
  status?: 'running' | 'done' | 'unavailable'
}

const props = defineProps<{
  status?: string
  message?: string
  steps?: ActivityStep[]
  error?: string
  intentMode?: 'chat' | 'analysis'
}>()

const emit = defineEmits<{
  cancel: []
  retry: []
}>()

const isWaiting = computed(() => props.status === 'waiting_input')
const isActive = computed(() => ['queued', 'running', 'cancelling'].includes(props.status || ''))
const isLive = computed(() => isActive.value || isWaiting.value)
const isFailed = computed(() => props.status === 'failed' || props.status === 'cancelled')
const stepList = computed(() => props.steps || [])
const runningStep = computed(() => [...stepList.value].reverse().find((s) => s.status === 'running'))

// 运行中或等待人工确认时默认展开；完成后自动折叠为 ChatGPT 风格的轻量胶囊条，可随时点击展开
const expanded = ref(isLive.value)
watch(
  isLive,
  (active, prev) => {
    if (active) expanded.value = true
    else if (prev && !active) expanded.value = false
  },
  { immediate: true },
)

const shouldRender = computed(() => isLive.value || isFailed.value || stepList.value.length > 0)

function stepLabel(s: ActivityStep): string {
  if (s.label) return s.label
  const key = s.tool || s.tool_name || ''
  return TOOL_LABELS[key] || key || '调用工具'
}

const totalDurationText = computed(() => {
  const sum = stepList.value.reduce((acc, s) => acc + (typeof s.duration_ms === 'number' ? s.duration_ms : 0), 0)
  if (!sum) return ''
  return sum >= 1000 ? `${(sum / 1000).toFixed(1)}s` : `${sum}ms`
})

const headline = computed(() => {
  if (props.status === 'cancelling') return '正在取消…'
  if (props.status === 'cancelled') return '分析已取消'
  if (props.status === 'failed') return '执行失败'
  if (isWaiting.value) return props.message || '等待你的确认…'
  if (isActive.value) {
    if (runningStep.value) {
      const arg = runningStep.value.arg_summary ? `（${runningStep.value.arg_summary}）` : ''
      return `正在调用「${stepLabel(runningStep.value)}」${arg}…`
    }
    if (props.message) return props.message
    return props.intentMode === 'chat' ? '正在思考…' : '正在分析…'
  }
  const n = stepList.value.length
  const dur = totalDurationText.value ? ` · ${totalDurationText.value}` : ''
  return `已完成 ${n} 步工具调用${dur}`
})
</script>

<template>
  <div
    v-if="shouldRender"
    class="tool-activity"
    :class="{
      'is-active': isActive,
      'is-waiting': isWaiting,
      'is-failed': isFailed,
      'is-collapsed': !expanded,
    }"
    data-qa="tool-activity"
  >
    <div class="ta-header" @click="stepList.length ? (expanded = !expanded) : undefined">
      <span class="ta-indicator" :class="{ spinning: isActive, waiting: isWaiting, failed: isFailed, done: !isLive && !isFailed }"></span>
      <span class="ta-title" data-qa="progress">{{ headline }}</span>
      <span class="ta-spacer"></span>
      <span v-if="isLive && stepList.length" class="ta-count">已执行 {{ stepList.length }} 步</span>
      <button
        v-if="isLive"
        class="ta-action"
        type="button"
        @click.stop="emit('cancel')"
      >
        取消
      </button>
      <button
        v-if="isFailed"
        class="ta-action"
        type="button"
        @click.stop="emit('retry')"
      >
        重试
      </button>
      <button
        v-if="stepList.length"
        class="ta-chevron"
        type="button"
        :aria-label="expanded ? '收起工具调用过程' : '展开工具调用过程'"
        @click.stop="expanded = !expanded"
      >
        <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" :class="{ rotated: expanded }">
          <path d="M6 8l4 4 4-4" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
      </button>
    </div>

    <p class="ta-error" data-qa="error" v-if="error">{{ error }}</p>

    <ol class="ta-timeline" v-if="expanded && stepList.length">
      <li
        v-for="(s, idx) in stepList"
        :key="`${s.step ?? idx}-${s.tool || s.tool_name}`"
        class="ta-step"
        :class="s.status === 'running' ? 'is-running' : 'is-done'"
      >
        <span class="ta-dot"></span>
        <div class="ta-step-body">
          <div class="ta-step-head">
            <strong>{{ stepLabel(s) }}</strong>
            <span v-if="s.arg_summary" class="ta-arg-pill">{{ s.arg_summary }}</span>
            <span v-if="s.duration_ms != null && s.status !== 'running'" class="ta-dur">{{ s.duration_ms }}ms</span>
          </div>
          <div v-if="s.message" class="ta-step-msg">{{ s.message }}</div>
          <div v-if="s.source_label || s.sample_size != null" class="ta-step-meta">
            <span v-if="s.source_label">{{ s.source_label }}</span>
            <span v-if="s.sample_size != null"> · 样本 {{ s.sample_size }}</span>
          </div>
        </div>
      </li>
    </ol>
  </div>
</template>
