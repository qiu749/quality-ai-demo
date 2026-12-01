<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'
import { TOOL_LABELS } from '../api/client'

const props = defineProps<{
  result: any
  steps?: any[]
  compact?: boolean
}>()

const chartRefs: Record<string, HTMLDivElement | null> = {}
const chartInst: Record<string, echarts.ECharts> = {}
const reportId = ref(`r-${Math.random().toString(36).slice(2, 8)}`)

const report = computed(() => props.result?.report || null)
const summary = computed(() => report.value?.summary || report.value?.conclusion || {})
const findings = computed(() => report.value?.findings || report.value?.risks || [])
const recs = computed(() => report.value?.recommendations || props.result?.recommendations || [])
const details = computed(() => report.value?.details || {})
const charts = computed(() => (report.value?.charts || []).filter((c: any) => c && c.type !== 'defect_pareto_empty').slice(0, 6))
const emptyDefect = computed(() => (report.value?.charts || []).find((c: any) => c.type === 'defect_pareto_empty'))
const steps = computed(() => props.steps || report.value?.evidence || report.value?.investigation || props.result?.tool_calls || [])

const metrics = computed(() => {
  const summaryTool = (props.result?.tool_calls || []).find((c: any) => c.tool === 'get_yield_summary')?.result?.data || {}
  const m = report.value?.metrics || {}
  const risks = report.value?.risks || props.result?.risks || []
  return {
    qty: m.inspected_qty ?? summaryTool.qty,
    pass: m.pass_qty ?? summaryTool.pass_qty,
    fail: m.fail_qty ?? summaryTool.fail_qty,
    rate: m.inspection_pass_rate ?? summaryTool.yield_rate,
    risk: m.risk_count ?? risks.filter((r: any) => r.kind === '已发生异常' || r.kind === '潜在风险').length,
    indicators: m.measurement_indicators || [],
  }
})

function pct(v: number | null | undefined) {
  if (v == null) return '—'
  return `${(v * 100).toFixed(2)}%`
}

function toolLabel(name: string) {
  return TOOL_LABELS[name] || name
}

function coverageLine(result: any) {
  const cov = result?.report?.coverage || result?.coverage
  if (!cov) return ''
  const source = result.source_label || result.source || ''
  return [cov.label, source].filter(Boolean).join(' · ')
}

function setChartEl(id: string, el: any) {
  chartRefs[id] = el as HTMLDivElement | null
}

function chartKey(i: string | number) {
  return `${reportId.value}-${i}`
}

function disposeCharts() {
  Object.values(chartInst).forEach((c) => c.dispose())
  Object.keys(chartInst).forEach((k) => delete chartInst[k])
}

function renderCharts() {
  const specs = charts.value
  specs.forEach((spec: any, i: number) => {
    const id = `${reportId.value}-${i}`
    const el = chartRefs[id]
    if (!el) return
    const inst = chartInst[id] || echarts.init(el)
    chartInst[id] = inst
    const base: any = {
      color: ['#163a5f', '#c08a1a', '#246644'],
      textStyle: { fontFamily: 'Segoe UI, PingFang SC, Microsoft YaHei, sans-serif', color: '#1b2230' },
      grid: { left: 44, right: 16, top: 36, bottom: 44 },
      tooltip: { trigger: 'axis' },
      title: { text: spec.title, left: 8, top: 4, textStyle: { fontSize: 13, fontWeight: 600, color: '#1b2230' } },
    }
    if (spec.type === 'yield_trend') {
      const points = spec.points || []
      inst.setOption({
        ...base,
        xAxis: { type: 'category', data: points.map((p: any) => p.period), axisLabel: { rotate: 30, fontSize: 10 }, axisLine: { lineStyle: { color: '#e6e8ee' } } },
        yAxis: { type: 'value', name: '%', min: 0, max: 100, splitLine: { lineStyle: { color: '#eef1f4' } } },
        series: [{ type: 'line', name: '检验合格率', smooth: true, showSymbol: false, data: points.map((p: any) => (p.yield_rate == null ? null : +(p.yield_rate * 100).toFixed(2))) }],
      }, true)
    } else if (spec.type === 'defect_pareto') {
      const defects = spec.defects || []
      inst.setOption({
        ...base,
        xAxis: { type: 'category', data: defects.map((d: any) => d.defect_type), axisLabel: { rotate: 30, fontSize: 10 } },
        yAxis: { type: 'value', splitLine: { lineStyle: { color: '#eef1f4' } } },
        series: [{ type: 'bar', barMaxWidth: 26, data: defects.map((d: any) => d.qty) }],
      }, true)
    } else if (spec.type === 'measurement_trend' || spec.type === 'spc') {
      const points = spec.points || []
      const series: any[] = [{ type: 'line', name: '测量值', showSymbol: false, data: points.map((p: any) => p.value) }]
      if (spec.lsl != null) series.push({ type: 'line', name: '规格下限', showSymbol: false, data: points.map(() => spec.lsl), lineStyle: { type: 'dashed', color: '#b42318' } })
      if (spec.usl != null) series.push({ type: 'line', name: '规格上限', showSymbol: false, data: points.map(() => spec.usl), lineStyle: { type: 'dashed', color: '#b42318' } })
      inst.setOption({
        ...base,
        legend: { right: 8, top: 6, textStyle: { fontSize: 11 } },
        xAxis: { type: 'category', data: points.map((p: any) => p.period), axisLabel: { rotate: 30, fontSize: 10 } },
        yAxis: { type: 'value', splitLine: { lineStyle: { color: '#eef1f4' } } },
        series,
      }, true)
    } else if (spec.type === 'measurement_distribution') {
      const bins = spec.bins || []
      inst.setOption({
        ...base,
        xAxis: { type: 'category', data: bins.map((b: any) => `${b.from}-${b.to}`), axisLabel: { rotate: 30, fontSize: 10 } },
        yAxis: { type: 'value', splitLine: { lineStyle: { color: '#eef1f4' } } },
        series: [{ type: 'bar', barMaxWidth: 22, data: bins.map((b: any) => b.qty) }],
      }, true)
    } else if (spec.type === 'spec_comparison') {
      inst.setOption({
        ...base,
        xAxis: { type: 'category', data: ['下限', 'P10', '均值', 'P90', '上限'] },
        yAxis: { type: 'value', splitLine: { lineStyle: { color: '#eef1f4' } } },
        series: [{ type: 'bar', barMaxWidth: 28, data: [spec.lsl, spec.p10, spec.mean, spec.p90, spec.usl] }],
      }, true)
    } else if (spec.type === 'equipment_measurement' || spec.type === 'product_measurement' || spec.type === 'group_compare') {
      const groups = (spec.groups || []).slice(0, 10)
      const useMean = groups.some((g: any) => g.mean != null)
      inst.setOption({
        ...base,
        grid: { left: 96, right: 16, top: 36, bottom: 24 },
        xAxis: { type: 'value', splitLine: { lineStyle: { color: '#eef1f4' } } },
        yAxis: { type: 'category', data: groups.map((g: any) => g.name).reverse(), axisLabel: { fontSize: 11 } },
        series: [{
          type: 'bar',
          barMaxWidth: 14,
          data: groups.map((g: any) => (useMean ? g.mean : (g.yield_rate == null ? 0 : +(g.yield_rate * 100).toFixed(2)))).reverse(),
        }],
      }, true)
    }
  })
}

function onResize() {
  Object.values(chartInst).forEach((c) => c.resize())
}

watch(
  () => props.result,
  async () => {
    await nextTick()
    renderCharts()
  },
  { deep: true },
)

onMounted(async () => {
  window.addEventListener('resize', onResize)
  await nextTick()
  renderCharts()
})
onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  disposeCharts()
})
</script>

<template>
  <div v-if="result && report" class="analysis-report" data-qa="analysis-report">
    <p class="note">{{ coverageLine(result) }}</p>
    <h3 v-if="summary.headline" class="headline">{{ summary.headline }}</h3>
    <p class="narrative" data-qa="narrative">{{ summary.narrative || summary.quality_status }}</p>
    <ul class="points">
      <li v-if="summary.quality_status"><strong>当前质量状况：</strong>{{ summary.quality_status }}</li>
      <li v-if="summary.occurred_anomalies"><strong>已发生异常：</strong>{{ summary.occurred_anomalies }}</li>
      <li v-if="summary.potential_risks"><strong>潜在风险：</strong>{{ summary.potential_risks }}</li>
      <li v-if="summary.top_issue"><strong>最值得关注：</strong>{{ summary.top_issue }}</li>
    </ul>

    <div class="stats">
      <div class="stat"><div class="n">{{ metrics.qty ?? '—' }}</div><div class="l">检验数量</div></div>
      <div class="stat"><div class="n">{{ metrics.pass ?? '—' }}</div><div class="l">合格数量</div></div>
      <div class="stat" :class="{ danger: (metrics.fail || 0) > 0 }"><div class="n">{{ metrics.fail ?? '—' }}</div><div class="l">不合格数量</div></div>
      <div class="stat"><div class="n">{{ pct(metrics.rate) }}</div><div class="l">检验合格率</div></div>
      <div class="stat" :class="{ warn: (metrics.risk || 0) > 0 }"><div class="n">{{ metrics.risk ?? '—' }}</div><div class="l">风险事项</div></div>
    </div>
    <p class="note">{{ report.metrics?.yield_note || '检验合格率由拉力、推力等抽检结果计算，不等于产线生产良率。' }}</p>
    <div v-if="recs.length">
      <div class="recs-title">建议排查措施</div>
      <ul class="recs">
        <li v-for="(item, i) in recs" :key="i">{{ item }}</li>
      </ul>
    </div>
    <div class="pills" v-if="metrics.indicators?.length">
      <span class="pill" v-for="m in metrics.indicators" :key="m.name">
        {{ m.name }} 均值 {{ m.mean ?? '—' }}
        <template v-if="m.margin_to_lsl != null"> · 距下限 {{ m.margin_to_lsl }}</template>
        <template v-if="m.cpk != null"> · Cpk {{ m.cpk }}</template>
      </span>
    </div>

    <div v-if="findings.length">
      <div class="risks">
        <article
          v-for="(row, i) in findings"
          :key="i"
          class="risk"
          :class="row.kind === '已发生异常' ? 'is-hit' : row.kind === '暂无法判断' ? 'is-unknown' : 'is-risk'"
        >
          <div class="kind">{{ row.kind || '待验证' }}</div>
          <h4>{{ row.title || row.object || '风险事项' }}</h4>
          <p><strong>影响对象：</strong>{{ row.object || '—' }}</p>
          <p><strong>数据证据：</strong>{{ row.evidence || row.phenomenon || '—' }}</p>
          <p><strong>可能影响：</strong>{{ row.impact || '—' }}</p>
          <p><strong>建议措施：</strong>{{ (row.suggested_checks || []).join('；') || '—' }}</p>
          <p>{{ row.needs_human_review ? '需要人工验证。' : '建议结合现场记录复核。' }}</p>
        </article>
      </div>
    </div>

    <p class="note" v-if="emptyDefect">{{ emptyDefect.message }}</p>
    <div class="charts" :class="{ multi: charts.length > 1 }" v-if="charts.length">
      <div class="chart-box" v-for="(_spec, i) in charts" :key="i">
        <div class="chart" :ref="(el) => setChartEl(chartKey(i), el)"></div>
      </div>
    </div>

    <details class="details" open>
      <summary>工具调用与数据证据</summary>
      <ul>
        <li>数据覆盖：{{ coverageLine(result) }}</li>
        <li v-if="details.coverage?.summary">{{ details.coverage.summary }}</li>
        <li v-if="details.yield_note">{{ details.yield_note }}</li>
        <li v-if="details.model_note || result.model_note">{{ details.model_note || result.model_note }}</li>
        <li v-for="(line, i) in (details.limitations || report.limitations || [])" :key="'lim'+i">{{ line }}</li>
        <li v-if="(details.findings_all || []).length > findings.length">其余风险事项 {{ (details.findings_all.length - findings.length) }} 条已收纳在此，主文仅展示最优先项。</li>
        <li v-for="(row, i) in (details.findings_all || []).slice(findings.length)" :key="'f'+i">{{ row.kind }}：{{ row.title || row.object }}</li>
        <li v-for="(line, i) in (details.hypotheses || [])" :key="'h'+i">{{ line }}</li>
      </ul>
      <ol class="inv" v-if="steps.length">
        <li v-for="(s, i) in steps" :key="i">
          <strong>{{ Number(i) + 1 }}. {{ toolLabel(s.tool || s.tool_name) }}</strong>
          <div v-if="s.reason">{{ s.reason }}</div>
          <div v-if="s.message">{{ s.message }}</div>
          <div class="meta">
            {{ s.source_label || '' }}
            <template v-if="s.sample_size != null"> · 样本 {{ s.sample_size }}</template>
            <template v-if="s.coverage_label || s.data_quality"> · {{ s.coverage_label || '' }}</template>
          </div>
        </li>
      </ol>
    </details>
  </div>
</template>
