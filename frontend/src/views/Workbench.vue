<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { getMLForecast, getMLStatus, submitMLFeedback, trainMLModels } from '../api/client'
import { hasPerm } from '../stores/auth'
import { setInvestigationContext } from '../stores/session'

const router = useRouter()

const loading = ref(false)
const training = ref(false)
const error = ref('')
const feedback = ref('')

const trained = ref(false)
const summary = ref<any>(null)
const forecast = ref<any>(null)

const itemFilter = ref<string>('all')
const levelFilter = ref<string>('all')
const equipFilter = ref<string>('')

// 现场核查回流弹窗状态
const fbModalRow = ref<any | null>(null)
const fbVerdict = ref<'confirmed' | 'false_positive' | 'resolved'>('confirmed')
const fbNote = ref('')
const fbSyncMemory = ref(true)
const fbSaving = ref(false)

const canTrain = computed(() => hasPerm('schedule:write'))

const modelCards = computed(() => {
  const models = summary.value?.models || {}
  return ['WP100g', 'BS250G', 'BS5KG'].map((k) => models[k]).filter(Boolean)
})

const filteredAlerts = computed(() => {
  const rows: any[] = forecast.value?.records || []
  const q = equipFilter.value.trim().toLowerCase()
  return rows.filter((r) => {
    if (itemFilter.value !== 'all' && r.check_item !== itemFilter.value) return false
    if (levelFilter.value !== 'all' && r.risk_level !== levelFilter.value) return false
    if (q && !String(r.equip_id || '').toLowerCase().includes(q) && !String(r.part_model || '').toLowerCase().includes(q)) return false
    return true
  })
})

function fmtTime(iso?: string) {
  if (!iso) return '—'
  const d = new Date(iso.endsWith('Z') ? iso : iso + 'Z')
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString('zh-CN', { hour12: false, timeZone: 'Asia/Shanghai', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

async function loadAll() {
  loading.value = true
  error.value = ''
  try {
    const [st, fc] = await Promise.all([
      getMLStatus(),
      getMLForecast({ top_k: 60 }),
    ])
    if (st.ok) {
      trained.value = !!st.data?.trained
      summary.value = st.data?.summary || null
    }
    if (fc.ok) {
      forecast.value = fc.data || null
      if (!summary.value && fc.data?.summary) summary.value = fc.data.summary
    }
  } catch (e: any) {
    error.value = e?.response?.data?.message || e?.message || '无法加载机器学习预测状态'
  } finally {
    loading.value = false
  }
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
  const sigText = (row.signals || []).join('；')
  const fbTxt = row.latest_feedback ? `；近期现场核查：${row.latest_feedback.verdict_label}${row.latest_feedback.note ? `（${row.latest_feedback.note}）` : ''}` : ''
  const prompt = `请对机台 ${row.equip_id}（${row.check_item_label}，型号 ${row.part_model}）做单机专项排查：当前风险分 ${row.risk_score}（${row.risk_level_label}），最近实测最低值 ${row.latest_f_min}g，下卡预测 ${row.pred_next_fmin_p50}g / 保守下界 ${row.pred_next_fmin_p15}g（规格下限 LSL ≥ ${row.spec_low}g），预警原因：${sigText}${fbTxt}。请定点核查该机台的预测与过程漂移、对比同型号其他机台表现，并结合知识库对应工序 SOP 给出具体现场排查步骤。`
  setInvestigationContext({ prompt, riskTitle: `${row.equip_id} ${row.check_item} 漂移预警`, object: row.equip_id })
  router.push('/')
}

function openFeedback(row: any) {
  fbModalRow.value = row
  fbVerdict.value = (row.latest_feedback?.verdict as any) || 'confirmed'
  fbNote.value = row.latest_feedback?.note || ''
  fbSyncMemory.value = true
}

async function onSubmitFeedback() {
  if (!fbModalRow.value || fbSaving.value) return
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
      pred_fmin_p15: row.pred_next_fmin_p15,
      spec_low: row.spec_low,
      sync_memory: fbSyncMemory.value,
    })
    if (!res.ok) {
      error.value = res.message || '提交现场核查失败'
      return
    }
    feedback.value = res.message || '已记录现场核查结论'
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
        <h1>机台过程风险预测与漂移预警</h1>
        <p>
          基于真实 MOM 历史抽检记录，按检验项（WP100g / BS250G / BS5KG）预测下一卡最低力值与安全裕量，结合过程均值漂移与离散度变化，提前识别逼近规格下限（LSL）的异常机台。
        </p>
      </div>
      <div class="ml-actions">
        <button class="btn ghost" type="button" :disabled="loading" @click="loadAll">
          {{ loading ? '刷新中…' : '刷新数据' }}
        </button>
        <button v-if="canTrain" class="btn primary" type="button" :disabled="training" @click="onRetrain">
          {{ training ? '正在拉数并更新模型…' : '拉取最新 MOM 重训' }}
        </button>
      </div>
    </header>

    <p v-if="feedback" class="ml-banner ok">{{ feedback }}</p>
    <p v-if="error" class="ml-banner err">{{ error }}</p>

    <!-- 1. 实时机台过程风险预警榜（置顶：QE 进页面先看重点机台） -->
    <section class="ml-sec">
      <div class="sec-head">
        <div>
          <h2>实时机台风险预警榜</h2>
          <span class="sec-meta" v-if="forecast">
            当前监控 {{ forecast.total_machines }} 台次 · 待处理高风险 <strong>{{ forecast.active_high_risk_count ?? forecast.high_risk_count }}</strong>
            <template v-if="forecast.dismissed_recent_count">（近期已核查消警 {{ forecast.dismissed_recent_count }}）</template>
            · 过程漂移关注 <strong>{{ forecast.medium_risk_count }}</strong>
          </span>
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
            <button type="button" :class="{ on: levelFilter === 'high' }" @click="levelFilter = 'high'">高风险</button>
            <button type="button" :class="{ on: levelFilter === 'medium' }" @click="levelFilter = 'medium'">关注漂移</button>
          </div>
        </div>
      </div>

      <div class="ml-table-wrap">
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
              <td :title="`预期值 ${r.pred_next_fmin_p50}g；保守下界 ${r.pred_next_fmin_p15}g（安全裕量 ${r.pred_p15_margin_pct}%）`">
                <span>{{ r.pred_next_fmin_p50 }} g</span>
                <div class="p15-val" :class="{ tight: r.pred_p15_margin_pct < 12 }">
                  下界 {{ r.pred_next_fmin_p15 }} g
                </div>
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
                  <button type="button" class="fb-link" @click="openFeedback(r)">现场核查</button>
                </div>
              </td>
            </tr>
            <tr v-if="!filteredAlerts.length">
              <td colspan="10" class="empty-td">当前筛选条件下暂无预警机台</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="ml-disclaimer">
        口径说明：当前预测基于真实 MOM 抽检记录、料号封装/线径规格及机台近期过程趋势计算；现场尚未接入机台实时工艺参数数采，输出结果用于辅助提前识别过程退化与安全裕量收紧风险，不替代现场工艺调机与复检判定。
      </p>
    </section>

    <!-- 2. 分检验项预测模型验证评估（未来时间留出样本检验） -->
    <section v-if="modelCards.length" class="ml-sec">
      <div class="sec-head">
        <h2>预测模型可靠度验证（历史回测 · 未来样本盲测）</h2>
        <span class="sec-meta" v-if="summary">
          有效抽检 {{ summary.valid_record_count }} 卡 · 数据周期 {{ fmtTime(summary.time_start) }} 至 {{ fmtTime(summary.time_end) }} · 更新于 {{ fmtTime(summary.trained_at) }}
        </span>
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

          <div class="mc-kpis">
            <div>
              <strong>{{ card.metrics?.low_margin_accuracy_pct ?? '—' }}%</strong>
              <span>低裕量预警准确率（命中精确 {{ card.metrics?.low_margin_precision_pct ?? '—' }}%）</span>
            </div>
            <div>
              <strong>±{{ card.metrics?.fmin_mape_pct ?? '—' }}%</strong>
              <span>下卡力值预测误差（{{ card.metrics?.fmin_within_15_pct ?? '—' }}% 在 ±15% 内）</span>
            </div>
            <div>
              <strong>{{ ((card.metrics?.p15_coverage || 0) * 100).toFixed(1) }}%</strong>
              <span>保守下界兜底率（实测不破下界，目标 ~85%）</span>
            </div>
          </div>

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
            <summary>查看算法技术指标（AUC / R² / MAE）</summary>
            <div class="tech-grid">
              <span>排序区分度 AUC：<b>{{ card.metrics?.low_margin_auc ?? '—' }}</b></span>
              <span>Top20% 风险捕获率：<b>{{ card.metrics?.top20_hit_rate_pct ?? '—' }}%</b></span>
              <span>最弱点拟合 R²：<b>{{ card.metrics?.fmin_r2 }}</b>（基线 {{ card.metrics?.baseline_fmin_r2 }}）</span>
              <span>最弱点 MAE：<b>{{ card.metrics?.fmin_mae }}</b>（增益 {{ card.metrics?.fmin_mae_gain_pct >= 0 ? '+' : '' }}{{ card.metrics?.fmin_mae_gain_pct }}%）</span>
              <span>低裕量召回率：<b>{{ card.metrics?.low_margin_recall_pct ?? '—' }}%</b></span>
            </div>
          </details>
        </article>
      </div>
    </section>

    <section v-else-if="!loading" class="ml-empty">
      尚未训练过程预测模型，请点击右上角「拉取最新 MOM 重训」。
    </section>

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
  </div>
</template>

<style scoped>
.ml-page {
  max-width: 1280px;
  margin: 0 auto;
  padding: 20px 24px 56px;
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
.ml-actions { display: flex; gap: 8px; }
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
.fb-link:hover { color: var(--ink); text-decoration: underline; }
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
</style>
