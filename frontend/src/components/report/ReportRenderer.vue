<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { normalizeReport } from './normalize'
import ReportHeader from './ReportHeader.vue'
import ExecutiveSummary from './ExecutiveSummary.vue'
import MetricSummary from './MetricSummary.vue'
import ChartRenderer from './ChartRenderer.vue'
import RiskTable from './RiskTable.vue'
import RiskDetailDrawer from './RiskDetailDrawer.vue'
import RecommendationList from './RecommendationList.vue'
import EvidencePanel from './EvidencePanel.vue'
import { currentId, setInvestigationContext } from '../../stores/session'

const props = defineProps<{ result: any; steps?: any[] }>()
const router = useRouter()
const selected = ref<any>(null)
const drawerOpen = ref(false)
const model = computed(() => normalizeReport(props.result, props.steps))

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
    <ReportHeader :header="model.header" />
    <ExecutiveSummary :paragraphs="model.executive" />
    <MetricSummary :items="model.metricItems" :note="model.yieldNote" :indicators="model.indicators" />
    <ChartRenderer :charts="model.charts" />
    <RiskTable :rows="model.risks" @open="openRisk" />
    <RecommendationList :groups="model.recommendationGroups" :risks="model.risks" @investigate="continueInvestigate" />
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
