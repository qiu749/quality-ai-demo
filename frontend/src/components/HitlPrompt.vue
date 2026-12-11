<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { isEditableTarget } from '../composables/useHotkeys'
import { paletteOpen, shortcutHelpOpen } from '../stores/commands'

export interface HitlOption {
  id: string
  label: string
  description?: string
}

export interface HitlInteraction {
  id: string
  kind: 'clarification' | 'approval' | 'plan_approval'
  title?: string
  question?: string
  context?: string
  options?: HitlOption[]
  allow_free_text?: boolean
  payload?: Record<string, any>
}

const props = defineProps<{
  interaction: HitlInteraction
  submitting?: boolean
  error?: string
}>()

const emit = defineEmits<{
  respond: [payload: { decision: 'reply' | 'approve' | 'reject'; selected_option?: string; text?: string }]
  cancel: []
}>()

const customText = ref('')
const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/i.test(navigator.platform)
const modKey = isMac ? '⌘' : 'Ctrl'

const isApproval = computed(() => props.interaction.kind === 'approval')
const isPlanApproval = computed(() => props.interaction.kind === 'plan_approval')
const options = computed(() => props.interaction.options || [])
const allowFreeText = computed(() => !isApproval.value && props.interaction.allow_free_text !== false)

const planSteps = computed<Array<{ id: string; title: string; tool_hint?: string; note?: string; rationale?: string }>>(() => {
  const p = props.interaction.payload
  if (!isPlanApproval.value || !p || !Array.isArray(p.steps)) return []
  return p.steps
})

const planAssumptions = computed<string[]>(() => {
  const p = props.interaction.payload
  if (!isPlanApproval.value || !p || !Array.isArray(p.assumptions)) return []
  return p.assumptions.filter((x: any) => typeof x === 'string' && x.trim())
})

const badgeText = computed(() => {
  if (isPlanApproval.value) return '排查计划'
  if (isApproval.value) return '需要审批'
  return '需要确认'
})

const approveLabel = computed(() => {
  const hit = options.value.find((o) => o.id === 'approve')
  return hit?.label || '确认执行'
})

const rejectLabel = computed(() => {
  const hit = options.value.find((o) => o.id === 'reject')
  return hit?.label || '拒绝'
})

const scriptPreview = computed(() => {
  const p = props.interaction.payload
  if (!isApproval.value || !p || p.action_type !== 'run_skill_script') return ''
  return String(p.script_preview || '')
})

const planSummary = computed(() => {
  const p = props.interaction.payload
  if (!isApproval.value || !p || typeof p !== 'object') return []
  const rows: Array<{ label: string; value: string }> = []
  if (p.action_type === 'run_skill_script') {
    if (p.skill_title || p.skill_name) rows.push({ label: '所属技能', value: String(p.skill_title || p.skill_name) })
    if (p.script_name) rows.push({ label: '脚本文件', value: String(p.script_name) })
    rows.push({
      label: '执行参数',
      value: Array.isArray(p.args) && p.args.length ? p.args.join(' ') : '（无）',
    })
    rows.push({ label: '运行隔离', value: '脱敏环境变量（不含 MOM/LLM 密钥），超时 15 秒' })
    return rows
  }
  if (p.name) rows.push({ label: '任务名称', value: String(p.name) })
  if (p.scenario) rows.push({ label: '业务场景', value: p.scenario === 'smt' ? 'SMT 演示' : 'LED 封装' })
  if (p.frequency) {
    const freqMap: Record<string, string> = {
      daily: `每天 ${p.run_time || '08:00'}`,
      weekly: `每周一 ${p.run_time || '08:00'}`,
      hourly: `每 ${p.interval_hours || 4} 小时`,
    }
    rows.push({ label: '巡检频率', value: freqMap[p.frequency] || String(p.frequency) })
  }
  if (p.window_spec) {
    rows.push({
      label: '数据窗口',
      value: p.window_spec === '24h' || p.window_spec === 'last_24h' ? '近 24 小时' : '近 7 天',
    })
  }
  if (p.instruction) rows.push({ label: '巡检指令', value: String(p.instruction) })
  return rows
})

function pickOption(opt: HitlOption) {
  if (props.submitting) return
  if (isApproval.value) {
    const decision = opt.id === 'approve' ? 'approve' : 'reject'
    emit('respond', { decision, selected_option: opt.label })
    return
  }
  emit('respond', {
    decision: 'reply',
    selected_option: opt.label,
    text: customText.value.trim(),
  })
}

function approvePlan() {
  if (props.submitting) return
  emit('respond', {
    decision: 'approve',
    selected_option: approveLabel.value,
    text: customText.value.trim(),
  })
  customText.value = ''
}

function rejectPlan() {
  if (props.submitting) return
  emit('respond', {
    decision: 'reject',
    selected_option: rejectLabel.value,
  })
}

function submitFreeText() {
  if (props.submitting) return
  const text = customText.value.trim()
  if (!text) return
  emit('respond', { decision: 'reply', text })
  customText.value = ''
}

function onKeydown(e: KeyboardEvent) {
  if (props.submitting || paletteOpen.value || shortcutHelpOpen.value) return
  const meta = e.metaKey || e.ctrlKey
  if (meta && e.key === 'Enter') {
    if (isPlanApproval.value) {
      e.preventDefault()
      approvePlan()
      return
    }
    if (isApproval.value) {
      e.preventDefault()
      emit('respond', { decision: 'approve', selected_option: approveLabel.value })
      return
    }
  }
  if (!isEditableTarget(e.target) && !meta && !e.altKey && !isApproval.value && !isPlanApproval.value) {
    const n = Number(e.key)
    if (n >= 1 && n <= Math.min(9, options.value.length)) {
      e.preventDefault()
      pickOption(options.value[n - 1])
    }
  }
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <div
    class="hitl-card"
    :class="isPlanApproval ? 'is-plan-approval' : isApproval ? 'is-approval' : 'is-clarification'"
    data-qa="hitl-card"
  >
    <div class="hitl-head">
      <span class="hitl-badge">{{ badgeText }}</span>
      <strong class="hitl-title">{{ interaction.title || (isPlanApproval ? '请审阅排查计划' : isApproval ? '请审批操作方案' : '请确认排查方向') }}</strong>
    </div>

    <p v-if="interaction.question" class="hitl-question">{{ interaction.question }}</p>

    <template v-if="isPlanApproval">
      <ol v-if="planSteps.length" class="hitl-plan-steps" data-qa="hitl-plan-steps">
        <li v-for="(st, idx) in planSteps" :key="st.id || idx" class="hitl-plan-step">
          <span class="hitl-step-num">{{ idx + 1 }}</span>
          <div class="hitl-step-content">
            <div class="hitl-step-title">
              <strong>{{ st.title }}</strong>
              <span v-if="st.tool_hint" class="ta-arg-pill">{{ st.tool_hint }}</span>
            </div>
            <div v-if="st.note || st.rationale" class="hitl-step-note">{{ st.note || st.rationale }}</div>
          </div>
        </li>
      </ol>
      <ul v-if="planAssumptions.length" class="hitl-plan-assumptions">
        <li v-for="(a, idx) in planAssumptions" :key="idx">{{ a }}</li>
      </ul>
      <div v-if="allowFreeText" class="hitl-input-row">
        <input
          v-model="customText"
          type="text"
          class="hitl-input"
          :disabled="submitting"
          data-qa="hitl-plan-constraint"
          placeholder="可选：补充约束或调整项（例如：排除 WB-03 / 只看 BS250G）"
          @keydown.enter.prevent="approvePlan"
        />
      </div>
      <div class="hitl-actions" style="margin-top: 10px">
        <button
          type="button"
          class="hitl-btn primary"
          :disabled="submitting"
          data-qa="hitl-plan-approve"
          @click="approvePlan"
        >
          {{ submitting ? '正在启动…' : (customText.trim() ? '按调整后计划执行' : approveLabel) }}
          <kbd class="hitl-kbd">{{ modKey }}↵</kbd>
        </button>
        <button
          type="button"
          class="hitl-btn secondary"
          :disabled="submitting"
          data-qa="hitl-plan-reject"
          @click="rejectPlan"
        >
          {{ rejectLabel }}
        </button>
      </div>
    </template>

    <template v-else>
      <dl v-if="planSummary.length" class="hitl-plan">
        <div v-for="row in planSummary" :key="row.label" class="hitl-plan-row">
          <dt>{{ row.label }}</dt>
          <dd>{{ row.value }}</dd>
        </div>
      </dl>
      <p v-else-if="interaction.context" class="hitl-context">{{ interaction.context }}</p>

      <details v-if="scriptPreview" class="hitl-script-box" open>
        <summary>脚本源码预览（请审阅后再决定是否授权执行）</summary>
        <pre class="hitl-script-pre">{{ scriptPreview }}</pre>
      </details>

      <div v-if="isApproval" class="hitl-actions">
        <button
          type="button"
          class="hitl-btn primary"
          :disabled="submitting"
          data-qa="hitl-approve"
          @click="emit('respond', { decision: 'approve', selected_option: approveLabel })"
        >
          {{ submitting ? '正在提交…' : approveLabel }}
          <kbd class="hitl-kbd">{{ modKey }}↵</kbd>
        </button>
        <button
          type="button"
          class="hitl-btn secondary"
          :disabled="submitting"
          data-qa="hitl-reject"
          @click="emit('respond', { decision: 'reject', selected_option: rejectLabel })"
        >
          {{ rejectLabel }}
        </button>
      </div>

      <template v-else>
        <div v-if="options.length" class="hitl-options">
          <button
            v-for="(opt, idx) in options"
            :key="opt.id"
            type="button"
            class="hitl-option-btn"
            :disabled="submitting"
            data-qa="hitl-option"
            @click="pickOption(opt)"
          >
            <div class="hitl-option-top">
              <span class="hitl-option-label">{{ opt.label }}</span>
              <kbd v-if="idx < 9" class="hitl-opt-key">{{ idx + 1 }}</kbd>
            </div>
            <span v-if="opt.description" class="hitl-option-desc">{{ opt.description }}</span>
          </button>
        </div>

        <div v-if="allowFreeText" class="hitl-input-row">
          <input
            v-model="customText"
            type="text"
            class="hitl-input"
            :disabled="submitting"
            placeholder="或直接输入补充说明（例如指定机台、批次或时间段）"
            @keydown.enter.prevent="submitFreeText"
          />
          <button
            type="button"
            class="hitl-btn primary"
            :disabled="submitting || !customText.trim()"
            data-qa="hitl-submit-text"
            @click="submitFreeText"
          >
            {{ submitting ? '提交中…' : '确认继续' }}
          </button>
        </div>

        <div class="hitl-foot">
          <span v-if="options.length" class="hitl-hint">按数字键 1–{{ Math.min(9, options.length) }} 可快速选择</span>
          <button type="button" class="hitl-link" :disabled="submitting" @click="emit('cancel')">取消本次分析</button>
        </div>
      </template>
    </template>

    <p v-if="error" class="hitl-error" data-qa="hitl-error">{{ error }}</p>
  </div>
</template>
