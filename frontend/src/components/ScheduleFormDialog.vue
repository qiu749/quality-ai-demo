<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { QUICK_TASKS, createSchedule, previewSchedule, testScheduleWebhook, updateSchedule } from '../api/client'

const props = defineProps<{
  open: boolean
  task?: any | null
}>()
const emit = defineEmits<{
  (e: 'close'): void
  (e: 'saved', task: any): void
}>()

const WEEKDAYS = [
  { id: 'mon', label: '周一' },
  { id: 'tue', label: '周二' },
  { id: 'wed', label: '周三' },
  { id: 'thu', label: '周四' },
  { id: 'fri', label: '周五' },
  { id: 'sat', label: '周六' },
  { id: 'sun', label: '周日' },
]

const saving = ref(false)
let locked = false
const error = ref('')
const testingWebhook = ref(false)
const webhookFeedback = ref<{ ok: boolean; text: string } | null>(null)
const preview = ref<any>(null)
const form = reactive({
  name: '',
  scenario: 'led',
  instruction: '',
  window_spec: '24h',
  frequency: 'daily',
  run_time: '08:00',
  weekdays: ['mon'] as string[],
  interval_hours: 4,
  notify_policy: 'new_or_worsened',
  webhook_url: '',
  ml_radar_trigger: false,
  ml_min_risk_score: 55,
})

const isEdit = computed(() => !!props.task?.id)
const title = computed(() => (isEdit.value ? '编辑巡检任务' : '创建巡检任务'))

function resetFrom(task?: any) {
  error.value = ''
  saving.value = false
  webhookFeedback.value = null
  form.name = task?.name || ''
  form.scenario = task?.scenario || 'led'
  form.instruction = task?.instruction || ''
  form.window_spec = task?.window_spec && ['24h', '7d', '30d'].includes(task.window_spec) ? task.window_spec : '24h'
  form.frequency = task?.frequency === 'hourly' ? 'interval' : (task?.frequency || 'daily')
  form.run_time = task?.run_time || '08:00'
  form.weekdays = Array.isArray(task?.weekdays) ? [...task.weekdays] : (typeof task?.weekdays === 'string' && task.weekdays.startsWith('[') ? JSON.parse(task.weekdays) : ['mon'])
  form.interval_hours = task?.interval_hours || 4
  form.notify_policy = task?.notify_policy || 'new_or_worsened'
  form.webhook_url = task?.webhook_url || ''
  form.ml_radar_trigger = !!task?.ml_radar_trigger
  form.ml_min_risk_score = Number(task?.ml_min_risk_score || 55)
}

watch(
  () => [props.open, props.task],
  () => {
    if (props.open) {
      resetFrom(props.task)
      refreshPreview()
    }
  },
  { immediate: true },
)

function applyTemplate(task: string) {
  form.instruction = task
  if (!form.name.trim()) form.name = task
  refreshPreview()
}

function toggleDay(id: string) {
  if (form.weekdays.includes(id)) form.weekdays = form.weekdays.filter((d) => d !== id)
  else form.weekdays = [...form.weekdays, id]
  refreshPreview()
}

function validate() {
  if (!form.name.trim()) return '请填写任务名称'
  if (!form.instruction.trim()) return '请填写分析指令'
  if (form.frequency === 'weekly' && !form.weekdays.length) return '请选择至少一天作为每周执行日'
  if (form.frequency === 'interval' && (!form.interval_hours || form.interval_hours < 1)) return '间隔小时数至少为 1'
  if ((form.frequency === 'daily' || form.frequency === 'weekly') && !form.run_time) return '请选择执行时间'
  const wh = form.webhook_url.trim()
  if (wh && !/^https?:\/\/\S+/.test(wh)) return 'Webhook 地址需以 http:// 或 https:// 开头'
  return ''
}

async function handleTestWebhook() {
  const wh = form.webhook_url.trim()
  if (!wh || testingWebhook.value) return
  testingWebhook.value = true
  webhookFeedback.value = null
  try {
    const res = await testScheduleWebhook(wh)
    webhookFeedback.value = {
      ok: !!res.ok,
      text: res.message || (res.ok ? '测试推送成功' : '测试推送失败'),
    }
  } catch (e: any) {
    webhookFeedback.value = {
      ok: false,
      text: e?.response?.data?.message || e?.message || '测试推送失败',
    }
  } finally {
    testingWebhook.value = false
  }
}

async function refreshPreview() {
  try {
    const res = await previewSchedule({
      window_spec: form.window_spec,
      frequency: form.frequency,
      run_time: form.run_time,
      weekdays: form.weekdays,
      interval_hours: form.interval_hours,
      notify_policy: form.notify_policy,
    })
    preview.value = res.data
  } catch {
    preview.value = null
  }
}

async function onSubmit() {
  if (saving.value || locked) return
  locked = true
  const msg = validate()
  if (msg) {
    error.value = msg
    locked = false
    return
  }
  saving.value = true
  error.value = ''
  const payload = {
    name: form.name.trim(),
    scenario: form.scenario,
    instruction: form.instruction.trim(),
    window_spec: form.window_spec,
    frequency: form.frequency,
    run_time: form.run_time,
    weekdays: form.weekdays,
    interval_hours: form.interval_hours,
    timezone: 'Asia/Shanghai',
    notify_policy: form.notify_policy,
    webhook_url: form.webhook_url.trim() || null,
    ml_radar_trigger: form.scenario === 'led' ? !!form.ml_radar_trigger : false,
    ml_min_risk_score: Math.max(20, Math.min(95, Number(form.ml_min_risk_score || 55))),
    enabled: props.task?.enabled ?? true,
  }
  try {
    const res = isEdit.value ? await updateSchedule(props.task.id, payload) : await createSchedule(payload)
    if (!res.ok) {
      error.value = res.message || '保存失败'
      return
    }
    emit('saved', res.data)
    emit('close')
  } catch (e: any) {
    error.value = e?.response?.data?.message || e?.message || '保存失败'
  } finally {
    saving.value = false
    locked = false
  }
}
</script>

<template>
  <div v-if="open" class="dlg-mask" data-qa="schedule-dialog" @click.self="!saving && emit('close')">
    <div class="dlg" role="dialog" aria-modal="true">
      <header class="dlg-head">
        <div>
          <h2>{{ title }}</h2>
          <p>配置 AI 持续关注的质量问题与执行计划。执行频率和每次分析的数据范围是分开的。</p>
        </div>
        <button class="icon-btn" type="button" :disabled="saving" @click="emit('close')" aria-label="关闭">×</button>
      </header>
      <div class="dlg-body">
        <section class="form-sec">
          <h3>基本信息</h3>
          <label>任务名称
            <input v-model="form.name" maxlength="80" placeholder="例如：早班 LED 封装巡检" @change="refreshPreview" />
          </label>
          <div class="field">
            <span>业务场景</span>
            <div class="seg">
              <button type="button" :class="{ on: form.scenario === 'led' }" @click="form.scenario = 'led'">LED 封装</button>
              <button type="button" :class="{ on: form.scenario === 'smt' }" @click="form.scenario = 'smt'">SMT 演示</button>
            </div>
          </div>
        </section>

        <section class="form-sec">
          <h3>分析内容</h3>
          <label>AI 分析指令
            <textarea v-model="form.instruction" rows="4" placeholder="用自然语言说明希望 AI 持续关注的质量问题"></textarea>
          </label>
          <div class="field">
            <span>推荐分析任务</span>
            <div class="tpls">
              <button type="button" v-for="item in QUICK_TASKS" :key="item.id" class="chip" @click="applyTemplate(item.task)">{{ item.label }}</button>
            </div>
          </div>
          <div class="field">
            <span>每次执行的数据时间范围</span>
            <div class="seg">
              <button type="button" :class="{ on: form.window_spec === '24h' }" @click="form.window_spec = '24h'; refreshPreview()">最近 24 小时</button>
              <button type="button" :class="{ on: form.window_spec === '7d' }" @click="form.window_spec = '7d'; refreshPreview()">最近 7 天</button>
              <button type="button" :class="{ on: form.window_spec === '30d' }" @click="form.window_spec = '30d'; refreshPreview()">最近 30 天</button>
            </div>
          </div>
        </section>

        <section class="form-sec">
          <h3>执行计划</h3>
          <div class="field">
            <span>执行频率</span>
            <div class="seg">
              <button type="button" :class="{ on: form.frequency === 'daily' }" @click="form.frequency = 'daily'; refreshPreview()">每天指定时间</button>
              <button type="button" :class="{ on: form.frequency === 'weekly' }" @click="form.frequency = 'weekly'; refreshPreview()">每周指定星期</button>
              <button type="button" :class="{ on: form.frequency === 'interval' }" @click="form.frequency = 'interval'; refreshPreview()">每隔指定小时</button>
            </div>
          </div>
          <label v-if="form.frequency === 'daily' || form.frequency === 'weekly'">执行时间（Asia/Shanghai）
            <input type="time" v-model="form.run_time" @change="refreshPreview" />
          </label>
          <div class="field" v-if="form.frequency === 'weekly'">
            <span>执行星期</span>
            <div class="tpls">
              <button type="button" class="chip" v-for="d in WEEKDAYS" :key="d.id" :class="{ on: form.weekdays.includes(d.id) }" @click="toggleDay(d.id)">{{ d.label }}</button>
            </div>
          </div>
          <label v-if="form.frequency === 'interval'">间隔小时
            <input type="number" min="1" max="168" v-model.number="form.interval_hours" @change="refreshPreview" />
          </label>
          <div class="field" v-if="form.scenario === 'led'">
            <span>ML 雷达前置触发（业界模式：先扫机台漂移，再唤醒 AI 深查）</span>
            <div class="seg">
              <button type="button" :class="{ on: !form.ml_radar_trigger }" @click="form.ml_radar_trigger = false">常规全量巡检</button>
              <button type="button" :class="{ on: form.ml_radar_trigger }" @click="form.ml_radar_trigger = true">ML 雷达高风险触发</button>
            </div>
          </div>
          <label v-if="form.scenario === 'led' && form.ml_radar_trigger">触发 AI 深查的风险分阈值（20–95，默认 55；无高风险漂移时跳过 AI 节省算力）
            <input type="number" min="20" max="95" step="5" v-model.number="form.ml_min_risk_score" />
          </label>
          <div class="plan-box" data-qa="plan-summary">
            <strong>执行计划摘要</strong>
            <p>{{ preview?.plan_summary || '填写后将显示下次预计执行时间。' }}</p>
          </div>
        </section>

        <section class="form-sec">
          <h3>通知策略</h3>
          <div class="field">
            <div class="seg">
              <button type="button" :class="{ on: form.notify_policy === 'new_or_worsened' }" @click="form.notify_policy = 'new_or_worsened'; refreshPreview()">仅在新增风险或风险恶化时提醒</button>
              <button type="button" :class="{ on: form.notify_policy === 'none' }" @click="form.notify_policy = 'none'; refreshPreview()">不产生提醒</button>
            </div>
          </div>
          <label v-if="form.notify_policy !== 'none'">外部 Webhook 推送地址（可选，自动识别企微 / 钉钉 / 飞书 / 通用 JSON）
            <div style="display: flex; gap: 8px; align-items: center; margin-top: 4px">
              <input
                v-model="form.webhook_url"
                style="flex: 1"
                placeholder="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=..."
              />
              <button
                type="button"
                class="btn ghost"
                :disabled="!form.webhook_url.trim() || testingWebhook"
                @click="handleTestWebhook"
              >
                {{ testingWebhook ? '发送中…' : '测试推送' }}
              </button>
            </div>
          </label>
          <p
            v-if="webhookFeedback"
            class="note"
            :style="{ color: webhookFeedback.ok ? 'var(--ok, #1b7f4d)' : 'var(--danger, #c0392b)' }"
          >
            {{ webhookFeedback.text }}
          </p>
          <p class="note">
            {{
              form.webhook_url.trim() && form.notify_policy !== 'none'
                ? '发现新增风险或已有风险恶化时，将同步推送到上述 Webhook 并写入站内风险中心。'
                : (preview?.notify_note || '发现新增风险或已有风险恶化时，将写入站内风险事件。填写 Webhook 可同步推送至外部群机器人。')
            }}
          </p>
        </section>
        <p v-if="error" class="error-text">{{ error }}</p>
      </div>
      <footer class="dlg-foot">
        <button class="btn ghost" type="button" :disabled="saving" @click="emit('close')">取消</button>
        <button class="btn primary" type="button" data-qa="schedule-save" :disabled="saving" @click="onSubmit">
          {{ saving ? '保存中…' : (isEdit ? '保存修改' : '创建任务') }}
        </button>
      </footer>
    </div>
  </div>
</template>
