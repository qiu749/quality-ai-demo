<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import * as echarts from 'echarts'
import { getMetrics, getPredictions, getSamples, predict, statusTag } from '../api/client'

const router = useRouter()
const loading = ref(false)
const predicting = ref(false)
const error = ref('')
const filters = ref({
  process_type: undefined as number | undefined,
  test_type: undefined as number | undefined,
  wo_no: '',
  barcode: '',
  current: 1,
  size: 20,
})
const samples = ref<any[]>([])
const total = ref(0)
const selected = ref<any[]>([])
const predictions = ref<any[]>([])
const metrics = ref<any>(null)
const samplesCached = ref(false)
const samplesCachedAt = ref('')
const samplesCacheTtl = ref<number | null>(null)
const chartEl = ref<HTMLDivElement | null>(null)
let chart: echarts.ECharts | null = null

const kpis = computed(() => {
  const rows = predictions.value
  const n = rows.length
  const over = rows.filter((r) => r.predicted_status === '预计超限').length
  const near = rows.filter((r) => r.predicted_status === '接近边界').length
  const ok = rows.filter((r) => r.predicted_status === '预计规格内').length
  return [
    { l: '本页已预测', n: String(n) },
    { l: '预计规格内', n: String(ok) },
    { l: '接近边界', n: String(near) },
    { l: '预计超限', n: String(over) },
  ]
})

async function loadSamples() {
  loading.value = true
  error.value = ''
  try {
    const params: Record<string, unknown> = {
      scenario: 'pull_force',
      current: filters.value.current,
      size: filters.value.size,
    }
    if (filters.value.process_type) params.process_type = filters.value.process_type
    if (filters.value.test_type) params.test_type = filters.value.test_type
    if (filters.value.wo_no) params.wo_no = filters.value.wo_no
    if (filters.value.barcode) params.barcode = filters.value.barcode
    const res = await getSamples(params)
    if (!res.ok) {
      error.value = res.message
      samples.value = []
      total.value = 0
      samplesCached.value = false
      samplesCachedAt.value = ''
      return
    }
    samples.value = res.data.records || []
    total.value = res.data.total || 0
    samplesCached.value = !!res.cached
    samplesCachedAt.value = res.cached_at || ''
    samplesCacheTtl.value = res.cache_ttl_sec ?? null
  } catch (e: any) {
    error.value = e?.response?.data?.message || e.message || '加载失败'
  } finally {
    loading.value = false
  }
}

async function loadPredictions() {
  const res = await getPredictions({ scenario: 'pull_force', limit: 80 })
  predictions.value = res.data.records || []
  await nextTick()
  renderChart()
}

async function loadMetrics() {
  try {
    const res = await getMetrics()
    metrics.value = res.data
  } catch {
    metrics.value = null
  }
}

async function runPredict(ids?: any[]) {
  predicting.value = true
  error.value = ''
  try {
    const payload: Record<string, unknown> = {
      scenario: 'pull_force',
      persist: true,
      current: filters.value.current,
      size: filters.value.size,
    }
    if (ids?.length) payload.ids = ids
    else {
      if (filters.value.process_type) payload.process_type = filters.value.process_type
      if (filters.value.test_type) payload.test_type = filters.value.test_type
      if (filters.value.wo_no) payload.wo_no = filters.value.wo_no
      if (filters.value.barcode) payload.barcode = filters.value.barcode
    }
    const res = await predict(payload)
    if (!res.ok) {
      error.value = res.message
      return
    }
    await loadPredictions()
  } catch (e: any) {
    error.value = e?.response?.data?.message || e.message || '预测失败'
  } finally {
    predicting.value = false
  }
}

function renderChart() {
  if (!chartEl.value) return
  if (!chart) chart = echarts.init(chartEl.value)
  const rows = predictions.value.filter((r) => r.predicted_force != null)
  chart.setOption({
    title: { text: '预测力值对照规格（gf）', left: 0, textStyle: { fontSize: 13 } },
    tooltip: { trigger: 'item' },
    legend: { data: ['预测力值', '实际力值', '下限', '上限'] },
    grid: { left: 48, right: 16, top: 40, bottom: 48 },
    xAxis: { type: 'category', data: rows.map((r) => r.barcode), axisLabel: { rotate: 45, fontSize: 10 } },
    yAxis: { type: 'value', name: 'gf' },
    series: [
      { name: '预测力值', type: 'scatter', data: rows.map((r) => r.predicted_force), symbolSize: 10 },
      { name: '实际力值', type: 'scatter', data: rows.map((r) => r.actual_force), symbolSize: 8 },
      { name: '下限', type: 'line', data: rows.map((r) => r.min_ok_value), symbol: 'none', lineStyle: { type: 'dashed' } },
      { name: '上限', type: 'line', data: rows.map((r) => r.max_ok_value), symbol: 'none', lineStyle: { type: 'dashed' } },
    ],
  })
}

watch(() => predictions.value, () => renderChart())
onMounted(async () => {
  window.addEventListener('resize', () => chart?.resize())
  await Promise.all([loadSamples(), loadPredictions(), loadMetrics()])
})
</script>

<template>
  <div>
    <el-alert
      title="对象粒度是单条检测（条码 + 检测项目 + 检查时间），不要把结果当成整单或整批判定。模型只用产品属性、测试标准、批次和可对齐的配粉；passForce / 结果 / 实际力值只作对照，未入模。现场未做机台数采，不是「设定值→拉力」模型。"
      type="info"
      :closable="false"
      style="margin-bottom: 16px"
    />

    <div class="kpis">
      <div class="kpi" v-for="item in kpis" :key="item.l">
        <div class="n">{{ item.n }}</div>
        <div class="l">{{ item.l }}</div>
      </div>
    </div>

    <div class="card" v-if="metrics">
      <h3>模拟数据时间切分评估（仅证明工程闭环）</h3>
      <div class="muted">
        训练 {{ metrics.n_train }} / 测试 {{ metrics.n_test }} ·
        RMSE {{ metrics.rmse?.toFixed?.(3) ?? metrics.rmse }} ·
        MAE {{ metrics.mae?.toFixed?.(3) ?? metrics.mae }} ·
        R² {{ metrics.r2?.toFixed?.(3) ?? metrics.r2 }} ·
        超限判定一致率 {{ metrics.spec_over_limit_accuracy?.toFixed?.(3) ?? metrics.spec_over_limit_accuracy }}
        <span v-if="metrics.note"> · {{ metrics.note }}</span>
      </div>
    </div>

    <div class="card">
      <h3>检测样本（来自当前数据源）</h3>
      <p class="muted" v-if="samplesCached">
        本页列表可能来自短时缓存{{ samplesCacheTtl ? `（${samplesCacheTtl} 秒）` : '' }}{{ samplesCachedAt ? `，缓存于 ${samplesCachedAt}（Asia/Shanghai）` : '' }}。
      </p>
      <el-form :inline="true" @submit.prevent="loadSamples">
        <el-form-item label="工序类型">
          <el-select v-model="filters.process_type" clearable placeholder="全部" style="width: 140px">
            <el-option label="WB 焊线" :value="1" />
            <el-option label="PB 固晶" :value="2" />
          </el-select>
        </el-form-item>
        <el-form-item label="测试项目">
          <el-select v-model="filters.test_type" clearable placeholder="全部" style="width: 150px">
            <el-option label="管芯推力" :value="1" />
            <el-option label="金线拉力" :value="2" />
            <el-option label="金球推力" :value="3" />
          </el-select>
        </el-form-item>
        <el-form-item label="工单">
          <el-input v-model="filters.wo_no" clearable placeholder="woNo" style="width: 180px" />
        </el-form-item>
        <el-form-item label="条码">
          <el-input v-model="filters.barcode" clearable placeholder="barcode" style="width: 160px" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="loading" @click="filters.current = 1; loadSamples()">查询</el-button>
          <el-button type="success" :loading="predicting" @click="runPredict()">预测本页</el-button>
          <el-button :disabled="!selected.length" :loading="predicting" @click="runPredict(selected.map(s => s.id))">预测勾选</el-button>
        </el-form-item>
      </el-form>
      <el-alert v-if="error" :title="error" type="error" show-icon style="margin-bottom: 12px" />
      <el-table :data="samples" border stripe v-loading="loading" @selection-change="selected = $event" height="320">
        <el-table-column type="selection" width="44" />
        <el-table-column prop="barcode" label="条码" width="120" />
        <el-table-column prop="wo_no" label="工单" width="150" />
        <el-table-column prop="part_model" label="型号" width="120" />
        <el-table-column prop="test_type_label" label="测试项目" width="110" />
        <el-table-column prop="process_type_label" label="工序" width="100" />
        <el-table-column prop="machine_name" label="机台" width="90" />
        <el-table-column prop="check_time_shanghai" label="检查时间 (上海)" width="170" />
        <el-table-column prop="min_ok_value" label="下限" width="80" />
        <el-table-column prop="max_ok_value" label="上限" width="80" />
        <el-table-column prop="force" label="实测力值" width="90" />
        <el-table-column prop="result" label="实测结果" width="90" />
        <el-table-column prop="has_powder" label="配粉" width="80">
          <template #default="{ row }">{{ row.has_powder ? '已对齐' : '缺失' }}</template>
        </el-table-column>
      </el-table>
      <div style="margin-top: 12px; display:flex; justify-content:flex-end">
        <el-pagination
          background
          layout="prev, pager, next, total"
          :total="total"
          :page-size="filters.size"
          :current-page="filters.current"
          @current-change="(p:number) => { filters.current = p; loadSamples() }"
        />
      </div>
    </div>

    <div class="grid-2">
      <div class="card">
        <h3>预测结果</h3>
        <p class="muted">点击行进入详情，查看 SHAP、过站、配粉、胶材、标准和 SPC 对照。</p>
        <el-table :data="predictions" border stripe height="360" @row-click="(row:any) => router.push(`/detail/${row.prediction_id}`)">
          <el-table-column prop="barcode" label="条码" width="120" />
          <el-table-column prop="test_type_label" label="项目" width="100" />
          <el-table-column prop="predicted_force" label="预测力值 (gf)" width="120">
            <template #default="{ row }">{{ row.predicted_force?.toFixed?.(3) ?? row.predicted_force }}</template>
          </el-table-column>
          <el-table-column prop="actual_force" label="实测" width="80" />
          <el-table-column prop="min_ok_value" label="下限" width="70" />
          <el-table-column prop="max_ok_value" label="上限" width="70" />
          <el-table-column label="状态" width="110">
            <template #default="{ row }">
              <el-tag :type="statusTag(row.predicted_status)" size="small">{{ row.predicted_status }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="source_label" label="来源" width="120" />
        </el-table>
      </div>
      <div class="card">
        <div ref="chartEl" class="chart"></div>
      </div>
    </div>
  </div>
</template>
