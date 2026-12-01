<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import * as echarts from 'echarts'

const props = defineProps<{ charts: any[] }>()
const reportId = ref(`c-${Math.random().toString(36).slice(2, 8)}`)
const chartRefs = reactive<Record<string, HTMLDivElement | null>>({})
const chartInst: Record<string, echarts.ECharts> = {}

const PRIMARY_TYPES = new Set([
  'yield_trend',
  'defect_pareto',
  'group_compare',
  'measurement_trend',
  'spec_comparison',
  'equipment_measurement',
])
const TYPE_ORDER: Record<string, number> = {
  yield_trend: 1,
  defect_pareto: 2,
  group_compare: 3,
  measurement_trend: 1,
  equipment_measurement: 2,
  spec_comparison: 3,
  measurement_distribution: 4,
  product_measurement: 5,
  spc: 6,
  boxplot: 7,
  box_plot: 7,
}

const DEFAULT_VISIBLE = 2

interface ChartGroup {
  key: string
  label: string
  primary: any[]
  extra: any[]
  all: any[]
}

function groupNameFor(spec: any): string {
  const s = String(spec?.series_label || spec?.check_item || '').trim()
  if (s) return s
  const title = String(spec?.title || '')
  const m = title.match(/^(.+?)(?:测量值趋势|测量值分布|与规格限对比|设备测量值对比|产品测量值对比|单值对照图)$/)
  if (m && m[1]) return m[1]
  return '总体质量'
}

const groups = computed<ChartGroup[]>(() => {
  const list = props.charts || []
  const map = new Map<string, any[]>()
  for (const spec of list) {
    const label = groupNameFor(spec)
    if (!map.has(label)) map.set(label, [])
    map.get(label)!.push(spec)
  }
  const out: ChartGroup[] = []
  for (const [label, items] of map.entries()) {
    const sorted = [...items].sort((a, b) => (TYPE_ORDER[a.type] ?? 99) - (TYPE_ORDER[b.type] ?? 99))
    const primary = sorted.filter((c) => PRIMARY_TYPES.has(c.type)).slice(0, DEFAULT_VISIBLE)
    const chosen = primary.length ? primary : sorted.slice(0, DEFAULT_VISIBLE)
    const chosenSet = new Set(chosen)
    const extra = sorted.filter((c) => !chosenSet.has(c))
    out.push({ key: label, label, primary: chosen, extra, all: sorted })
  }
  // 总体质量放最前面，其余保持原有顺序
  out.sort((a, b) => (a.label === '总体质量' ? -1 : b.label === '总体质量' ? 1 : 0))
  return out
})

const activeTab = ref('')
const expandedTabs = reactive<Record<string, boolean>>({})

const currentGroup = computed<ChartGroup | null>(() => {
  if (!groups.value.length) return null
  return groups.value.find((g) => g.key === activeTab.value) || groups.value[0]
})

const visibleCharts = computed<any[]>(() => {
  const g = currentGroup.value
  if (!g) return []
  return expandedTabs[g.key] ? g.all : g.primary
})

const hiddenCount = computed(() => {
  const g = currentGroup.value
  if (!g || expandedTabs[g.key]) return 0
  return g.extra.length
})

const isExpanded = computed(() => {
  const g = currentGroup.value
  return !!(g && expandedTabs[g.key])
})

function toggleExpand() {
  const g = currentGroup.value
  if (!g) return
  expandedTabs[g.key] = !expandedTabs[g.key]
}

function selectTab(tabKey: string) {
  activeTab.value = tabKey
}

function setEl(id: string, el: any) {
  if (el) chartRefs[id] = el as HTMLDivElement
  else delete chartRefs[id]
}
function key(tab: string, i: number, spec: any) {
  return `${reportId.value}-${tab}-${spec?.type || 'c'}-${i}`
}
function dispose() {
  Object.values(chartInst).forEach((c) => c.dispose())
  Object.keys(chartInst).forEach((k) => delete chartInst[k])
}

function fmtNum(v: any) {
  if (v == null || Number.isNaN(Number(v))) return v
  return Number(Number(v).toFixed(2))
}

function render() {
  dispose()
  const g = currentGroup.value
  if (!g) return
  visibleCharts.value.forEach((spec: any, i: number) => {
    const id = key(g.key, i, spec)
    const el = chartRefs[id]
    if (!el) return
    const inst = echarts.init(el)
    chartInst[id] = inst
    const base: any = {
      color: ['#163a5f', '#c47d12', '#246644', '#b42318'],
      textStyle: { fontFamily: 'Segoe UI, PingFang SC, Microsoft YaHei, sans-serif', color: '#1b2230', fontSize: 12 },
      grid: { left: 48, right: 16, top: 36, bottom: 44 },
      tooltip: { trigger: 'axis' },
      title: { text: spec.title, left: 0, top: 0, textStyle: { fontSize: 13, fontWeight: 600, color: '#1b2230' } },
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
      const series: any[] = [{ type: 'line', name: '测量值', showSymbol: false, data: points.map((p: any) => fmtNum(p.value)) }]
      if (spec.lsl != null) series.push({ type: 'line', name: '规格下限', showSymbol: false, data: points.map(() => fmtNum(spec.lsl)), lineStyle: { type: 'dashed', color: '#b42318' } })
      if (spec.usl != null) series.push({ type: 'line', name: '规格上限', showSymbol: false, data: points.map(() => fmtNum(spec.usl)), lineStyle: { type: 'dashed', color: '#b42318' } })
      inst.setOption({ ...base, legend: { right: 0, top: 0, textStyle: { fontSize: 11 } }, xAxis: { type: 'category', data: points.map((p: any) => p.period), axisLabel: { rotate: 30, fontSize: 10 } }, yAxis: { type: 'value', splitLine: { lineStyle: { color: '#eef1f4' } } }, series }, true)
    } else if (spec.type === 'measurement_distribution') {
      const bins = spec.bins || []
      inst.setOption({
        ...base,
        xAxis: { type: 'category', data: bins.map((b: any) => `${fmtNum(b.from)}-${fmtNum(b.to)}`), axisLabel: { rotate: 30, fontSize: 10 } },
        yAxis: { type: 'value', splitLine: { lineStyle: { color: '#eef1f4' } } },
        series: [{ type: 'bar', barMaxWidth: 22, data: bins.map((b: any) => b.qty) }],
      }, true)
    } else if (spec.type === 'spec_comparison') {
      inst.setOption({
        ...base,
        xAxis: { type: 'category', data: ['下限', 'P10', '均值', 'P90', '上限'] },
        yAxis: { type: 'value', splitLine: { lineStyle: { color: '#eef1f4' } } },
        series: [{ type: 'bar', barMaxWidth: 28, data: [fmtNum(spec.lsl), fmtNum(spec.p10), fmtNum(spec.mean), fmtNum(spec.p90), fmtNum(spec.usl)] }],
      }, true)
    } else if (spec.type === 'boxplot' || spec.type === 'box_plot') {
      const boxes = spec.boxes || spec.boxplots || []
      inst.setOption({
        ...base,
        xAxis: { type: 'category', data: boxes.map((b: any) => b.name), axisLabel: { rotate: 30, fontSize: 10 } },
        yAxis: { type: 'value', splitLine: { lineStyle: { color: '#eef1f4' } } },
        series: [{ type: 'boxplot', data: boxes.map((b: any) => b.values || [b.min, b.q1, b.median, b.q3, b.max]) }],
      }, true)
    } else if (spec.type === 'equipment_measurement' || spec.type === 'product_measurement' || spec.type === 'group_compare') {
      const groupsData = (spec.groups || []).slice(0, 12)
      const useMean = groupsData.some((gItem: any) => gItem.mean != null)
      inst.setOption({
        ...base,
        grid: { left: 96, right: 16, top: 36, bottom: 24 },
        xAxis: { type: 'value', splitLine: { lineStyle: { color: '#eef1f4' } } },
        yAxis: { type: 'category', data: groupsData.map((gItem: any) => gItem.name).reverse(), axisLabel: { fontSize: 11 } },
        series: [{ type: 'bar', barMaxWidth: 14, data: groupsData.map((gItem: any) => (useMean ? fmtNum(gItem.mean) : (gItem.yield_rate == null ? 0 : +(gItem.yield_rate * 100).toFixed(2)))).reverse() }],
      }, true)
    }
  })
}

function onResize() {
  Object.values(chartInst).forEach((c) => c.resize())
}

watch(
  groups,
  (list) => {
    if (list.length && !list.some((g) => g.key === activeTab.value)) {
      activeTab.value = list[0].key
    }
  },
  { immediate: true },
)

watch([() => props.charts, activeTab, () => isExpanded.value], async () => {
  await nextTick()
  render()
}, { deep: true })

onMounted(async () => {
  window.addEventListener('resize', onResize)
  await nextTick()
  render()
})
onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  dispose()
})
</script>
<template>
  <section class="rpt-section" data-qa="chart-renderer" v-if="groups.length">
    <div class="rpt-chart-head">
      <h3 class="rpt-h">数据分析</h3>
      <div class="rpt-chart-tabs" v-if="groups.length > 1" role="tablist" aria-label="图表分组">
        <button
          v-for="g in groups"
          :key="g.key"
          type="button"
          class="rpt-tab"
          :class="{ on: currentGroup?.key === g.key }"
          @click="selectTab(g.key)"
        >
          {{ g.label }}
          <span class="rpt-tab-count">{{ g.all.length }}</span>
        </button>
      </div>
    </div>

    <div class="rpt-charts" :class="{ multi: visibleCharts.length > 1 }">
      <div class="rpt-chart" v-for="(spec, i) in visibleCharts" :key="key(currentGroup?.key || '', i, spec)">
        <div class="rpt-chart-el" :ref="(el) => setEl(key(currentGroup?.key || '', i, spec), el)"></div>
      </div>
    </div>

    <div class="rpt-chart-more" v-if="hiddenCount > 0 || isExpanded">
      <button type="button" class="rpt-link" @click="toggleExpand">
        {{ isExpanded ? '收起次要图表' : `展开更多图表（+${hiddenCount} 张）` }}
      </button>
    </div>
  </section>
</template>
