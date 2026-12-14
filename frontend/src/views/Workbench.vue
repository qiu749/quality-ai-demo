<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  getMLForecast,
  getMLRoi,
  getMLStatus,
  getPowderMLForecast,
  recommendPowderRecipe,
  submitMLFeedback,
  trainMLModels,
  trainPowderMLModels,
  updateMLRetrainSchedule,
} from '../api/client'
import { hasPerm } from '../stores/auth'
import { setInvestigationContext } from '../stores/session'

const router = useRouter()

const activeTab = ref<'pull_force' | 'powder'>('pull_force')
const loading = ref(false)
const training = ref(false)
const error = ref('')
const feedback = ref('')
const confirmedRowFor8D = ref<any | null>(null)

// 配粉 ML 预警与配方推荐状态
const powderLoading = ref(false)
const powderTraining = ref(false)
const powderForecast = ref<any>(null)
const powderSearch = ref('')
const powderLevelFilter = ref<'all' | 'high' | 'medium'>('all')
const recProductInput = ref('FM-TP3528WLS-455QH2-R90-AWXSSJ-QTJ5-3')
const recChipInput = ref('')
const recHolderInput = ref('')
const recGlueInput = ref('')
const recPlanQtyInput = ref<string | number>('')
const recLoading = ref(false)
const recResult = ref<any>(null)
const recError = ref('')
let recRequestSeq = 0

function resetRecipeQueryState() {
  recRequestSeq += 1
  recLoading.value = false
  recResult.value = null
  recError.value = ''
}

watch([recProductInput, recChipInput, recHolderInput, recGlueInput, recPlanQtyInput], () => {
  resetRecipeQueryState()
})

const filteredPowderAlerts = computed(() => {
  const rows: any[] = powderForecast.value?.records || []
  const q = powderSearch.value.trim().toLowerCase()
  return rows.filter((r) => {
    if (powderLevelFilter.value !== 'all' && r.risk_level !== powderLevelFilter.value) return false
    if (q && !String(r.order_no || '').toLowerCase().includes(q) && !String(r.product_type || '').toLowerCase().includes(q)) return false
    return true
  })
})

async function loadPowder() {
  powderLoading.value = true
  error.value = ''
  try {
    const res = await getPowderMLForecast({ top_k: 120 })
    if (res.ok) {
      powderForecast.value = res.data || null
      if (!recResult.value && res.data?.records?.length) {
        recProductInput.value = res.data.records[0].product_type || recProductInput.value
      }
    } else {
      error.value = res.message || '加载配粉预警失败'
    }
  } catch (e: any) {
    error.value = e?.response?.data?.message || e?.message || '无法加载配粉预警数据'
  } finally {
    powderLoading.value = false
  }
}

async function switchMainTab(tab: 'pull_force' | 'powder') {
  activeTab.value = tab
  error.value = ''
  if (tab === 'powder' && !powderForecast.value) {
    await loadPowder()
  }
}

async function onRetrainPowder() {
  if (powderTraining.value || !canTrain.value) return
  powderTraining.value = true
  error.value = ''
  feedback.value = '正在只读拉取配粉看板近 35 天真实数据并更新配粉异常与配方模型…'
  try {
    const res = await trainPowderMLModels({ refresh_snapshot: true, days: 35 })
    if (!res.ok) {
      error.value = res.message || '配粉模型训练失败'
      feedback.value = ''
      return
    }
    feedback.value = res.message || '配粉模型训练完成'
    resetRecipeQueryState()
    await loadPowder()
  } catch (e: any) {
    error.value = e?.response?.data?.message || e?.message || '配粉模型训练失败'
    feedback.value = ''
  } finally {
    powderTraining.value = false
  }
}

async function onRecommendRecipe() {
  const pt = String(recProductInput.value ?? '').trim()
  if (!pt || recLoading.value) return
  const payload: {
    product_type: string
    chip_spec?: string
    holder_size?: string
    glue_family?: string
    plan_qty?: number
  } = { product_type: pt }
  const chipStr = String(recChipInput.value ?? '').trim()
  const holderStr = String(recHolderInput.value ?? '').trim()
  const glueStr = String(recGlueInput.value ?? '').trim()
  if (chipStr) payload.chip_spec = chipStr
  if (holderStr) payload.holder_size = holderStr
  if (glueStr) payload.glue_family = glueStr

  const rawQty = recPlanQtyInput.value === null || recPlanQtyInput.value === undefined ? '' : String(recPlanQtyInput.value).trim()
  if (rawQty !== '') {
    const parsedQty = Number(rawQty)
    if (!Number.isFinite(parsedQty) || parsedQty < 1000) {
      recResult.value = null
      recError.value = '计划产量须为不小于 1000 的有效数字；如需使用默认 100000 请留空。'
      return
    }
    payload.plan_qty = parsedQty
  }

  const seq = ++recRequestSeq
  recLoading.value = true
  recResult.value = null
  recError.value = ''
  error.value = ''
  try {
    const res = await recommendPowderRecipe(payload)
    if (seq !== recRequestSeq) return
    if (res.ok) {
      recResult.value = res.data || null
    } else {
      recResult.value = null
      recError.value = res.message || '配方查询失败'
    }
  } catch (e: any) {
    if (seq !== recRequestSeq) return
    recResult.value = null
    recError.value = e?.response?.data?.message || e?.message || '配方查询失败'
  } finally {
    if (seq === recRequestSeq) {
      recLoading.value = false
    }
  }
}

function fmtPct(val: unknown): string {
  if (val === null || val === undefined || val === '') return '—'
  const num = Number(val)
  if (!Number.isFinite(num)) return '—'
  return `${num}%`
}

function fmtRange(range: any): string {
  if (!range || range.min == null || range.max == null) return ''
  if (range.p25 != null && range.p75 != null) {
    return `历史分布 ${range.min}%–${range.max}%（四分位 ${range.p25}%–${range.p75}%）`
  }
  return `分布 ${range.min}%–${range.max}%`
}

function recSourceClass(source?: string): string {
  if (source === 'history_exact') return 'good'
  if (source === 'ml_estimate') return 'mid'
  return 'warn'
}

function askAiToInvestigatePowder(row: any) {
  const sigText = (row.signals || []).slice(0, 2).join('、')
  const prompt = `专项排查配粉工单 ${row.order_no}（产品型号 ${row.product_type}）：核查${sigText || '粉胶配比偏离官方配方'}，拆解各荧光粉与 A/B 胶的实称克重对比配方基准，说明可能原因与点胶前拦截复核建议。`
  setInvestigationContext({ prompt, riskTitle: `配粉工单 ${row.order_no} 异常排查`, object: row.order_no })
  router.push('/')
}

const trained = ref(false)
const summary = ref<any>(null)
const forecast = ref<any>(null)
const roiDays = ref<7 | 30>(30)
const roiData = ref<any>(null)
const trainingRuns = ref<any[]>([])
const retrainCfg = ref<any>(null)

const itemFilter = ref<string>('all')
const levelFilter = ref<'all' | 'priority' | 'high' | 'medium'>('all')
const equipFilter = ref<string>('')

// 现场核查回流弹窗状态
const fbModalRow = ref<any | null>(null)
const fbVerdict = ref<'confirmed' | 'false_positive' | 'resolved'>('confirmed')
const fbNote = ref('')
const fbSyncMemory = ref(true)
const fbSaving = ref(false)

// 自动滚动重训 & 精度历史弹窗
const retrainModalOpen = ref(false)
const retrainSaving = ref(false)
const retrainForm = reactive({
  enabled: false,
  frequency: 'weekly' as 'daily' | 'weekly',
  weekday: 'sun',
  run_time: '03:00',
  pages_per_process: 35,
})
const WEEKDAY_OPTS = [
  { id: 'sun', label: '周日' },
  { id: 'mon', label: '周一' },
  { id: 'tue', label: '周二' },
  { id: 'wed', label: '周三' },
  { id: 'thu', label: '周四' },
  { id: 'fri', label: '周五' },
  { id: 'sat', label: '周六' },
]

const canTrain = computed(() => hasPerm('schedule:write'))

const modelCards = computed(() => {
  const models = summary.value?.models || {}
  return ['WP100g', 'BS250G', 'BS5KG'].map((k) => models[k]).filter(Boolean)
})

const isSnapshotDegraded = computed(() => {
  const st = forecast.value?.data_status
  return !!st && st !== 'fresh'
})

const hasMissingModel = computed(() => {
  if (!forecast.value) return false
  return !forecast.value.trained || Number(forecast.value.model_missing_count || 0) > 0
})

const priorityCheckCount = computed(() => {
  if (isSnapshotDegraded.value) return 0
  const rows: any[] = forecast.value?.records || []
  return rows.filter((r) => !r.is_recent_dismissed && (r.risk_level === 'high' || r.risk_level === 'medium')).length
})

watch(isSnapshotDegraded, (degraded) => {
  if (degraded && levelFilter.value === 'priority') {
    levelFilter.value = 'all'
  }
})

const dataStatusClass = computed(() => {
  const st = forecast.value?.data_status
  if (st === 'fresh') return 'st-fresh'
  if (st === 'stale' || st === 'incomplete') return 'st-warn'
  return 'st-bad'
})

const filteredAlerts = computed(() => {
  const rows: any[] = forecast.value?.records || []
  const q = equipFilter.value.trim().toLowerCase()
  return rows.filter((r) => {
    if (itemFilter.value !== 'all' && r.check_item !== itemFilter.value) return false
    if (levelFilter.value === 'priority' && !isSnapshotDegraded.value) {
      if (r.is_recent_dismissed || (r.risk_level !== 'high' && r.risk_level !== 'medium')) return false
    } else if (levelFilter.value !== 'all' && levelFilter.value !== 'priority' && r.risk_level !== levelFilter.value) {
      return false
    }
    if (q && !String(r.equip_id || '').toLowerCase().includes(q) && !String(r.part_model || '').toLowerCase().includes(q)) return false
    return true
  })
})

function fmtTime(iso?: string) {
  if (!iso) return '—'
  const normalized = /([zZ]|[+-]\d{2}:\d{2})$/.test(iso) ? iso : iso + 'Z'
  const d = new Date(normalized)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString('zh-CN', { hour12: false, timeZone: 'Asia/Shanghai', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

async function loadAll() {
  loading.value = true
  error.value = ''
  try {
    const [st, fc, roi] = await Promise.all([
      getMLStatus(),
      getMLForecast({ top_k: 60 }),
      getMLRoi(roiDays.value),
    ])
    if (st.ok) {
      trained.value = !!st.data?.trained
      summary.value = st.data?.summary || null
    }
    if (fc.ok) {
      forecast.value = fc.data || null
      if (!summary.value && fc.data?.summary) summary.value = fc.data.summary
    }
    if (roi.ok && roi.data) {
      roiData.value = roi.data.roi || null
      trainingRuns.value = roi.data.training_runs || []
      retrainCfg.value = roi.data.retrain_schedule || null
    }
  } catch (e: any) {
    error.value = e?.response?.data?.message || e?.message || '无法加载机器学习预测状态'
  } finally {
    loading.value = false
  }
}

async function switchRoiDays(d: 7 | 30) {
  if (roiDays.value === d) return
  roiDays.value = d
  try {
    const roi = await getMLRoi(d)
    if (roi.ok && roi.data) {
      roiData.value = roi.data.roi || null
      trainingRuns.value = roi.data.training_runs || []
      retrainCfg.value = roi.data.retrain_schedule || null
    }
  } catch {
    // 静默忽略切换失败
  }
}

function openRetrainModal() {
  const cfg = retrainCfg.value
  retrainForm.enabled = !!cfg?.enabled
  retrainForm.frequency = cfg?.frequency === 'daily' ? 'daily' : 'weekly'
  retrainForm.weekday = cfg?.weekday || 'sun'
  retrainForm.run_time = cfg?.run_time || '03:00'
  retrainForm.pages_per_process = Number(cfg?.pages_per_process || 35)
  retrainModalOpen.value = true
}

async function onSaveRetrainSchedule() {
  if (retrainSaving.value || !canTrain.value) return
  retrainSaving.value = true
  error.value = ''
  try {
    const res = await updateMLRetrainSchedule({
      enabled: retrainForm.enabled,
      frequency: retrainForm.frequency,
      weekday: retrainForm.weekday,
      run_time: retrainForm.run_time,
      pages_per_process: retrainForm.pages_per_process,
    })
    if (!res.ok) {
      error.value = res.message || '保存自动重训计划失败'
      return
    }
    retrainCfg.value = res.data?.config || retrainCfg.value
    feedback.value = res.message || '已更新自动滚动重训计划'
    retrainModalOpen.value = false
  } catch (e: any) {
    error.value = e?.response?.data?.message || e?.message || '保存自动重训计划失败'
  } finally {
    retrainSaving.value = false
  }
}

function askAiFor8D(row: any, extraNote = '') {
  const note = (extraNote || row.latest_feedback?.note || '').trim()
  const noteTxt = note ? `（现场核查现象：${note}）` : ''
  const prompt = `请为已确认真异常的机台 ${row.equip_id}（${row.check_item_label}，型号 ${row.part_model}）生成标准 8D 异常报告初稿（D1–D5）${noteTxt}：核查同型号机台实测对比与受影响批次/工单范围，按 D1 团队与问题描述、D2 现象定量表征、D3 临时围堵措施（ICA）、D4 潜在根因分析（结合知识库 SOP，注明待现场验证）、D5 纠正措施与验证计划完整输出。`
  setInvestigationContext({ prompt, riskTitle: `${row.equip_id} 8D 异常报告初稿`, object: row.equip_id })
  router.push('/')
}

async function onRetrain() {
  if (training.value || !canTrain.value) return
  training.value = true
  error.value = ''
  feedback.value = '正在从真实 MOM 拉取最新历史抽检数据并重新训练 3 项独立模型（约 30–60 秒）…'
  try {
    const res = await trainMLModels({ refresh_snapshot: true, pages_per_process: 35 })
    if (!res.ok) {
      error.value = res.message || '训练失败'
      feedback.value = ''
      return
    }
    feedback.value = res.message || '模型训练完成'
    await loadAll()
  } catch (e: any) {
    error.value = e?.response?.data?.message || e?.message || '模型训练失败'
    feedback.value = ''
  } finally {
    training.value = false
  }
}

function askAiToInvestigate(row: any) {
  const sigText = (row.signals || [])
    .filter((s: unknown) => typeof s === 'string' && s.trim() && !s.includes('null'))
    .slice(0, 2)
    .join('、')
  const fbTxt = row.latest_feedback ? `（近期核查：${row.latest_feedback.verdict_label}）` : ''
  const predTxt =
    row.model_used && row.pred_next_fmin_p15 != null
      ? `，当前下卡保守下界 ${row.pred_next_fmin_p15}g（规格下限 ${row.spec_low}g）`
      : `，当前仅依据过程漂移监控（最近实测最低值 ${row.latest_f_min}g，规格下限 ${row.spec_low}g，该项未建模）`
  const prompt = `专项排查机台 ${row.equip_id}（${row.check_item_label}，型号 ${row.part_model}）${fbTxt}${predTxt}：核查${sigText || '逼近规格下限与过程漂移'}属于单机个体退化还是同型号共性波动，对比同型号机台并结合 SOP 给出排查步骤。`
  setInvestigationContext({ prompt, riskTitle: `${row.equip_id} ${row.check_item} 漂移预警`, object: row.equip_id })
  router.push('/')
}

function openFeedback(row: any) {
  if (isSnapshotDegraded.value) {
    error.value = '当前快照非新鲜有效状态，仅支持查看历史记录，暂不支持写入现场核查结论。'
    return
  }
  fbModalRow.value = row
  fbVerdict.value = (row.latest_feedback?.verdict as any) || 'confirmed'
  fbNote.value = row.latest_feedback?.note || ''
  fbSyncMemory.value = true
}

async function onSubmitFeedback() {
  if (!fbModalRow.value || fbSaving.value || isSnapshotDegraded.value) return
  fbSaving.value = true
  error.value = ''
  try {
    const row = fbModalRow.value
    const res = await submitMLFeedback({
      equip_id: row.equip_id,
      check_item: row.check_item,
      verdict: fbVerdict.value,
      note: fbNote.value.trim(),
      part_model: row.part_model,
      risk_score: row.risk_score,
      pred_fmin_p15: row.pred_next_fmin_p15 ?? undefined,
      spec_low: row.spec_low,
      sync_memory: fbSyncMemory.value,
    })
    if (!res.ok) {
      error.value = res.message || '提交现场核查失败'
      return
    }
    feedback.value = res.message || '已记录现场核查结论'
    confirmedRowFor8D.value = fbVerdict.value === 'confirmed' ? { ...row, _note: fbNote.value.trim() } : null
    fbModalRow.value = null
    await loadAll()
  } catch (e: any) {
    error.value = e?.response?.data?.message || e?.message || '提交现场核查失败'
  } finally {
    fbSaving.value = false
  }
}

function maxImp(list: any[]): number {
  const vals = (list || []).map((x) => Number(x.importance || 0))
  return Math.max(...vals, 0.0001)
}

function factorSharePct(fi: any, list: any[]): number {
  const top = (list || []).slice(0, 4)
  const total = top.reduce((acc, x) => acc + Math.max(0, Number(x.importance || 0)), 0)
  if (total <= 0) return 0
  return Math.round((Math.max(0, Number(fi.importance || 0)) / total) * 100)
}

function cardStatusBadge(card: any): { cls: string; text: string } {
  const auc = Number(card?.metrics?.low_margin_auc || 0)
  const mape = Number(card?.metrics?.fmin_mape_pct || 99)
  if (auc >= 0.85 && mape <= 15) return { cls: 'good', text: '可直接用于巡检预警' }
  if (auc >= 0.85) return { cls: 'good', text: '适用高风险排序筛选' }
  if (mape <= 12) return { cls: 'mid', text: '力值精准 · 预警配趋势' }
  return { cls: 'mid', text: '建议结合趋势联判' }
}

function trendTags(row: any): Array<{ text: string; cls: string; title: string }> {
  const tags: Array<{ text: string; cls: string; title: string }> = []
  const cusum = Number(row.cusum_lower || 0)
  const ewma = Number(row.ewma_z || 0)
  const vol = Number(row.vol_ratio || 1)
  if (cusum >= 3.5) {
    tags.push({ text: '均值下漂', cls: 'bad', title: `累计下侧偏移 ${cusum}σ` })
  } else if (ewma <= -2.0) {
    tags.push({ text: '中心偏低', cls: 'warn', title: `近期均值偏移 ${ewma}σ` })
  }
  if (vol >= 1.5) {
    tags.push({ text: `离散放大 ${vol.toFixed(1)}×`, cls: 'warn', title: `后半段标准差为前半段的 ${vol} 倍` })
  }
  if (row.days_to_limit != null) {
    tags.push({ text: `约 ${row.days_to_limit} 天触限`, cls: 'bad', title: `按当前下滑斜率（${row.slope_per_day} g/天）估算` })
  }
  if (!tags.length) {
    tags.push({ text: '趋势受控', cls: 'ok', title: `累计偏移 ${cusum}σ，波动比 ${vol}×` })
  }
  return tags
}

onMounted(() => {
  loadAll()
})
</script>

<template>
  <div class="ml-page" data-qa="ml-workbench">
    <header class="ml-head">
      <div>
        <h1>{{ activeTab === 'pull_force' ? '机台过程风险预测与漂移预警' : '配粉比例异常预警与参考配方推荐' }}</h1>
        <p v-if="activeTab === 'pull_force'">
          基于真实 MOM 历史抽检记录，按检验项（WP100g / BS250G / BS5KG）预测下一卡最低力值与安全裕量，结合过程均值漂移与离散度变化，提前识别逼近规格下限（LSL）的异常机台。
        </p>
        <p v-else>
          基于真实配粉看板实称用量与官方配方基准，自动核查粉胶总比、A/B 胶比与单项荧光粉偏差，识别跨工单物料漂移，并基于历史工单给出新单参考配比（不含未采集的分光/色温实测预测）。
        </p>
      </div>
      <div class="ml-actions">
        <div class="seg seg-main" role="tablist">
          <button type="button" :class="{ on: activeTab === 'pull_force' }" @click="switchMainTab('pull_force')">推拉力过程预警</button>
          <button type="button" :class="{ on: activeTab === 'powder' }" @click="switchMainTab('powder')">配粉比例与配方预警</button>
        </div>
        <template v-if="activeTab === 'pull_force'">
          <button class="btn ghost" type="button" @click="openRetrainModal">
            重训计划与历史
          </button>
          <button class="btn ghost" type="button" :disabled="loading" @click="loadAll">
            {{ loading ? '刷新中…' : '刷新数据' }}
          </button>
          <button v-if="canTrain" class="btn primary" type="button" :disabled="training" @click="onRetrain">
            {{ training ? '正在拉数并更新模型…' : '拉取最新 MOM 重训' }}
          </button>
        </template>
        <template v-else>
          <button class="btn ghost" type="button" :disabled="powderLoading" @click="loadPowder">
            {{ powderLoading ? '刷新中…' : '刷新配粉数据' }}
          </button>
          <button v-if="canTrain" class="btn primary" type="button" :disabled="powderTraining" @click="onRetrainPowder">
            {{ powderTraining ? '正在拉取配粉重训…' : '拉取最新配粉重训' }}
          </button>
        </template>
      </div>
    </header>

    <div v-if="feedback" class="ml-banner ok" :class="{ 'is-pulsing': training }">
      <span>{{ feedback }}</span>
      <button
        v-if="confirmedRowFor8D"
        type="button"
        class="banner-8d-btn"
        @click="askAiFor8D(confirmedRowFor8D, confirmedRowFor8D._note || '')"
      >
        为 {{ confirmedRowFor8D.equip_id }} 一键生成 8D 初稿 →
      </button>
    </div>
    <p v-if="error" class="ml-banner err">{{ error }}</p>

    <!-- ==================== TAB 2: 配粉比例异常与参考配方 ML ==================== -->
    <template v-if="activeTab === 'powder'">
      <section class="roi-sec" data-qa="powder-ml-summary">
        <div class="roi-head">
          <span class="roi-title">
            配粉真实数据监控概览（全量 {{ powderForecast?.all_history_orders ?? powderForecast?.total_orders ?? 0 }} 单训练 · 榜单：{{ powderForecast?.window_label || '近 60 天活跃工单' }}）
          </span>
          <span class="sec-meta" v-if="powderForecast?.snapshot_fetched_at">更新于 {{ fmtTime(powderForecast.snapshot_fetched_at) }}</span>
        </div>
        <div class="roi-grid">
          <div class="roi-card">
            <span class="roi-l">当前窗口监控工单</span>
            <strong class="roi-v">{{ powderForecast?.total_orders ?? 0 }} 单</strong>
            <span class="roi-sub">全量库覆盖 {{ powderForecast?.unique_products ?? 0 }} 款产品型号</span>
          </div>
          <div class="roi-card">
            <span class="roi-l">高风险配比异常</span>
            <strong class="roi-v" style="color: #c0392b">{{ powderForecast?.high_risk_count ?? 0 }} 单</strong>
            <span class="roi-sub">粉胶总比 / A·B 胶比或单项荧光粉显著偏离</span>
          </div>
          <div class="roi-card">
            <span class="roi-l">关注偏移 / 中途换配方</span>
            <strong class="roi-v">{{ powderForecast?.medium_risk_count ?? 0 }} 单</strong>
            <span class="roi-sub">其中单工单多次调粉 {{ powderForecast?.multi_recipe_count ?? 0 }} 单</span>
          </div>
          <div class="roi-card">
            <span class="roi-l">配方粉胶比预测模型</span>
            <strong class="roi-v good">
              R² {{ powderForecast?.summary?.recipe_models?.phosphor_glue_ratio?.r2 ?? '—' }}
            </strong>
            <span class="roi-sub">
              未来盲测误差较基线降低 {{ powderForecast?.summary?.recipe_models?.phosphor_glue_ratio?.mae_gain_pct ?? '—' }}%
            </span>
          </div>
        </div>
      </section>

      <!-- 配粉工单异常预警榜 -->
      <section class="ml-sec">
        <div class="sec-head">
          <div>
            <h2>实时配粉配比异常预警榜</h2>
            <span class="sec-meta" v-if="powderForecast">
              已自动对齐工单实称克重与官方配方基准（多配方工单按 NNLS 自动拆锅核对）
            </span>
          </div>
          <div class="ml-filters">
            <input v-model="powderSearch" type="search" class="equip-search" placeholder="搜工单号或产品型号…" />
            <div class="seg">
              <button type="button" :class="{ on: powderLevelFilter === 'all' }" @click="powderLevelFilter = 'all'">全部</button>
              <button type="button" :class="{ on: powderLevelFilter === 'high' }" @click="powderLevelFilter = 'high'">高风险</button>
              <button type="button" :class="{ on: powderLevelFilter === 'medium' }" @click="powderLevelFilter = 'medium'">关注偏移</button>
            </div>
          </div>
        </div>
        <div class="ml-table-wrap">
          <table class="ml-table">
            <thead>
              <tr>
                <th>风险等级</th>
                <th>工单号</th>
                <th>产品型号</th>
                <th>实称总重</th>
                <th>实称 / 配方粉胶比</th>
                <th>粉胶比偏差</th>
                <th>A/B 胶偏差</th>
                <th>异常与漂移信号</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in filteredPowderAlerts.slice(0, 35)" :key="row.order_no">
                <td>
                  <span class="lvl-pill" :class="row.risk_level">{{ row.risk_level_label }} · {{ row.risk_score }}</span>
                </td>
                <td class="mono"><strong>{{ row.order_no }}</strong></td>
                <td class="part-cell" :title="row.product_type">{{ row.product_type }}</td>
                <td class="mono">{{ row.total_actual_g }} g</td>
                <td class="mono">{{ row.phosphor_glue_ratio_pct }}% / <span class="muted-sm">{{ row.expected_pg_ratio_pct }}%</span></td>
                <td class="mono" :class="{ 'txt-bad': Math.abs(row.pg_dev_pct) >= 3, 'txt-warn': Math.abs(row.pg_dev_pct) >= 1.2 && Math.abs(row.pg_dev_pct) < 3 }">
                  {{ row.pg_dev_pct > 0 ? '+' : '' }}{{ row.pg_dev_pct }}%
                </td>
                <td class="mono" :class="{ 'txt-bad': row.ab_dev_pct != null && Math.abs(row.ab_dev_pct) >= 1 }">
                  <template v-if="row.ab_dev_pct != null">{{ row.ab_dev_pct > 0 ? '+' : '' }}{{ row.ab_dev_pct }}%</template>
                  <template v-else>—</template>
                </td>
                <td class="sig-cell">
                  {{ (row.signals || []).slice(0, 2).join('；') }}
                </td>
                <td>
                  <button type="button" class="link-btn" @click="askAiToInvestigatePowder(row)">AI 排查</button>
                </td>
              </tr>
              <tr v-if="!powderLoading && !filteredPowderAlerts.length">
                <td colspan="9" class="empty-td">当前筛选条件下暂无配粉预警工单。</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <!-- 跨工单物料系统性偏移 + 智能参考配方推荐 -->
      <section class="ml-sec powder-bottom-grid">
        <div class="powder-card">
          <div class="sec-head" style="margin-bottom: 10px">
            <h2>高频荧光粉 / 胶水系统性称重偏移</h2>
            <span class="sec-meta">跨工单统计，辅助识别电子秤漂移或某款粉持续偏多/偏少</span>
          </div>
          <div class="ml-table-wrap">
            <table class="ml-table">
              <thead>
                <tr>
                  <th>物料编号</th>
                  <th>类型</th>
                  <th>涉及工单</th>
                  <th>平均偏移</th>
                  <th>超 ±1% 工单</th>
                  <th>趋势判定</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="m in (powderForecast?.material_drift || []).slice(0, 8)" :key="m.material_no">
                  <td class="mono"><strong>{{ m.material_no }}</strong></td>
                  <td>{{ m.role }}</td>
                  <td class="mono">{{ m.order_count }} 单</td>
                  <td class="mono" :class="{ 'txt-bad': Math.abs(m.mean_dev_pct) >= 1.5, 'txt-warn': Math.abs(m.mean_dev_pct) >= 0.8 && Math.abs(m.mean_dev_pct) < 1.5 }">
                    {{ m.mean_dev_pct > 0 ? '+' : '' }}{{ m.mean_dev_pct }}%
                  </td>
                  <td class="mono">{{ m.over_1pct_count }} 单</td>
                  <td><span class="lvl-pill" :class="m.bias_label === '均值居中' ? 'low' : 'medium'">{{ m.bias_label }}</span></td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <div class="powder-card">
          <div class="sec-head" style="margin-bottom: 10px">
            <h2>智能参考配方查询（历史配方与新单估算）</h2>
            <span class="sec-meta">已知完整型号优先返回历史同款中位数；新型号或换 BOM 请补齐芯片、支架、胶水后再估算</span>
          </div>
          <div class="rec-form">
            <input
              v-model="recProductInput"
              type="text"
              class="equip-search rec-main-input"
              placeholder="输入产品型号（必填），如 FM-TP3528WLS-455QH2-R90..."
              @keyup.enter="onRecommendRecipe"
            />
            <button type="button" class="btn primary" :disabled="recLoading || !recProductInput.trim()" @click="onRecommendRecipe">
              {{ recLoading ? '查询中…' : '查询参考配方' }}
            </button>
          </div>
          <div class="rec-bom-grid">
            <label class="rec-bom-field">
              <span>芯片规格（可选）</span>
              <input v-model="recChipInput" type="text" class="rec-bom-input" placeholder="如 F1530J-C-452-280" @keyup.enter="onRecommendRecipe" />
            </label>
            <label class="rec-bom-field">
              <span>支架规格（可选）</span>
              <input v-model="recHolderInput" type="text" class="rec-bom-input" placeholder="如 2835 PCT 方杯 0.65H" @keyup.enter="onRecommendRecipe" />
            </label>
            <label class="rec-bom-field">
              <span>胶水系列/料号（可选）</span>
              <input v-model="recGlueInput" type="text" class="rec-bom-input" placeholder="如 GE11 或 GE11B-K" @keyup.enter="onRecommendRecipe" />
            </label>
            <label class="rec-bom-field">
              <span>计划产量（可选，颗）</span>
              <input v-model="recPlanQtyInput" type="number" min="1000" step="10000" class="rec-bom-input" placeholder="默认 100000" @keyup.enter="onRecommendRecipe" />
            </label>
          </div>

          <p v-if="recError" class="ml-banner err" style="margin-top: 8px; margin-bottom: 0">{{ recError }}</p>

          <div v-if="recResult" class="rec-result">
            <div class="rec-status-bar">
              <span class="mc-pill" :class="recSourceClass(recResult.recommendation_source)">
                {{ recResult.recommendation_source_label || '参考查询结果' }}
              </span>
              <span v-if="recResult.recommendation_source === 'history_exact'" class="rec-meta-pill">
                同款样本 {{ recResult.exact_match_count }} 单
              </span>
              <span v-if="recResult.bom_mismatch_excluded_count" class="rec-meta-pill warn">
                已排除 {{ recResult.bom_mismatch_excluded_count }} 单 BOM 不匹配配方
              </span>
              <span v-if="recResult.match_scope_note" class="rec-scope-txt">{{ recResult.match_scope_note }}</span>
            </div>

            <div v-if="recResult.recommendation_source === 'insufficient_info'" class="rec-missing-box">
              <strong>资料不足，暂不输出估算数值</strong>
              <p>{{ recResult.hint }}</p>
              <ul v-if="recResult.missing_field_details?.length" class="rec-missing-list">
                <li v-for="m in recResult.missing_field_details" :key="m.field">
                  <b>{{ m.label }}</b>：{{ m.hint }}
                </li>
              </ul>
            </div>

            <div v-else class="rec-kpis">
              <div>
                <span>{{ recResult.recommendation_source === 'history_exact' ? '历史中位粉胶总比' : 'ML 点估计粉胶总比' }}</span>
                <strong>{{ fmtPct(recResult.predicted_pg_ratio_pct) }}</strong>
                <small v-if="recResult.pg_ratio_range" class="rec-kpi-sub">{{ fmtRange(recResult.pg_ratio_range) }}</small>
              </div>
              <div>
                <span>{{ recResult.recommendation_source === 'history_exact' ? '历史中位红粉占比' : 'ML 点估计红粉占比' }}</span>
                <strong>{{ fmtPct(recResult.predicted_red_share_pct) }}</strong>
                <small v-if="recResult.red_share_range" class="rec-kpi-sub">{{ fmtRange(recResult.red_share_range) }}</small>
              </div>
              <div>
                <span>识别系列 / 显指</span>
                <strong>{{ recResult.query?.parsed_features?.color_series || '—' }} · {{ recResult.query?.parsed_features?.cri_code || '—' }}</strong>
                <small class="rec-kpi-sub">{{ recResult.evidence_summary }}</small>
              </div>
            </div>

            <p v-if="recResult.offline_error_note" class="rec-offline-err">
              独立离线误差说明：{{ recResult.offline_error_note }}
            </p>

            <div v-if="recResult.similar_recipes?.length" class="rec-sim-list">
              <div class="mc-feat-title" style="margin-top: 8px">
                {{ recResult.recommendation_source === 'history_exact' ? '命中的同款历史配方明细' : '相似历史依据（仅供参考）' }}
              </div>
              <div v-for="sim in recResult.similar_recipes.slice(0, 3)" :key="sim.order_no" class="sim-card">
                <div class="sim-head">
                  <strong>工单 {{ sim.order_no }}</strong>
                  <span>匹配度 {{ sim.similarity_score }} · 粉胶比 {{ fmtPct(sim.expected_pg_ratio_pct) }} · 红粉 {{ fmtPct(sim.red_share_pct) }}</span>
                </div>
                <div class="sim-pt">{{ sim.product_type }}</div>
                <div v-if="sim.match_reasons?.length || sim.bom_mismatches?.length" class="sim-tags">
                  <span v-for="rs in (sim.match_reasons || [])" :key="rs" class="sim-reason">{{ rs }}</span>
                  <span v-for="mm in (sim.bom_mismatches || [])" :key="mm" class="sim-mismatch">{{ mm }}</span>
                </div>
                <div class="sim-items">
                  <span v-for="it in sim.recipe_items" :key="it.material_no" class="sim-chip">
                    {{ it.material_no }}（{{ it.def_name }}）：<b>{{ it.base_num }}g</b>
                  </span>
                </div>
              </div>
            </div>
            <p v-else class="rec-note">历史库中暂无满足匹配条件的相似案例。</p>
            <p class="rec-note">{{ recResult.note }}</p>
          </div>
          <p v-else-if="!recLoading && !recError" class="rec-note" style="margin-top: 12px">
            输入产品型号并点击「查询参考配方」即可检索历史同款中位数；若为新型号或换 BOM，请补充芯片、支架、胶水信息后再估算。修改条件后会自动清空上次结果，避免误看陈旧数据。
          </p>
        </div>
      </section>
    </template>

    <!-- ==================== TAB 1: 推拉力过程预测与漂移预警 ==================== -->
    <template v-else>
    <!-- 0. 预警成效与 ROI 概览条 -->
    <section class="roi-sec" data-qa="ml-roi-strip">
      <div class="roi-head">
        <span class="roi-title">预警闭环成效（近 {{ roiDays }} 天）</span>
        <div class="seg seg-sm">
          <button type="button" :class="{ on: roiDays === 7 }" @click="switchRoiDays(7)">近 7 天</button>
          <button type="button" :class="{ on: roiDays === 30 }" @click="switchRoiDays(30)">近 30 天</button>
        </div>
      </div>
      <div v-if="loading && !roiData" class="roi-grid">
        <div v-for="n in 4" :key="n" class="roi-card">
          <span class="sk-bar" style="width: 82px; height: 11px"></span>
          <span class="sk-bar" style="width: 68px; height: 22px; margin-top: 8px"></span>
          <span class="sk-bar" style="width: 130px; height: 10px; margin-top: 8px"></span>
        </div>
      </div>
      <div v-else class="roi-grid">
        <div class="roi-card">
          <span class="roi-l">现场核查闭环</span>
          <strong class="roi-v">{{ roiData?.total_feedback ?? 0 }} 次</strong>
          <span class="roi-sub">真异常 {{ roiData?.confirmed_count ?? 0 }} · 已处置 {{ roiData?.resolved_count ?? 0 }} · 误报 {{ roiData?.false_positive_count ?? 0 }}</span>
        </div>
        <div class="roi-card">
          <span class="roi-l">现场确认有效率</span>
          <strong class="roi-v" :class="{ good: (roiData?.verified_precision_pct ?? 0) >= 70 }">
            {{ roiData?.verified_precision_pct != null ? roiData.verified_precision_pct + '%' : '待核查积累' }}
          </strong>
          <span class="roi-sub">真异常 + 已处置占全部核查比例</span>
        </div>
        <div class="roi-card">
          <span class="roi-l">ML 雷达自动巡检</span>
          <strong class="roi-v">{{ roiData?.radar_scans_total ?? 0 }} 次</strong>
          <span class="roi-sub">平稳跳过 {{ roiData?.radar_calm_skips ?? 0 }} 次（省算力）· 唤醒深查 {{ roiData?.radar_triggered_runs ?? 0 }} 次</span>
        </div>
        <div class="roi-card roi-card-act" @click="openRetrainModal" role="button" tabindex="0">
          <span class="roi-l">定时滚动重训</span>
          <strong class="roi-v" :class="{ good: retrainCfg?.enabled }">
            {{ retrainCfg?.enabled ? '已开启' : '未开启' }}
          </strong>
          <span class="roi-sub">
            <template v-if="retrainCfg?.enabled">{{ retrainCfg.schedule_label }} · 已记录 {{ trainingRuns.length }} 次</template>
            <template v-else>点击配置周期重训 · 已记录 {{ trainingRuns.length }} 次</template>
          </span>
        </div>
      </div>
    </section>

    <!-- 1. 机台过程风险预警榜（置顶：QE 进页面先看重点机台） -->
    <section class="ml-sec">
      <div class="sec-head">
        <div>
          <div class="sec-title-row">
            <h2>{{ isSnapshotDegraded ? '机台过程风险预警榜（历史/降级参考）' : '实时机台风险预警榜' }}</h2>
            <span v-if="forecast?.data_status" class="status-pill" :class="dataStatusClass">
              {{ forecast.data_status_label || forecast.data_status }}
            </span>
          </div>
          <div class="sec-meta-stack" v-if="forecast">
            <span class="sec-meta">
              当前列表 {{ forecast.total_machines }} 台次 ·
              <template v-if="isSnapshotDegraded">
                历史记录高风险 <strong>{{ forecast.high_risk_count }}</strong> · 过程漂移关注 <strong>{{ forecast.medium_risk_count }}</strong>（非新鲜快照，仅供历史查看）
              </template>
              <template v-else>
                待处理高风险 <strong>{{ forecast.active_high_risk_count ?? forecast.high_risk_count }}</strong>
                <template v-if="forecast.dismissed_recent_count">（近期已核查消警 {{ forecast.dismissed_recent_count }}）</template>
                · 过程漂移关注 <strong>{{ forecast.medium_risk_count }}</strong>
              </template>
            </span>
            <span class="sec-meta time-meta">
              快照时间：{{ fmtTime(forecast.snapshot_fetched_at) }} · 最新抽检：{{ fmtTime(forecast.latest_record_time) }}
              <template v-if="forecast.stale_excluded_machines"> · 已排除超期旧机台 {{ forecast.stale_excluded_machines }} 台次</template>
              <template v-if="forecast.unknown_equip_record_count"> · 跳过缺机台记录 {{ forecast.unknown_equip_record_count }} 条</template>
              <template v-if="levelFilter === 'priority' && !isSnapshotDegraded"> · 当前筛选范围：列表内未 48h 消警的高/中风险机台</template>
            </span>
          </div>
          <span v-else-if="loading" class="sk-inline" aria-hidden="true"></span>
        </div>
        <div class="ml-filters">
          <input
            v-model="equipFilter"
            type="search"
            class="equip-search"
            placeholder="搜机台号或料号…"
            aria-label="按机台或料号筛选"
          />
          <div class="seg">
            <button type="button" :class="{ on: itemFilter === 'all' }" @click="itemFilter = 'all'">全部</button>
            <button type="button" :class="{ on: itemFilter === 'WP100g' }" @click="itemFilter = 'WP100g'">WP100g</button>
            <button type="button" :class="{ on: itemFilter === 'BS250G' }" @click="itemFilter = 'BS250G'">BS250G</button>
            <button type="button" :class="{ on: itemFilter === 'BS5KG' }" @click="itemFilter = 'BS5KG'">BS5KG</button>
          </div>
          <div class="seg">
            <button type="button" :class="{ on: levelFilter === 'all' }" @click="levelFilter = 'all'">全部等级</button>
            <button
              v-if="!isSnapshotDegraded"
              type="button"
              :class="{ on: levelFilter === 'priority' }"
              title="筛选当前展示列表中未 48h 消警的高风险与关注漂移机台"
              @click="levelFilter = 'priority'"
            >
              优先核查 ({{ priorityCheckCount }})
            </button>
            <button type="button" :class="{ on: levelFilter === 'high' }" @click="levelFilter = 'high'">高风险</button>
            <button type="button" :class="{ on: levelFilter === 'medium' }" @click="levelFilter = 'medium'">关注漂移</button>
          </div>
        </div>
      </div>

      <div v-if="isSnapshotDegraded" class="ml-banner warn-banner">
        <span><strong>{{ forecast.data_status_label }}：</strong>{{ forecast.data_status_message }}（当前仅可查看历史，已暂停优先核查筛选与现场核查回写）</span>
      </div>
      <div v-if="hasMissingModel" class="ml-banner warn-banner">
        <span>
          <strong>缺模型提示：</strong>
          <template v-if="!forecast.trained">尚未训练推拉力预测模型，当前列表仅展示过程漂移统计，不输出下卡预测且不可判平稳。</template>
          <template v-else>当前有 {{ forecast.model_missing_count }} 台次对应检验项缺少预测模型，这些行仅提供过程漂移监控，不输出下卡预测且不可判平稳。</template>
        </span>
      </div>

      <Transition name="ml-fade" mode="out-in">
        <!-- 首次加载骨架图 -->
        <div v-if="loading && !forecast" key="tbl-skeleton" class="ml-table-wrap sk-wrap" aria-label="正在加载预警榜">
          <div class="sk-progress-bar"></div>
          <div class="sk-table">
            <div class="sk-thead">
              <span v-for="w in [92, 62, 86, 130, 74, 96, 68, 92, 160, 64]" :key="w" class="sk-bar sk-th" :style="{ width: w + 'px' }"></span>
            </div>
            <div v-for="rowIdx in 6" :key="rowIdx" class="sk-tr">
              <span class="sk-bar sk-pill" style="width: 96px"></span>
              <span class="sk-bar" style="width: 58px"></span>
              <span class="sk-bar" style="width: 84px"></span>
              <span class="sk-bar" style="width: 136px"></span>
              <span class="sk-bar" style="width: 56px"></span>
              <span class="sk-bar" style="width: 88px"></span>
              <span class="sk-bar" style="width: 54px"></span>
              <span class="sk-bar sk-pill" style="width: 78px"></span>
              <span class="sk-bar" style="width: 170px"></span>
              <span class="sk-bar" style="width: 56px"></span>
            </div>
          </div>
        </div>

        <!-- 真实数据表（刷新时平滑淡入 + 顶部细进度条） -->
        <div v-else key="tbl-real" class="ml-table-wrap" :class="{ 'is-refreshing': loading || training }">
          <div v-if="loading || training" class="sk-progress-bar"></div>
          <table class="ml-table">
            <thead>
              <tr>
                <th>风险等级</th>
                <th>检验项目</th>
                <th>机台 / 工位</th>
                <th>产品型号</th>
                <th>最近实测最低值</th>
                <th>下卡预测 / 保守下界</th>
                <th>规格下限 (LSL)</th>
                <th>过程趋势</th>
                <th>预警原因</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in filteredAlerts" :key="r.check_item + ':' + r.equip_id">
                <td>
                  <span class="rk-badge" :class="r.risk_level">{{ r.risk_level_label }} · {{ r.risk_score }}</span>
                </td>
                <td><code>{{ r.check_item }}</code></td>
                <td><strong>{{ r.equip_id }}</strong></td>
                <td class="mono-sm" :title="r.part_model">{{ r.part_model.length > 22 ? r.part_model.slice(0, 22) + '…' : r.part_model }}</td>
                <td>{{ r.latest_f_min }} g</td>
                <td
                  :title="r.model_used && r.pred_next_fmin_p15 != null ? `预期值 ${r.pred_next_fmin_p50}g；保守下界 ${r.pred_next_fmin_p15}g（安全裕量 ${r.pred_p15_margin_pct}%）` : '该检验项尚未训练预测模型，仅展示过程漂移'"
                >
                  <template v-if="r.model_used && r.pred_next_fmin_p50 != null && r.pred_next_fmin_p15 != null">
                    <span>{{ r.pred_next_fmin_p50 }} g</span>
                    <div class="p15-val" :class="{ tight: r.pred_p15_margin_pct != null && r.pred_p15_margin_pct < 12 }">
                      下界 {{ r.pred_next_fmin_p15 }} g
                    </div>
                  </template>
                  <template v-else>
                    <span class="muted-sm">未建模</span>
                    <div class="p15-val">仅漂移监控</div>
                  </template>
                </td>
                <td>≥ {{ r.spec_low }} g</td>
                <td>
                  <div class="trend-list">
                    <span
                      v-for="t in trendTags(r)"
                      :key="t.text"
                      class="tr-tag"
                      :class="t.cls"
                      :title="t.title"
                    >{{ t.text }}</span>
                  </div>
                </td>
                <td class="sig-cell">
                  <div>{{ (r.signals || []).slice(0, 2).join('；') }}</div>
                  <span
                    v-if="r.latest_feedback"
                    class="fb-chip"
                    :class="r.latest_feedback.verdict"
                    :title="r.latest_feedback.note || r.latest_feedback.verdict_label"
                  >
                    {{ r.latest_feedback.verdict_label }}<template v-if="r.latest_feedback.note"> · {{ r.latest_feedback.note.slice(0, 18) }}</template>
                  </span>
                </td>
                <td>
                  <div class="row-ops">
                    <button type="button" class="ai-link" @click="askAiToInvestigate(r)">AI 排查</button>
                    <button
                      type="button"
                      class="fb-link"
                      :disabled="isSnapshotDegraded"
                      :title="isSnapshotDegraded ? '非新鲜快照仅支持查看历史，暂不支持写入现场核查' : '记录现场核查结论'"
                      @click="openFeedback(r)"
                    >现场核查</button>
                    <button
                      v-if="r.latest_feedback?.verdict === 'confirmed'"
                      type="button"
                      class="d8-link"
                      @click="askAiFor8D(r)"
                    >生成 8D 初稿</button>
                  </div>
                </td>
              </tr>
              <tr v-if="!filteredAlerts.length">
                <td colspan="10" class="empty-td">当前筛选条件下暂无预警机台</td>
              </tr>
            </tbody>
          </table>
        </div>
      </Transition>
      <p class="ml-disclaimer">
        口径说明：当前预测基于真实 MOM 抽检记录、料号封装/线径规格及机台近期过程趋势计算；现场尚未接入机台实时工艺参数数采，输出结果用于辅助提前识别过程退化与安全裕量收紧风险，不替代现场工艺调机与复检判定。
      </p>
    </section>

    <!-- 2. 分检验项预测模型验证评估（未来时间留出样本检验） -->
    <Transition name="ml-fade" mode="out-in">
      <section v-if="loading && !modelCards.length" key="cards-skeleton" class="ml-sec" aria-label="正在加载模型验证卡片">
        <div class="sec-head">
          <h2>预测模型可靠度验证（历史回测 · 未来样本盲测）</h2>
          <span class="sk-inline" style="width: 240px"></span>
        </div>
        <div class="model-grid">
          <article v-for="idx in 3" :key="idx" class="model-card sk-card">
            <div class="mc-top">
              <div style="flex: 1">
                <span class="sk-bar" style="width: 140px; height: 16px"></span>
                <span class="sk-bar" style="width: 190px; height: 11px; margin-top: 8px"></span>
              </div>
              <span class="sk-bar sk-pill" style="width: 110px; height: 22px"></span>
            </div>
            <div class="mc-kpis">
              <div v-for="k in 3" :key="k">
                <span class="sk-bar" style="width: 64px; height: 20px"></span>
                <span class="sk-bar" style="width: 90%; height: 10px; margin-top: 8px"></span>
              </div>
            </div>
            <div class="mc-feats">
              <span class="sk-bar" style="width: 110px; height: 11px; margin-bottom: 10px"></span>
              <div v-for="b in 4" :key="b" class="sk-feat-row">
                <span class="sk-bar" style="width: 92px; height: 11px"></span>
                <span class="sk-bar" :style="{ width: (85 - b * 14) + '%', height: '7px' }"></span>
              </div>
            </div>
            <span class="sk-bar" style="width: 100%; height: 34px; border-radius: 8px"></span>
          </article>
        </div>
      </section>

      <section v-else-if="modelCards.length" key="cards-real" class="ml-sec">
        <div class="sec-head">
          <h2>预测模型可靠度验证（历史回测 · 未来样本盲测）</h2>
          <span class="sec-meta" v-if="summary">
            有效抽检 {{ summary.valid_record_count }} 卡 · 数据周期 {{ fmtTime(summary.time_start) }} 至 {{ fmtTime(summary.time_end) }} · 更新于 {{ fmtTime(summary.trained_at) }}
          </span>
        </div>
        <div class="caliber-callout">
          <strong>指标口径说明：</strong>「低裕量」定义为单卡最弱点相对规格下限（LSL）的裕量处于历史最低 20%，属于提前预警信号，<strong>不等于已发生的真实不良（NG/Fail）</strong>；评估同时展示精确率（报出低裕量里真正偏紧的比例）与召回率（真正低裕量被提前捕获的比例）。
        </div>
        <div class="model-grid">
        <article v-for="card in modelCards" :key="card.check_item" class="model-card">
          <div class="mc-top">
            <div>
              <h3>{{ card.label }}</h3>
              <span class="mc-sub">回测样本 {{ card.n_total }} 卡（历史训练 {{ card.n_train }} / 未来盲测 {{ card.n_test_future }}）</span>
            </div>
            <span class="mc-pill" :class="cardStatusBadge(card).cls">
              {{ cardStatusBadge(card).text }}
            </span>
          </div>

          <div class="mc-kpis mc-kpis-4">
            <div>
              <strong>{{ fmtPct(card.metrics?.low_margin_precision_pct) }}</strong>
              <span>低裕量精确率（预警命中率）</span>
            </div>
            <div>
              <strong>{{ fmtPct(card.metrics?.low_margin_recall_pct) }}</strong>
              <span>低裕量召回率（风险捕获率）</span>
            </div>
            <div>
              <strong>{{ card.metrics?.fmin_mape_pct != null ? '±' + card.metrics.fmin_mape_pct + '%' : '—' }}</strong>
              <span>下卡力值误差（{{ fmtPct(card.metrics?.fmin_within_15_pct) }} 在 ±15% 内）</span>
            </div>
            <div>
              <strong>{{ card.metrics?.p15_coverage != null ? ((card.metrics.p15_coverage || 0) * 100).toFixed(1) + '%' : '—' }}</strong>
              <span>保守下界兜底率（目标 ~85%）</span>
            </div>
          </div>
          <p class="mc-caliber">
            低裕量门槛：相对规格下限裕量 ≤ {{ card.metrics?.low_margin_threshold_pct ?? '—' }}%（早期裕量收紧预警，非真实不良率）
          </p>

          <div v-if="card.feature_importances?.length" class="mc-feats">
            <div class="mc-feat-title">主要影响因素权重</div>
            <div v-for="fi in card.feature_importances.slice(0, 4)" :key="fi.feature" class="feat-row">
              <span class="feat-name">{{ fi.label }}</span>
              <div class="feat-bar-bg">
                <div class="feat-bar" :style="{ width: Math.max(8, (fi.importance / maxImp(card.feature_importances)) * 100) + '%' }"></div>
              </div>
              <span class="feat-val">{{ factorSharePct(fi, card.feature_importances) }}%</span>
            </div>
          </div>

          <p class="mc-verdict">{{ card.verdict }}</p>

          <details class="mc-tech">
            <summary>查看算法技术指标（总体准确率 / AUC / R² / MAE）</summary>
            <div class="tech-grid">
              <span>低裕量总体准确率：<b>{{ fmtPct(card.metrics?.low_margin_accuracy_pct) }}</b></span>
              <span>排序区分度 AUC：<b>{{ card.metrics?.low_margin_auc ?? '—' }}</b></span>
              <span>Top20% 风险捕获率：<b>{{ fmtPct(card.metrics?.top20_hit_rate_pct) }}</b></span>
              <span>最弱点拟合 R²：<b>{{ card.metrics?.fmin_r2 }}</b>（基线 {{ card.metrics?.baseline_fmin_r2 }}）</span>
              <span>最弱点 MAE：<b>{{ card.metrics?.fmin_mae }}</b>（增益 {{ card.metrics?.fmin_mae_gain_pct >= 0 ? '+' : '' }}{{ card.metrics?.fmin_mae_gain_pct }}%）</span>
            </div>
          </details>
        </article>
      </div>
    </section>

    <section v-else-if="!loading" key="cards-empty" class="ml-empty">
      尚未训练过程预测模型，请点击右上角「拉取最新 MOM 重训」。
    </section>
    </Transition>
    </template>

    <!-- 3. 现场核查回流弹窗（真异常 / 误报 / 已处置 -> 同步团队长期记忆） -->
    <div v-if="fbModalRow" class="fb-mask" @click.self="!fbSaving && (fbModalRow = null)">
      <div class="fb-dlg" role="dialog" aria-modal="true">
        <header class="fb-head">
          <div>
            <h3>现场核查反馈 · {{ fbModalRow.equip_id }}</h3>
            <p>{{ fbModalRow.check_item_label }} · 型号 {{ fbModalRow.part_model }} · 风险分 {{ fbModalRow.risk_score }}</p>
          </div>
          <button type="button" class="icon-btn" :disabled="fbSaving" @click="fbModalRow = null">×</button>
        </header>
        <div class="fb-body">
          <div class="fb-field">
            <span>核查结论</span>
            <div class="seg">
              <button type="button" :class="{ on: fbVerdict === 'confirmed' }" @click="fbVerdict = 'confirmed'">确认真异常</button>
              <button type="button" :class="{ on: fbVerdict === 'false_positive' }" @click="fbVerdict = 'false_positive'">标为误报</button>
              <button type="button" :class="{ on: fbVerdict === 'resolved' }" @click="fbVerdict = 'resolved'">已处置解决</button>
            </div>
          </div>
          <label class="fb-field">
            <span>现场说明（如：刚换新瓷嘴磨合期 / 已调整超声功率）</span>
            <textarea v-model="fbNote" rows="3" maxlength="500" placeholder="填写现场点检现象或处置动作，方便 AI 后续参考"></textarea>
          </label>
          <label class="fb-check">
            <input type="checkbox" v-model="fbSyncMemory" />
            <span>同步写入团队长期记忆（48 小时内标为误报/已处置的机台将自动降噪，不再重复触发 ML 雷达巡检）</span>
          </label>
        </div>
        <footer class="fb-foot">
          <button type="button" class="btn ghost" :disabled="fbSaving" @click="fbModalRow = null">取消</button>
          <button type="button" class="btn primary" :disabled="fbSaving" @click="onSubmitFeedback">
            {{ fbSaving ? '提交中…' : '提交核查结论' }}
          </button>
        </footer>
      </div>
    </div>

    <!-- 4. 自动滚动重训计划与历次精度历史弹窗 -->
    <div v-if="retrainModalOpen" class="fb-mask" @click.self="!retrainSaving && (retrainModalOpen = false)">
      <div class="fb-dlg fb-dlg-wide" role="dialog" aria-modal="true">
        <header class="fb-head">
          <div>
            <h3>模型自动滚动重训与精度历史（MLOps）</h3>
            <p>随产线新料号与工艺切换定期重训三项模型，防止模型随时间老化</p>
          </div>
          <button type="button" class="icon-btn" :disabled="retrainSaving" @click="retrainModalOpen = false">×</button>
        </header>
        <div class="fb-body">
          <div class="rt-form">
            <div class="fb-field">
              <span>定时自动滚动重训</span>
              <div class="seg">
                <button type="button" :disabled="!canTrain" :class="{ on: !retrainForm.enabled }" @click="retrainForm.enabled = false">关闭</button>
                <button type="button" :disabled="!canTrain" :class="{ on: retrainForm.enabled }" @click="retrainForm.enabled = true">开启自动重训</button>
              </div>
            </div>
            <div v-if="retrainForm.enabled" class="rt-grid">
              <div class="fb-field">
                <span>重训周期</span>
                <div class="seg">
                  <button type="button" :disabled="!canTrain" :class="{ on: retrainForm.frequency === 'weekly' }" @click="retrainForm.frequency = 'weekly'">每周</button>
                  <button type="button" :disabled="!canTrain" :class="{ on: retrainForm.frequency === 'daily' }" @click="retrainForm.frequency = 'daily'">每天</button>
                </div>
              </div>
              <label v-if="retrainForm.frequency === 'weekly'" class="fb-field">
                <span>执行星期</span>
                <select v-model="retrainForm.weekday" :disabled="!canTrain" class="rt-input">
                  <option v-for="w in WEEKDAY_OPTS" :key="w.id" :value="w.id">{{ w.label }}</option>
                </select>
              </label>
              <label class="fb-field">
                <span>执行时间（北京时间）</span>
                <input type="time" v-model="retrainForm.run_time" :disabled="!canTrain" class="rt-input" />
              </label>
              <label class="fb-field">
                <span>拉取历史页数（10–80）</span>
                <input type="number" min="10" max="80" step="5" v-model.number="retrainForm.pages_per_process" :disabled="!canTrain" class="rt-input" />
              </label>
            </div>
            <p v-if="retrainCfg?.next_run_time_shanghai && retrainForm.enabled" class="rt-hint">
              下次计划重训：{{ retrainCfg.next_run_time_shanghai.slice(0, 16).replace('T', ' ') }}
            </p>
          </div>

          <div class="rt-history">
            <div class="mc-feat-title">历次训练精度演变（最近 {{ trainingRuns.length }} 次）</div>
            <div class="rt-table-wrap">
              <table class="rt-table">
                <thead>
                  <tr>
                    <th>训练时间</th>
                    <th>方式</th>
                    <th>有效样本</th>
                    <th>WP100g 准确率 / 误差</th>
                    <th>BS250G 误差</th>
                    <th>BS5KG 排序 AUC</th>
                    <th>状态</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="run in trainingRuns" :key="run.id">
                    <td>{{ fmtTime(run.created_at) }}</td>
                    <td>{{ run.trigger_label }}</td>
                    <td>{{ run.valid_record_count }} 卡</td>
                    <td>
                      <template v-if="run.metrics?.WP100g">
                        {{ run.metrics.WP100g.low_margin_accuracy_pct ?? '—' }}% / ±{{ run.metrics.WP100g.fmin_mape_pct ?? '—' }}%
                      </template>
                      <template v-else>—</template>
                    </td>
                    <td>
                      <template v-if="run.metrics?.BS250G">±{{ run.metrics.BS250G.fmin_mape_pct ?? '—' }}%</template>
                      <template v-else>—</template>
                    </td>
                    <td>
                      <template v-if="run.metrics?.BS5KG">{{ run.metrics.BS5KG.low_margin_auc ?? '—' }}</template>
                      <template v-else>—</template>
                    </td>
                    <td>
                      <span class="rt-st" :class="run.status === 'succeeded' ? 'ok' : 'err'">
                        {{ run.status === 'succeeded' ? '成功' : '失败' }}
                      </span>
                    </td>
                  </tr>
                  <tr v-if="!trainingRuns.length">
                    <td colspan="7" class="empty-td" style="padding: 16px">暂无训练历史，点击页面右上角「拉取最新 MOM 重训」后将自动记录。</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>
        <footer class="fb-foot">
          <button type="button" class="btn ghost" :disabled="retrainSaving" @click="retrainModalOpen = false">关闭</button>
          <button v-if="canTrain" type="button" class="btn primary" :disabled="retrainSaving" @click="onSaveRetrainSchedule">
            {{ retrainSaving ? '保存中…' : '保存重训计划' }}
          </button>
        </footer>
      </div>
    </div>
  </div>
</template>

<style scoped>
.ml-page {
  max-width: 1280px;
  width: 100%;
  box-sizing: border-box;
  margin: 0 auto;
  padding: 20px 24px 56px;
  overflow-x: clip;
}
.ml-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 18px;
}
.ml-head h1 { margin: 0; font-size: 22px; color: var(--ink); }
.ml-head p { margin: 6px 0 0; font-size: 13px; color: var(--muted); max-width: 780px; line-height: 1.55; }
.ml-actions { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.seg-main { margin-right: 4px; }
.powder-bottom-grid { display: grid; grid-template-columns: 1.05fr 0.95fr; gap: 16px; }
.powder-card { background: #fff; border: 1px solid var(--border, var(--line)); border-radius: 12px; padding: 16px; min-width: 0; }
.rec-form { display: flex; gap: 8px; margin-bottom: 10px; flex-wrap: wrap; }
.rec-main-input { flex: 1 1 220px; min-width: 0; width: auto; }
.rec-bom-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; margin-bottom: 12px; }
.rec-bom-field { display: flex; flex-direction: column; gap: 4px; font-size: 11.5px; color: var(--muted); }
.rec-bom-input { height: 30px; padding: 0 9px; border: 1px solid var(--line); border-radius: 8px; font-size: 12.5px; background: #fff; color: var(--ink); width: 100%; box-sizing: border-box; }
.rec-status-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 8px; margin-bottom: 10px; }
.rec-meta-pill { font-size: 11.5px; padding: 2px 8px; border-radius: 999px; background: #eef2f6; color: #334155; font-weight: 600; }
.rec-meta-pill.warn { background: #fef5e7; color: #b45309; }
.rec-scope-txt { font-size: 11.5px; color: var(--muted); }
.rec-missing-box { background: #fff8eb; border: 1px solid #f5d08a; border-radius: 8px; padding: 10px 12px; margin-bottom: 10px; color: #7c4a03; font-size: 12.5px; }
.rec-missing-box strong { display: block; margin-bottom: 4px; font-size: 13px; }
.rec-missing-box p { margin: 0 0 6px; line-height: 1.5; }
.rec-missing-list { margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 3px; font-size: 12px; }
.rec-kpis { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin-bottom: 10px; }
.rec-kpis > div { background: #f8fafc; border: 1px solid var(--border, var(--line)); border-radius: 8px; padding: 8px 10px; min-width: 0; }
.rec-kpis span { display: block; font-size: 11px; color: var(--muted); }
.rec-kpis strong { display: block; font-size: 16px; color: var(--ink); margin-top: 2px; word-break: break-word; }
.rec-kpi-sub { display: block; font-size: 11px; color: var(--muted); margin-top: 3px; line-height: 1.35; }
.rec-offline-err { margin: 0 0 8px; padding: 7px 10px; border-radius: 8px; background: #f6f8fb; border: 1px solid var(--line); font-size: 11.8px; color: var(--ink); line-height: 1.45; }
.sim-card { background: #f8fafc; border: 1px solid var(--border, var(--line)); border-radius: 8px; padding: 10px 12px; margin-bottom: 8px; }
.sim-head { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 4px 8px; font-size: 12px; color: var(--ink); }
.sim-head span { color: var(--muted); }
.sim-pt { font-size: 11.5px; color: var(--muted); margin: 3px 0 6px; word-break: break-all; }
.sim-tags { display: flex; flex-wrap: wrap; gap: 5px; margin-bottom: 6px; }
.sim-reason { font-size: 11px; background: #e8f5ee; color: #1b7f4d; padding: 1px 7px; border-radius: 999px; }
.sim-mismatch { font-size: 11px; background: #fdecec; color: #c0392b; padding: 1px 7px; border-radius: 999px; }
.sim-items { display: flex; flex-wrap: wrap; gap: 6px; }
.sim-chip { font-size: 11.5px; background: #fff; border: 1px solid #e2e8f0; border-radius: 6px; padding: 2px 7px; color: #334155; }
.rec-note { margin: 6px 0 0; font-size: 11.8px; color: var(--muted); line-height: 1.5; }
.txt-bad { color: #c0392b; font-weight: 700; }
.txt-warn { color: #b45309; font-weight: 600; }
.muted-sm { color: var(--muted); }
.sec-title-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.sec-meta-stack { display: flex; flex-direction: column; gap: 2px; margin-top: 3px; }
.time-meta { font-size: 11.8px; }
.status-pill { display: inline-block; padding: 2px 9px; border-radius: 999px; font-size: 11.5px; font-weight: 600; white-space: nowrap; }
.status-pill.st-fresh { background: #e8f5ee; color: #1b7f4d; }
.status-pill.st-warn { background: #fef5e7; color: #b45309; }
.status-pill.st-bad { background: #fdecec; color: #c0392b; }
.ml-banner.warn-banner { background: #fef5e7; color: #9a5b07; border: 1px solid #f5d08a; }
.caliber-callout { background: #f6f8fb; border: 1px solid var(--line); border-left: 3px solid var(--brand, #163a5f); border-radius: 8px; padding: 9px 12px; font-size: 12.2px; color: var(--ink); line-height: 1.55; margin-bottom: 12px; }
.mc-pill.warn { background: #fdecec; color: #c0392b; }
.mc-caliber { margin: 0; font-size: 11.5px; color: var(--muted); line-height: 1.45; }
.ml-banner { padding: 10px 14px; border-radius: 8px; font-size: 13px; margin: 0 0 14px; }
.ml-banner.ok { background: #e8f5ee; color: #1b7f4d; }
.ml-banner.err { background: #fdecec; color: #c0392b; }
.ml-sec { margin-bottom: 24px; }
.sec-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
}
.sec-head h2 { margin: 0; font-size: 16px; color: var(--ink); }
.sec-meta { font-size: 12.5px; color: var(--muted); }
.model-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(340px, 1fr));
  gap: 14px;
}
.model-card {
  background: #fff;
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.mc-top { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; }
.mc-top h3 { margin: 0; font-size: 15px; color: var(--ink); }
.mc-sub { font-size: 12px; color: var(--muted); }
.mc-pill {
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}
.mc-pill.good { background: #e8f5ee; color: #1b7f4d; }
.mc-pill.mid { background: #fef5e7; color: #b9770e; }
.mc-kpis {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
  padding: 10px 0;
  border-top: 1px solid var(--line);
  border-bottom: 1px solid var(--line);
}
.mc-kpis strong { display: block; font-size: 18px; color: var(--ink); font-variant-numeric: tabular-nums; }
.mc-kpis span { display: block; font-size: 11px; color: var(--muted); margin-top: 2px; }
.mc-feat-title { font-size: 12px; color: var(--muted); margin-bottom: 6px; font-weight: 600; }
.feat-row { display: grid; grid-template-columns: 130px 1fr 48px; align-items: center; gap: 8px; margin-bottom: 5px; font-size: 12px; }
.feat-name { color: var(--ink); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.feat-bar-bg { height: 6px; background: var(--soft, #eef2f6); border-radius: 999px; overflow: hidden; }
.feat-bar { height: 100%; background: var(--brand, #163a5f); border-radius: 999px; }
.feat-val { text-align: right; color: var(--muted); font-variant-numeric: tabular-nums; }
.mc-verdict { margin: 0; font-size: 12.5px; color: var(--muted); background: var(--soft, #f6f8fb); padding: 8px 10px; border-radius: 8px; line-height: 1.5; }
.ml-filters { display: flex; flex-wrap: wrap; gap: 8px; }
.ml-table-wrap {
  background: #fff;
  border: 1px solid var(--line);
  border-radius: 12px;
  overflow-x: auto;
}
.ml-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.ml-table th, .ml-table td { padding: 10px 10px; border-bottom: 1px solid var(--line); text-align: left; }
.ml-table th { color: var(--muted); font-weight: 600; white-space: nowrap; background: #fbfcfd; }
.rk-badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; white-space: nowrap; }
.rk-badge.high { background: #fdecec; color: #c0392b; }
.rk-badge.medium { background: #fef5e7; color: #b9770e; }
.rk-badge.low { background: #e8f5ee; color: #1b7f4d; }
.p15-val { font-size: 12px; color: var(--muted); }
.p15-val.tight { color: #c0392b; font-weight: 600; }
.mono-sm { font-size: 12px; color: var(--muted); max-width: 180px; }
.muted-sm { font-size: 12px; color: var(--muted); }
.sig-cell { font-size: 12.5px; color: var(--ink); max-width: 280px; }
.ai-link { border: 0; background: none; color: var(--brand, #163a5f); cursor: pointer; font-size: 12.5px; font-weight: 600; white-space: nowrap; padding: 0; }
.ai-link:hover { text-decoration: underline; }
.fb-link { border: 0; background: none; color: var(--muted); cursor: pointer; font-size: 12px; white-space: nowrap; padding: 0; }
.fb-link:hover:not(:disabled) { color: var(--ink); text-decoration: underline; }
.fb-link:disabled { opacity: 0.45; cursor: not-allowed; }
.row-ops { display: flex; flex-direction: column; align-items: flex-start; gap: 4px; }
.equip-search { height: 30px; padding: 0 10px; border: 1px solid var(--line); border-radius: 8px; font-size: 12.5px; width: 156px; background: #fff; color: var(--ink); }
.fb-chip { display: inline-block; margin-top: 4px; padding: 1px 7px; border-radius: 999px; font-size: 11px; font-weight: 600; }
.fb-chip.confirmed { background: #fdecec; color: #c0392b; }
.fb-chip.false_positive { background: #eef2f6; color: #5b6778; }
.fb-chip.resolved { background: #e8f5ee; color: #1b7f4d; }
.fb-mask { position: fixed; inset: 0; background: rgba(15, 23, 42, 0.42); display: flex; align-items: center; justify-content: center; z-index: 60; padding: 16px; }
.fb-dlg { background: #fff; border-radius: 14px; width: 100%; max-width: 480px; border: 1px solid var(--line); box-shadow: 0 20px 50px rgba(15, 23, 42, 0.2); overflow: hidden; }
.fb-head { display: flex; justify-content: space-between; align-items: flex-start; padding: 16px 18px 12px; border-bottom: 1px solid var(--line); }
.fb-head h3 { margin: 0; font-size: 15px; color: var(--ink); }
.fb-head p { margin: 4px 0 0; font-size: 12px; color: var(--muted); }
.fb-body { padding: 16px 18px; display: flex; flex-direction: column; gap: 14px; }
.fb-field { display: flex; flex-direction: column; gap: 6px; font-size: 12.5px; color: var(--ink); }
.fb-field textarea { width: 100%; border: 1px solid var(--line); border-radius: 8px; padding: 8px 10px; font-size: 13px; resize: vertical; font-family: inherit; box-sizing: border-box; }
.fb-check { display: flex; align-items: flex-start; gap: 8px; font-size: 12px; color: var(--muted); line-height: 1.5; cursor: pointer; }
.fb-foot { display: flex; justify-content: flex-end; gap: 8px; padding: 12px 18px 16px; border-top: 1px solid var(--line); }
.trend-list { display: flex; flex-wrap: wrap; gap: 4px; max-width: 150px; }
.tr-tag { display: inline-block; padding: 2px 7px; border-radius: 6px; font-size: 11.5px; font-weight: 600; white-space: nowrap; }
.tr-tag.bad { background: #fdecec; color: #c0392b; }
.tr-tag.warn { background: #fef5e7; color: #b9770e; }
.tr-tag.ok { background: #e8f5ee; color: #1b7f4d; }
.mc-tech { border-top: 1px dashed var(--line); padding-top: 8px; font-size: 12px; color: var(--muted); }
.mc-tech summary { cursor: pointer; user-select: none; font-weight: 500; }
.mc-tech summary:hover { color: var(--ink); }
.tech-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 6px 10px; margin-top: 8px; font-size: 11.5px; line-height: 1.5; }
.tech-grid b { color: var(--ink); font-weight: 600; }
.empty-td { text-align: center; padding: 28px; color: var(--muted); }
.ml-empty { background: #fff; border: 1px dashed var(--line); border-radius: 12px; padding: 28px; text-align: center; color: var(--muted); margin-bottom: 20px; }
.ml-disclaimer { margin: 10px 0 0; font-size: 12px; color: var(--muted); line-height: 1.6; }

/* 骨架屏与平滑过渡动画 */
.ml-table-wrap { position: relative; transition: opacity 0.2s ease; }
.ml-table-wrap.is-refreshing { opacity: 0.68; pointer-events: none; }
.sk-wrap { overflow: hidden; }
.sk-progress-bar {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 3px;
  background: #e6eef7;
  overflow: hidden;
  z-index: 2;
}
.sk-progress-bar::after {
  content: '';
  position: absolute;
  inset: 0;
  width: 38%;
  background: linear-gradient(90deg, transparent, var(--brand, #163a5f), transparent);
  animation: ml-slide 1.2s ease-in-out infinite;
}
.sk-table { padding: 10px 14px 14px; display: flex; flex-direction: column; gap: 12px; }
.sk-thead, .sk-tr {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 6px 0;
}
.sk-thead { border-bottom: 1px solid var(--line); padding-bottom: 10px; }
.sk-tr { border-bottom: 1px solid #f1f4f8; padding: 9px 0; }
.sk-tr:last-child { border-bottom: none; }
.sk-bar {
  display: block;
  height: 13px;
  border-radius: 6px;
  background: linear-gradient(90deg, #eef2f7 25%, #f7f9fc 50%, #eef2f7 75%);
  background-size: 200% 100%;
  animation: ml-shimmer 1.4s ease-in-out infinite;
}
.sk-th { height: 11px; opacity: 0.7; }
.sk-pill { border-radius: 999px; height: 22px; }
.sk-inline {
  display: inline-block;
  width: 200px;
  height: 12px;
  border-radius: 6px;
  vertical-align: middle;
  background: linear-gradient(90deg, #eef2f7 25%, #f7f9fc 50%, #eef2f7 75%);
  background-size: 200% 100%;
  animation: ml-shimmer 1.4s ease-in-out infinite;
}
.sk-feat-row { display: flex; align-items: center; gap: 10px; margin-bottom: 8px; }
.ml-banner.is-pulsing { animation: ml-pulse 1.6s ease-in-out infinite; }
.ml-fade-enter-active, .ml-fade-leave-active {
  transition: opacity 0.22s ease, transform 0.22s ease;
}
.ml-fade-enter-from { opacity: 0; transform: translateY(5px); }
.ml-fade-leave-to { opacity: 0; transform: translateY(-3px); }
@keyframes ml-shimmer {
  0% { background-position: 200% 0; }
  100% { background-position: -200% 0; }
}
@keyframes ml-slide {
  0% { transform: translateX(-110%); }
  100% { transform: translateX(310%); }
}
@keyframes ml-pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.72; }
}

/* ROI 成效概览条、8D 快捷入口与自动重训弹窗 */
.ml-banner { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; }
.banner-8d-btn {
  border: 1px solid #1b7f4d;
  background: #fff;
  color: #1b7f4d;
  border-radius: 999px;
  padding: 4px 12px;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.banner-8d-btn:hover { background: #1b7f4d; color: #fff; }
.roi-sec { margin-bottom: 20px; }
.roi-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
.roi-title { font-size: 13px; font-weight: 600; color: var(--muted); }
.seg-sm button { padding: 3px 9px; font-size: 11.5px; }
.roi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 10px;
}
.roi-card {
  background: #fff;
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.roi-card-act { cursor: pointer; transition: border-color 0.15s ease, box-shadow 0.15s ease; }
.roi-card-act:hover { border-color: var(--brand, #163a5f); box-shadow: 0 2px 8px rgba(22, 58, 95, 0.08); }
.roi-l { font-size: 12px; color: var(--muted); }
.roi-v { font-size: 20px; font-weight: 700; color: var(--ink); font-variant-numeric: tabular-nums; }
.roi-v.good { color: #1b7f4d; }
.roi-sub { font-size: 11.5px; color: var(--muted); }
.d8-link {
  border: 0;
  background: none;
  color: #c0392b;
  cursor: pointer;
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
  padding: 0;
}
.d8-link:hover { text-decoration: underline; }
.fb-dlg-wide { max-width: 720px; }
.rt-form { display: flex; flex-direction: column; gap: 12px; padding-bottom: 12px; border-bottom: 1px solid var(--line); }
.rt-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; }
.rt-input { height: 32px; padding: 0 8px; border: 1px solid var(--line); border-radius: 8px; font-size: 13px; background: #fff; color: var(--ink); }
.rt-hint { margin: 0; font-size: 12px; color: #1b7f4d; }
.rt-table-wrap { overflow-x: auto; border: 1px solid var(--line); border-radius: 8px; }
.rt-table { width: 100%; border-collapse: collapse; font-size: 12px; font-variant-numeric: tabular-nums; }
.rt-table th, .rt-table td { padding: 7px 9px; border-bottom: 1px solid var(--line); text-align: left; white-space: nowrap; }
.rt-table th { background: #f8fafc; color: var(--muted); font-weight: 600; }
.rt-table tbody tr:last-child td { border-bottom: none; }
.rt-st { display: inline-block; padding: 1px 7px; border-radius: 999px; font-size: 11px; font-weight: 600; }
.rt-st.ok { background: #e8f5ee; color: #1b7f4d; }
.rt-st.err { background: #fdecec; color: #c0392b; }

.mc-kpis.mc-kpis-4 {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 12px;
}

/* 响应式规则置于样式表末尾，避免被后续基础规则覆盖 */
@media (max-width: 980px) {
  .powder-bottom-grid {
    grid-template-columns: 1fr;
  }
  .rec-kpis {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 640px) {
  .ml-page {
    padding: 14px 12px 44px;
  }
  .ml-head h1 {
    font-size: 19px;
  }
  .ml-actions {
    width: 100%;
  }
  .ml-actions .seg-main {
    margin-right: 0;
    width: 100%;
    display: grid;
    grid-template-columns: 1fr 1fr;
  }
  .ml-actions .seg-main button {
    padding: 6px 8px;
    text-align: center;
    white-space: nowrap;
  }
  .ml-filters {
    width: 100%;
  }
  .ml-filters .seg {
    flex-wrap: wrap;
    max-width: 100%;
    border-radius: 10px;
  }
  .equip-search {
    width: 100%;
    box-sizing: border-box;
  }
  .roi-grid {
    grid-template-columns: 1fr;
  }
  .model-grid {
    grid-template-columns: 1fr;
  }
  .model-card {
    min-width: 0;
  }
  .feat-row {
    grid-template-columns: 104px 1fr 38px;
  }
  .powder-card {
    padding: 12px;
  }
  .rec-form {
    flex-direction: column;
    align-items: stretch;
  }
  .rec-main-input {
    width: 100%;
    flex: none;
  }
  .rec-bom-grid {
    grid-template-columns: 1fr;
  }
  .rec-kpis {
    grid-template-columns: 1fr;
  }
}
</style>
