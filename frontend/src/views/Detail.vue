<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import * as echarts from 'echarts'
import { diagnose, getPrediction, statusTag } from '../api/client'

const props = defineProps<{ id: string }>()
const router = useRouter()
const loading = ref(false)
const error = ref('')
const detail = ref<any>(null)
const agent = ref<any>(null)
const agentLoading = ref(false)
const shapEl = ref<HTMLDivElement | null>(null)
let chart: echarts.ECharts | null = null

const evidence = computed(() => detail.value?.evidence || {})

function renderShap() {
  const shap = detail.value?.shap
  if (!shapEl.value || !shap?.features) return
  if (!chart) chart = echarts.init(shapEl.value)
  const top = [...(shap.top || shap.features)].slice(0, 12).reverse()
  chart.setOption({
    title: { text: 'SHAP 贡献（真实 TreeExplainer，非 LLM 分数）', textStyle: { fontSize: 13 } },
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { left: 140, right: 24, top: 36, bottom: 24 },
    xAxis: { type: 'value', name: 'SHAP' },
    yAxis: {
      type: 'category',
      data: top.map((f: any) => `${f.name}${f.raw != null ? ' = ' + f.raw : ''}`),
    },
    series: [
      {
        type: 'bar',
        data: top.map((f: any) => ({
          value: f.shap,
          itemStyle: { color: f.shap >= 0 ? '#cf1322' : '#1677ff' },
        })),
      },
    ],
  })
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const res = await getPrediction(Number(props.id))
    if (!res.ok) {
      error.value = res.message
      return
    }
    detail.value = res.data
    await nextTick()
    renderShap()
  } catch (e: any) {
    error.value = e?.response?.data?.message || e.message || '加载失败'
  } finally {
    loading.value = false
  }
}

async function runAgent() {
  agentLoading.value = true
  try {
    const res = await diagnose(Number(props.id))
    agent.value = res.data
  } catch (e: any) {
    error.value = e?.response?.data?.message || e.message || '诊断失败'
  } finally {
    agentLoading.value = false
  }
}

onMounted(async () => {
  window.addEventListener('resize', () => chart?.resize())
  await load()
  await runAgent()
})
</script>

<template>
  <div v-loading="loading">
    <el-button @click="router.push('/')">返回工作台</el-button>
    <el-alert v-if="error" :title="error" type="error" show-icon style="margin: 12px 0" />

    <div class="card" style="margin-top: 12px" v-if="detail">
      <h3>单条检测预测</h3>
      <p class="muted">粒度：条码 + 检测项目 + 检查时间。这不是整单或整批判定。</p>
      <el-descriptions :column="3" border>
        <el-descriptions-item label="条码">{{ detail.barcode }}</el-descriptions-item>
        <el-descriptions-item label="工单">{{ detail.wo_no }}</el-descriptions-item>
        <el-descriptions-item label="型号">{{ detail.part_model }}</el-descriptions-item>
        <el-descriptions-item label="测试项目">{{ detail.test_type_label }}</el-descriptions-item>
        <el-descriptions-item label="工序类型">{{ detail.process_type_label }}</el-descriptions-item>
        <el-descriptions-item label="检查时间 (上海)">{{ detail.check_time_shanghai }}</el-descriptions-item>
        <el-descriptions-item label="机台 / 线体">{{ detail.machine_name }} / {{ detail.line_name }}（仅展示，未入模；无设定参数数采）</el-descriptions-item>
        <el-descriptions-item label="线材">{{ detail.wire_spec }} · {{ detail.welding_wire_mode }} · {{ detail.wire_diameter }} um</el-descriptions-item>
        <el-descriptions-item label="数据来源">{{ detail.source_label }}</el-descriptions-item>
        <el-descriptions-item label="预测力值">
          <strong>{{ detail.predicted_force?.toFixed?.(3) ?? detail.predicted_force }}</strong> gf
        </el-descriptions-item>
        <el-descriptions-item label="状态">
          <el-tag :type="statusTag(detail.predicted_status)">{{ detail.predicted_status }}</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="实测力值 / 结果">{{ detail.actual_force }} / {{ detail.result || '—' }}</el-descriptions-item>
        <el-descriptions-item label="规格下限">{{ detail.min_ok_value }}</el-descriptions-item>
        <el-descriptions-item label="规格上限">{{ detail.max_ok_value }}</el-descriptions-item>
        <el-descriptions-item label="安全点 / passForce">{{ detail.safe_point }} / {{ detail.pass_force }}（对照，未入模）</el-descriptions-item>
      </el-descriptions>
      <p class="muted" style="margin-top: 8px">{{ detail.predicted_reason }}</p>
    </div>

    <div class="grid-2">
      <div class="card">
        <div ref="shapEl" class="chart" style="height: 360px"></div>
      </div>
      <div class="card">
        <h3>Agent 诊断</h3>
        <el-button size="small" :loading="agentLoading" @click="runAgent">重新诊断</el-button>
        <el-tag v-if="agent?.llm_used && !agent?.degraded" type="success" size="small" style="margin-left: 8px">已使用本机 LLM</el-tag>
        <el-tag v-else-if="agent?.degraded" type="warning" size="small" style="margin-left: 8px">已降级（规则 + SHAP）</el-tag>
        <p class="muted" v-if="agent?.degraded && agent?.degrade_reason" style="margin: 8px 0 0">{{ agent.degrade_reason }}</p>
        <p class="diag" v-if="agent?.diagnosis">{{ agent.diagnosis }}</p>
        <div v-if="agent?.recommendations?.length">
          <h4>建议</h4>
          <ul>
            <li v-for="(r, i) in agent.recommendations" :key="i">{{ r }}</li>
          </ul>
        </div>
        <div v-if="agent?.rules?.hits?.length">
          <h4>命中 DEMO 规则</h4>
          <p class="muted">{{ agent.rules.disclaimer }}</p>
          <el-tag v-for="h in agent.rules.hits" :key="h.id" style="margin: 0 8px 8px 0">{{ h.id }} {{ h.name }}</el-tag>
        </div>
        <div v-if="agent?.knowledge?.length">
          <h4>引用的 DEMO 知识</h4>
          <p class="muted">以下文档是演示知识，不是工厂正式批准的工艺 SOP。</p>
          <div v-for="k in agent.knowledge" :key="k.chunk_id" class="step" style="margin-bottom: 8px">
            <div><strong>{{ k.chunk_id }}</strong> · {{ k.title }} <el-tag size="small" type="info">{{ k.kind }}</el-tag></div>
            <div class="muted">{{ k.snippet }}</div>
          </div>
        </div>
      </div>
    </div>

    <div class="card">
      <h3>对照证据（同一条拉力场景内，不是新的预测模型）</h3>
      <p class="muted">{{ evidence.disclaimer }}</p>
      <p class="muted">{{ evidence.no_color_temp_model }}</p>
      <el-alert
        v-for="g in evidence.gaps || []"
        :key="g"
        :title="g"
        type="warning"
        :closable="false"
        style="margin-bottom: 8px"
      />

      <h4>全流程过站（固晶 PB / 焊线 WB / 点胶 PC）</h4>
      <p class="muted">{{ evidence.tracking?.message }}</p>
      <div class="step-list" v-if="evidence.tracking?.steps?.length">
        <div class="step" v-for="s in evidence.tracking.steps" :key="s.step_code + s.start_time">
          <strong>{{ s.step_code }} {{ s.step_name }}</strong>
          · {{ s.start_time_shanghai }} → {{ s.end_time_shanghai }}
          · 机台 {{ s.machine_name || '—' }}
          · 结果 {{ s.result || '—' }}
          <div v-if="s.material_name">物料：{{ s.material_code }} {{ s.material_name }} / 批次 {{ s.material_lot || '—' }}</div>
          <div v-if="s.params && Object.keys(s.params).length">参数：{{ s.params }}</div>
          <div class="muted" v-if="s.remark">{{ s.remark }}</div>
        </div>
      </div>
      <div class="step missing" v-for="code in evidence.tracking?.missing_steps || []" :key="'miss-'+code">
        缺失步骤：{{ code }}
      </div>

      <h4 style="margin-top: 16px">配粉配方与实称</h4>
      <p class="muted">{{ evidence.powder?.message }}</p>
      <el-table v-if="evidence.powder?.items?.length" :data="evidence.powder.items" border size="small">
        <el-table-column prop="material_name" label="物料" />
        <el-table-column prop="target_weight" label="配方基准" />
        <el-table-column prop="actual_weight" label="实称" />
        <el-table-column prop="abs_dev" label="绝对偏差" />
      </el-table>
      <p v-else class="muted">未对齐或明细为 0 条，已标明缺失，不会用其他工单配方填补。</p>

      <h4 style="margin-top: 16px">点胶 / 固晶胶物料与参数</h4>
      <p class="muted">{{ evidence.adhesive?.message }}</p>
      <el-table v-if="evidence.adhesive?.items?.length" :data="evidence.adhesive.items" border size="small">
        <el-table-column prop="step_name" label="步骤" width="100" />
        <el-table-column prop="material_code" label="物料编码" width="140" />
        <el-table-column prop="material_name" label="物料名称" />
        <el-table-column prop="material_lot" label="批次" />
        <el-table-column label="参数">
          <template #default="{ row }">{{ JSON.stringify(row.params || {}) }}</template>
        </el-table-column>
        <el-table-column prop="purpose" label="用途" />
      </el-table>

      <h4 style="margin-top: 16px">拉推标准</h4>
      <el-descriptions v-if="evidence.standard" :column="3" border size="small">
        <el-descriptions-item label="型号">{{ evidence.standard.part_model }}</el-descriptions-item>
        <el-descriptions-item label="测试项目">{{ evidence.standard.test_type_label }}</el-descriptions-item>
        <el-descriptions-item label="焊线方式">{{ evidence.standard.welding_wire_mode }}</el-descriptions-item>
        <el-descriptions-item label="下限">{{ evidence.standard.min_ok_value }}</el-descriptions-item>
        <el-descriptions-item label="上限">{{ evidence.standard.max_ok_value }}</el-descriptions-item>
        <el-descriptions-item label="安全点">{{ evidence.standard.safe_point }}</el-descriptions-item>
        <el-descriptions-item label="passForce">{{ evidence.standard.pass_force }}</el-descriptions-item>
        <el-descriptions-item label="说明" :span="2">{{ evidence.standard.note }}</el-descriptions-item>
      </el-descriptions>

      <h4 style="margin-top: 16px">SPC 单值（对照，不是设定参数，也不是色温标签）</h4>
      <p class="muted">{{ evidence.spc?.message }}</p>
      <el-table v-if="evidence.spc?.records?.length" :data="evidence.spc.records" border size="small">
        <el-table-column prop="barcode" label="条码" />
        <el-table-column prop="check_time_shanghai" label="时间 (上海)" />
        <el-table-column prop="spc_value" label="单值" />
        <el-table-column prop="lcl" label="LCL" />
        <el-table-column prop="cl" label="CL" />
        <el-table-column prop="ucl" label="UCL" />
        <el-table-column prop="result" label="结果" />
        <el-table-column prop="role" label="角色" />
      </el-table>
      <p v-else class="muted">无 SPC 单值或接口未接入。</p>
    </div>
  </div>
</template>
