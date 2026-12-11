<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { createMemory, deleteMemory } from '../../api/client'
import { pendingScheduleDraft } from '../../stores/context'
import { currentId, setInvestigationContext } from '../../stores/session'
import { scheduleUndoable, showToast } from '../../stores/undo'
import ChartRenderer from './ChartRenderer.vue'
import EvidencePanel from './EvidencePanel.vue'
import ExecutiveSummary from './ExecutiveSummary.vue'
import MetricSummary from './MetricSummary.vue'
import { normalizeReport, pct } from './normalize'
import RecommendationList from './RecommendationList.vue'
import ReportHeader from './ReportHeader.vue'
import RiskDetailDrawer from './RiskDetailDrawer.vue'
import RiskTable from './RiskTable.vue'

const props = defineProps<{ result: any; steps?: any[] }>()
const router = useRouter()
const selected = ref<any>(null)
const drawerOpen = ref(false)
const savingMemory = ref(false)
const model = computed(() => normalizeReport(props.result, props.steps))

const usedSkills = computed<Array<{ name: string; title: string }>>(() => {
  const list = props.result?.used_skills || model.value?.result?.used_skills
  if (!Array.isArray(list)) return []
  return list.filter((s: any) => s && (s.title || s.name)).slice(0, 6)
})

const recalledMemories = computed<Array<{ id: string; category_label?: string; content: string }>>(() => {
  const list = props.result?.recalled_memories || model.value?.result?.recalled_memories
  if (!Array.isArray(list)) return []
  return list.filter((m: any) => m && m.content).slice(0, 6)
})

const topRisk = computed(() => (model.value?.risks || [])[0] || null)

function formatMetricVal(m: any): string {
  if (m.value == null || m.value === '') return '—'
  if (m.kind === 'pct') return pct(m.value)
  if (m.kind === 'pp') {
    const n = Number(m.value)
    return `${n >= 0 ? '+' : ''}${(n * 100).toFixed(2)} pp`
  }
  return String(m.value)
}

function buildMarkdown(): string {
  const m = model.value
  if (!m) return ''
  const lines: string[] = []
  const title = m.header?.name || '质量分析报告'
  lines.push(`# ${title}`, '')
  const metaParts = [
    m.header?.scene ? `场景：${m.header.scene}` : '',
    m.header?.time_range_label ? `时间窗：${m.header.time_range_label}` : '',
    m.header?.data_source ? `数据源：${m.header.data_source}` : '',
    m.header?.completed_at ? `生成时间：${m.header.completed_at}` : '',
  ].filter(Boolean)
  if (metaParts.length) lines.push(`> ${metaParts.join(' | ')}`, '')

  if (m.metricItems?.length) {
    lines.push('## 关键指标', '', '| 指标 | 数值 |', '| --- | --- |')
    for (const item of m.metricItems) {
      lines.push(`| ${item.label} | ${formatMetricVal(item)} |`)
    }
    lines.push('')
  }

  if (m.bodyMarkdown) {
    lines.push(m.bodyMarkdown, '')
  } else if (m.executive?.length) {
    lines.push('## 核心结论', '')
    for (const p of m.executive) lines.push(String(p), '')
  }

  if (m.risks?.length) {
    lines.push('## 风险与异常清单', '')
    for (const r of m.risks) {
      const sev = r.severity_label || r.severity || '中'
      const obj = r.object ? `（对象：${r.object}）` : ''
      const ev = (r.evidence_points || []).map((p: any) => `${p.label} ${p.value}`).join('；')
      lines.push(`- **[${sev}] ${r.title || '未命名风险'}**${obj}${ev ? ` — ${ev}` : ''}`)
    }
    lines.push('')
  }

  const methods = m.recommendationGroups?.methods || m.recommendations || []
  if (methods.length) {
    lines.push('## 建议措施', '')
    methods.forEach((rec: string, idx: number) => {
      lines.push(`${idx + 1}. ${rec}`)
    })
    lines.push('')
  }

  if (m.coverage?.summary || m.limitations?.length) {
    lines.push('## 数据覆盖与口径说明', '')
    if (m.coverage?.summary) lines.push(`- 数据覆盖：${m.coverage.summary}`)
    for (const lim of m.limitations || []) lines.push(`- ${lim}`)
    lines.push('')
  }

  if (m.disclaimer) {
    lines.push('---', '', `*${m.disclaimer}*`)
  }
  return lines.join('\n')
}

function exportMarkdown() {
  const md = buildMarkdown()
  if (!md) return
  const rawName = (model.value?.header?.name || '质量分析报告').replace(/[\\/:*?"<>|]/g, '_').slice(0, 60)
  const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `${rawName}.md`
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
  showToast({ message: `已导出「${rawName}.md」`, tone: 'success' })
}

function printReport() {
  window.print()
}

async function saveFindingToMemory() {
  if (savingMemory.value || !model.value) return
  const m = model.value
  const headline = (m.executive?.[0] || m.header?.name || '').trim()
  if (!headline) return
  const riskTop = (m.risks || [])
    .slice(0, 2)
    .map((r: any) => r.title || r.object)
    .filter(Boolean)
    .join('、')
  const content = [
    m.header?.time_range_label ? `[${m.header.time_range_label}]` : '',
    headline,
    riskTop ? `重点对象/风险：${riskTop}` : '',
  ]
    .filter(Boolean)
    .join(' ')
    .slice(0, 480)
  const scenario = props.result?.scenario || model.value?.result?.scenario || 'led'
  savingMemory.value = true
  try {
    const res = await createMemory({
      content,
      category: 'verified_note',
      scenario: ['led', 'smt', 'general'].includes(scenario) ? scenario : 'general',
    })
    if (res.ok) {
      const createdId = res.data?.id
      if (createdId) {
        scheduleUndoable({
          message: '已沉淀核心结论至长期记忆',
          detail: '后续同场景分析将自动参考该结论',
          tone: 'success',
          onUndo: async () => {
            await deleteMemory(createdId)
          },
        })
      } else {
        showToast({ message: '已沉淀至长期记忆', tone: 'success' })
      }
    } else {
      showToast({ message: res.message || '沉淀失败', tone: 'danger' })
    }
  } catch (e: any) {
    showToast({ message: e?.response?.data?.message || '沉淀失败', tone: 'danger' })
  } finally {
    savingMemory.value = false
  }
}

function createPatrolFromReport() {
  const m = model.value
  if (!m) return
  const scenario = (props.result?.scenario || m.result?.scenario) === 'smt' ? 'smt' : 'led'
  const title = (m.header?.name || '质量专项巡检').slice(0, 32)
  const instruction = topRisk.value
    ? `持续监控「${topRisk.value.title}」及相关对象（${topRisk.value.object || '同工序'}），识别漂移、超限或风险恶化趋势。`
    : `持续追踪「${title}」相关核心质量指标，识别异常波动与潜在风险。`
  pendingScheduleDraft.value = {
    name: `${title} · 自动巡检`,
    instruction,
    scenario,
    window_spec: '24h',
  }
  router.push('/schedules')
}

function openRisk(row: any) {
  selected.value = row
  drawerOpen.value = true
}

function continueInvestigate(risk: any) {
  if (!risk) return
  const facts = (risk.evidence_points || []).map((p: any) => `${p.label} ${p.value}`).join('；')
  const prompt = [
    `请继续调查风险「${risk.title}」。`,
    risk.object && risk.object !== risk.title ? `对象：${risk.object}。` : '',
    facts ? `已有证据：${facts}` : '',
  ].filter(Boolean).join('')
  setInvestigationContext({ prompt, riskTitle: risk.title, object: risk.object })
  if (router.currentRoute.value.path !== '/') {
    const q: Record<string, string> = {}
    if (currentId.value) q.c = currentId.value
    router.push({ path: '/', query: q })
  }
}
</script>
<template>
  <article v-if="model" class="report-doc" data-qa="analysis-report">
    <div class="rpt-head-row">
      <ReportHeader :header="model.header" />
      <div class="rpt-toolbar no-print" data-qa="report-toolbar">
        <button type="button" class="rpt-act-btn" @click="exportMarkdown" title="下载为标准 Markdown 文件">
          导出 Markdown
        </button>
        <button type="button" class="rpt-act-btn" @click="printReport" title="调用浏览器打印或另存为 PDF">
          打印 / PDF
        </button>
        <button
          type="button"
          class="rpt-act-btn"
          :disabled="savingMemory"
          @click="saveFindingToMemory"
          title="将本报告核心结论写入跨会话长期记忆"
        >
          {{ savingMemory ? '沉淀中…' : '沉淀为记忆' }}
        </button>
      </div>
    </div>

    <div v-if="usedSkills.length || recalledMemories.length" class="rpt-attribution no-print" data-qa="report-attribution">
      <template v-if="usedSkills.length">
        <span class="rpt-attr-label">已启用技能：</span>
        <button
          v-for="s in usedSkills"
          :key="s.name"
          type="button"
          class="rpt-attr-pill"
          @click="router.push('/skills')"
        >
          {{ s.title || s.name }}
        </button>
      </template>
      <template v-if="recalledMemories.length">
        <span class="rpt-attr-label">参考记忆：</span>
        <button
          v-for="m in recalledMemories"
          :key="m.id"
          type="button"
          class="rpt-attr-pill"
          :title="m.content + '（点击管理长期记忆）'"
          @click="router.push('/memories')"
        >
          {{ m.category_label || '记忆' }} · {{ m.content.length > 26 ? m.content.slice(0, 26) + '…' : m.content }}
        </button>
      </template>
    </div>

    <MetricSummary :items="model.metricItems" :note="model.yieldNote" :indicators="model.indicators" />
    <ExecutiveSummary :paragraphs="model.executive" :body-markdown="model.bodyMarkdown" />
    <ChartRenderer :charts="model.charts" />
    <RiskTable :rows="model.risks" @open="openRisk" />
    <RecommendationList :groups="model.recommendationGroups" :risks="model.risks" @investigate="continueInvestigate" />

    <!-- Intent-driven next steps bar -->
    <div class="rpt-next-intents no-print" data-qa="report-next-intents">
      <span class="rpt-next-label">下一步意图：</span>
      <button
        v-if="topRisk"
        type="button"
        class="rpt-intent-chip is-primary"
        @click="continueInvestigate(topRisk)"
      >
        深挖首项风险「{{ topRisk.title.length > 18 ? topRisk.title.slice(0, 18) + '…' : topRisk.title }}」
      </button>
      <button type="button" class="rpt-intent-chip" @click="createPatrolFromReport">
        转为自动巡检任务
      </button>
      <button type="button" class="rpt-intent-chip" :disabled="savingMemory" @click="saveFindingToMemory">
        沉淀为长期记忆
      </button>
    </div>

    <EvidencePanel
      :coverage="model.coverage"
      :limitations="model.limitations"
      :technical-limits="model.technicalLimits"
      :yield-note="model.yieldNote"
      :model-note="model.modelNote"
      :tool-runs="model.toolRuns"
      :disclaimer="model.disclaimer"
      :rule-disclaimer="model.ruleDisclaimer"
    />
    <RiskDetailDrawer :open="drawerOpen" :risk="selected" @close="drawerOpen = false" @investigate="continueInvestigate" />
  </article>
</template>
