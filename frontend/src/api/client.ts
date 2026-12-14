import axios from 'axios'

export const api = axios.create({
  baseURL: '/api',
  timeout: 120000,
  withCredentials: true,
})

export type Envelope<T> = {
  ok: boolean
  data: T
  message: string
  data_source: string
  data_source_label: string
  gaps: string[]
  disclaimer: string
  rule_disclaimer: string
  model_disclaimer?: string
  cached?: boolean
  cache_ttl_sec?: number | null
  cached_at?: string | null
}

export async function getHealth() {
  const { data } = await api.get<Envelope<any>>('/health')
  return data
}

export async function getAuthMe() {
  const { data } = await api.get<Envelope<any>>('/auth/me')
  return data
}

export async function loginAuth(payload: { username: string; password: string }) {
  const { data } = await api.post<Envelope<any>>('/auth/login', payload)
  return data
}

export async function logoutAuth() {
  const { data } = await api.post<Envelope<any>>('/auth/logout')
  return data
}

export async function changePassword(payload: { old_password: string; new_password: string }) {
  const { data } = await api.post<Envelope<any>>('/auth/change-password', payload)
  return data
}

export async function listAdminUsers() {
  const { data } = await api.get<Envelope<any>>('/admin/users')
  return data
}

export async function createAdminUser(payload: {
  username: string
  display_name: string
  password: string
  role: string
  allowed_scenarios: string[]
  must_change_password?: boolean
}) {
  const { data } = await api.post<Envelope<any>>('/admin/users', payload)
  return data
}

export async function updateAdminUser(userId: string, payload: Record<string, unknown>) {
  const { data } = await api.patch<Envelope<any>>(`/admin/users/${userId}`, payload)
  return data
}

export async function resetAdminUserPassword(userId: string, payload: { new_password: string; must_change_password?: boolean }) {
  const { data } = await api.post<Envelope<any>>(`/admin/users/${userId}/reset-password`, payload)
  return data
}

export async function kickAdminUser(userId: string) {
  const { data } = await api.post<Envelope<any>>(`/admin/users/${userId}/kick`)
  return data
}

export async function listAuditLogs(params: Record<string, unknown> = {}) {
  const { data } = await api.get<Envelope<any>>('/admin/audit-logs', { params })
  return data
}

export async function getMLStatus() {
  const { data } = await api.get<Envelope<any>>('/ml/status')
  return data
}

export async function getMLForecast(params: Record<string, unknown> = {}) {
  const { data } = await api.get<Envelope<any>>('/ml/forecast', { params })
  return data
}

export async function trainMLModels(payload: { refresh_snapshot?: boolean; pages_per_process?: number } = {}) {
  const { data } = await api.post<Envelope<any>>('/ml/train', payload)
  return data
}

export async function submitMLFeedback(payload: {
  equip_id: string
  check_item: string
  verdict: 'confirmed' | 'false_positive' | 'resolved'
  note?: string
  part_model?: string
  risk_score?: number
  pred_fmin_p15?: number
  spec_low?: number
  sync_memory?: boolean
}) {
  const { data } = await api.post<Envelope<any>>('/ml/feedback', payload)
  return data
}

export async function listMLFeedback(params: Record<string, unknown> = {}) {
  const { data } = await api.get<Envelope<any>>('/ml/feedback', { params })
  return data
}

export async function getMLRoi(days = 30) {
  const { data } = await api.get<Envelope<any>>('/ml/roi', { params: { days } })
  return data
}

export async function getMLRetrainSchedule() {
  const { data } = await api.get<Envelope<any>>('/ml/retrain-schedule')
  return data
}

export async function updateMLRetrainSchedule(payload: {
  enabled: boolean
  frequency: 'daily' | 'weekly'
  weekday: string
  run_time: string
  pages_per_process: number
}) {
  const { data } = await api.put<Envelope<any>>('/ml/retrain-schedule', payload)
  return data
}

export async function getPowderMLForecast(params: Record<string, unknown> = {}) {
  const { data } = await api.get<Envelope<any>>('/ml/powder/forecast', { params })
  return data
}

export async function trainPowderMLModels(payload: { refresh_snapshot?: boolean; days?: number } = {}) {
  const { data } = await api.post<Envelope<any>>('/ml/powder/train', payload)
  return data
}

export async function recommendPowderRecipe(payload: {
  product_type: string
  chip_spec?: string
  holder_size?: string
  glue_family?: string
  plan_qty?: number
}) {
  const { data } = await api.post<Envelope<any>>('/ml/powder/recommend', payload)
  return data
}

export async function getSamples(params: Record<string, unknown>) {
  const { data } = await api.get<Envelope<any>>('/samples', { params })
  return data
}

export async function predict(payload: Record<string, unknown>) {
  const { data } = await api.post<Envelope<any>>('/predict', payload)
  return data
}

export async function getPredictions(params: Record<string, unknown> = {}) {
  const { data } = await api.get<Envelope<any>>('/predictions', { params })
  return data
}

export async function getPrediction(id: number) {
  const { data } = await api.get<Envelope<any>>(`/predictions/${id}`)
  return data
}

export async function getShap(id: number) {
  const { data } = await api.get<Envelope<any>>(`/predictions/${id}/shap`)
  return data
}

export async function getEvidence(params: Record<string, unknown>) {
  const { data } = await api.get<Envelope<any>>('/evidence', { params })
  return data
}

export async function diagnose(predictionId: number) {
  const { data } = await api.post<Envelope<any>>('/agent/diagnose', { prediction_id: predictionId })
  return data
}

export async function getMetrics() {
  const { data } = await api.get<Envelope<any>>('/metrics', { params: { scenario: 'pull_force' } })
  return data
}

export function statusTag(status?: string) {
  if (status === '预计超限') return 'danger'
  if (status === '接近边界') return 'warning'
  if (status === '预计规格内') return 'success'
  return 'info'
}

export async function getScenarios() {
  const { data } = await api.get<Envelope<any>>('/scenarios')
  return data
}

export async function getQualityOverview(params: Record<string, unknown>) {
  const { data } = await api.get<Envelope<any>>('/quality/overview', { params })
  return data
}

export async function getQualityCases() {
  const { data } = await api.get<Envelope<any>>('/quality/cases')
  return data
}

export async function analyzeQuality(payload: Record<string, unknown>) {
  const { data } = await api.post<Envelope<any>>('/agent/analyze', payload)
  return data
}

export async function getAnalysisJob(jobId: string) {
  const { data } = await api.get<Envelope<any>>(`/agent/jobs/${jobId}`)
  return data
}

export async function cancelAnalysisJob(jobId: string) {
  const { data } = await api.post<Envelope<any>>(`/agent/jobs/${jobId}/cancel`)
  return data
}

export async function retryAnalysisJob(jobId: string) {
  const { data } = await api.post<Envelope<any>>(`/agent/jobs/${jobId}/retry`)
  return data
}

export async function respondAnalysisJob(
  jobId: string,
  payload: {
    interaction_id?: string
    decision?: 'reply' | 'approve' | 'reject'
    selected_option?: string
    text?: string
  },
) {
  const { data } = await api.post<Envelope<any>>(`/agent/jobs/${jobId}/respond`, payload)
  return data
}

export async function getAnalysis(id: number) {
  const { data } = await api.get<Envelope<any>>(`/analyses/${id}`)
  return data
}

export async function listAnalyses() {
  const { data } = await api.get<Envelope<any>>('/analyses')
  return data
}

export function riskTag(level?: string) {
  if (level === 'high') return 'danger'
  if (level === 'medium') return 'warning'
  return 'info'
}

export function kindTag(kind?: string) {
  if (kind === '已发生异常') return 'danger'
  if (kind === '潜在风险') return 'warning'
  if (kind === '暂无法判断') return 'info'
  return 'info'
}

export function levelLabel(level?: string) {
  if (level === 'high') return '高'
  if (level === 'medium') return '中'
  if (level === 'low') return '低'
  return level || '—'
}

export const TOOL_LABELS: Record<string, string> = {
  get_yield_summary: '总体检验合格率',
  get_yield_trend: '合格率趋势',
  get_defect_distribution: '不良类型分布',
  group_quality_metrics: '分组质量统计',
  compare_quality_metrics: '质量对比',
  get_batch_trace: '批次有限追溯',
  get_process_parameters: '工艺参数查询',
  detect_trend_anomaly: '趋势异常识别',
  evaluate_quality_rules: '质量规则判断',
  search_quality_knowledge: '工艺知识检索',
  analyze_measurement_process: '测量值过程分析',
  ask_user_clarification: '人工澄清确认',
  propose_scheduled_patrol: '审批创建巡检任务',
  run_skill_script: '审批执行技能脚本',
  save_memory: '写入长期记忆',
  search_historical_risks: '查询历史风险台账',
  load_skill: '加载分析技能 SOP',
  predict_quality_ml: '运行真实 MOM 机器学习预测与漂移预警',
  predict_powder_ml: '运行配粉比例异常检测与配方参考',
  update_plan: '更新排查进度清单',
  propose_analysis_plan: '审批排查计划',
}

export const QUICK_TASKS = [
  { id: 'overview', label: '分析近期生产质量', task: '分析近期生产质量' },
  { id: 'risk', label: '识别潜在质量风险', task: '识别潜在质量风险' },
  { id: 'yield_drop', label: '分析良率下降原因', task: '分析良率下降原因' },
  { id: 'equipment', label: '对比不同设备质量表现', task: '对比不同设备质量表现' },
  { id: 'trend', label: '分析拉力、推力质量趋势', task: '分析拉力、推力质量趋势' },
  { id: 'batch', label: '排查异常产品及批次', task: '排查异常产品及批次' },
]


export async function listConversations() {
  const { data } = await api.get<Envelope<any>>('/conversations')
  return data
}

export async function createConversation(payload: Record<string, unknown> = {}) {
  const { data } = await api.post<Envelope<any>>('/conversations', payload)
  return data
}

export async function getConversation(id: string) {
  const { data } = await api.get<Envelope<any>>(`/conversations/${id}`)
  return data
}

export async function renameConversation(id: string, title: string) {
  const { data } = await api.patch<Envelope<any>>(`/conversations/${id}`, { title })
  return data
}

export async function deleteConversation(id: string) {
  const { data } = await api.delete<Envelope<any>>(`/conversations/${id}`)
  return data
}

export async function getConversationContext(id: string) {
  const { data } = await api.get<Envelope<any>>(`/conversations/${id}/context`)
  return data
}

export async function compactConversation(id: string) {
  const { data } = await api.post<Envelope<any>>(`/conversations/${id}/compact`)
  return data
}

export async function getAgentTraces(params: Record<string, unknown> = {}) {
  const { data } = await api.get<Envelope<any>>('/traces', { params })
  return data
}

export async function testScheduleWebhook(webhook_url: string) {
  const { data } = await api.post<Envelope<any>>('/schedules/test-webhook', { webhook_url })
  return data
}

export async function createSchedule(payload: Record<string, unknown>) {
  const { data } = await api.post<Envelope<any>>('/schedules', payload)
  return data
}

export async function updateSchedule(id: string, payload: Record<string, unknown>) {
  const { data } = await api.patch<Envelope<any>>(`/schedules/${id}`, payload)
  return data
}

export async function deleteSchedule(id: string) {
  const { data } = await api.delete<Envelope<any>>(`/schedules/${id}`)
  return data
}

export async function runSchedule(id: string) {
  const { data } = await api.post<Envelope<any>>(`/schedules/${id}/run`)
  return data
}

export async function getSchedule(id: string) {
  const { data } = await api.get<Envelope<any>>(`/schedules/${id}`)
  return data
}

export async function listRiskEvents(params: Record<string, unknown> = {}) {
  const { data } = await api.get<Envelope<any>>('/risk-events', { params })
  return data
}

export interface RiskDashboardSummary {
  today_new_count: number
  pending_count: number
  tracking_count: number
  open_high_count: number
  open_count: number
  closed_count: number
  total_count: number
  trend_7d_total: number
  trend_30d_total: number
}

export interface RiskTrendPoint {
  date: string
  label: string
  count: number
}

export interface RiskDashboardEvent {
  id: string
  scenario: string
  scenario_label?: string
  title: string
  object?: string
  object_display?: string
  kind?: string
  severity?: 'high' | 'medium' | 'low' | string
  severity_label?: string
  status: 'pending' | 'tracking' | 'closed' | string
  status_label?: string
  evidence?: string
  evidence_source?: string
  check_item?: string
  rule_label?: string
  first_seen_at?: string
  first_seen_at_shanghai?: string | null
  first_seen_day?: string | null
  last_seen_at?: string
  last_seen_at_shanghai?: string | null
  occurrence_count?: number
  relation?: string
  relation_label?: string
  conversation_id?: string | null
  analysis_id?: number | null
  schedule_task_id?: string | null
  details?: Record<string, any> | null
}

export interface RiskDashboardData {
  scenario: 'led' | 'smt' | string
  scenario_label: string
  timezone: string
  today: string
  generated_at: string
  generated_at_shanghai: string | null
  summary: RiskDashboardSummary
  priority_events: RiskDashboardEvent[]
  priority_total: number
  priority_limit: number
  priority_has_more: boolean
  daily_trend: RiskTrendPoint[]
  selected_day: string | null
  day_events: RiskDashboardEvent[]
  day_total: number
  day_limit: number
  day_has_more: boolean
}

export async function getRiskDashboard(
  params: {
    scenario: 'led' | 'smt'
    day?: string
    priority_limit?: number
    day_limit?: number
  },
  signal?: AbortSignal,
) {
  const { data } = await api.get<Envelope<RiskDashboardData>>('/risk-events/dashboard', {
    params,
    signal,
  })
  return data
}

export async function getRiskOverview() {
  const { data } = await api.get<Envelope<any>>('/risk-events/overview')
  return data
}

export async function updateRiskEvent(id: string, status: string) {
  const { data } = await api.patch<Envelope<any>>(`/risk-events/${id}`, { status })
  return data
}

export async function listSchedules(params: Record<string, unknown> = {}) {
  const { data } = await api.get<Envelope<any>>('/schedules', { params })
  return data
}

export async function getScheduleOverview() {
  const { data } = await api.get<Envelope<any>>('/schedules/overview')
  return data
}

export async function previewSchedule(payload: Record<string, unknown>) {
  const { data } = await api.post<Envelope<any>>('/schedules/preview', payload)
  return data
}

export async function getScheduleRun(taskId: string, runId: string) {
  const { data } = await api.get<Envelope<any>>(`/schedules/${taskId}/runs/${runId}`)
  return data
}

export async function retryScheduleRun(taskId: string, runId: string) {
  const { data } = await api.post<Envelope<any>>(`/schedules/${taskId}/runs/${runId}/retry`)
  return data
}

export async function getScheduleRisks(taskId: string) {
  const { data } = await api.get<Envelope<any>>(`/schedules/${taskId}/risks`)
  return data
}

export async function getRiskEvent(id: string) {
  const { data } = await api.get<Envelope<any>>(`/risk-events/${id}`)
  return data
}


export async function listKnowledgeDocuments(params: Record<string, unknown> = {}) {
  const { data } = await api.get<Envelope<any>>('/knowledge/documents', { params })
  return data
}

export async function getKnowledgeDocument(id: string) {
  const { data } = await api.get<Envelope<any>>(`/knowledge/documents/${id}`)
  return data
}

export async function uploadKnowledgeDocument(payload: { file: File; title: string; scenario: string; doc_type: string }) {
  const form = new FormData()
  form.append('file', payload.file)
  form.append('title', payload.title)
  form.append('scenario', payload.scenario)
  form.append('doc_type', payload.doc_type)
  const { data } = await api.post<Envelope<any>>('/knowledge/documents', form)
  return data
}

export async function deleteKnowledgeDocument(id: string) {
  const { data } = await api.delete<Envelope<any>>(`/knowledge/documents/${id}`)
  return data
}

export async function searchKnowledgeDocuments(params: Record<string, unknown> = {}) {
  const { data } = await api.get<Envelope<any>>('/knowledge/search', { params })
  return data
}

export async function listMemories(params: Record<string, unknown> = {}) {
  const { data } = await api.get<Envelope<any>>('/memories', { params })
  return data
}

export async function createMemory(payload: {
  content: string
  category?: string
  scenario?: string
  scope?: 'personal' | 'team'
  ttl_days?: number | null
}) {
  const { data } = await api.post<Envelope<any>>('/memories', payload)
  return data
}

export async function updateMemory(id: string, payload: Record<string, unknown>) {
  const { data } = await api.patch<Envelope<any>>(`/memories/${id}`, payload)
  return data
}

export async function deleteMemory(id: string) {
  const { data } = await api.delete<Envelope<any>>(`/memories/${id}`)
  return data
}

export async function listSkills(params: Record<string, unknown> = {}) {
  const { data } = await api.get<Envelope<any>>('/skills', { params })
  return data
}

export async function getSkill(name: string) {
  const { data } = await api.get<Envelope<any>>(`/skills/${encodeURIComponent(name)}`)
  return data
}

export async function createSkill(payload: Record<string, unknown>) {
  const { data } = await api.post<Envelope<any>>('/skills', payload)
  return data
}

export async function updateSkill(name: string, payload: Record<string, unknown>) {
  const { data } = await api.patch<Envelope<any>>(`/skills/${encodeURIComponent(name)}`, payload)
  return data
}

export async function deleteSkill(name: string) {
  const { data } = await api.delete<Envelope<any>>(`/skills/${encodeURIComponent(name)}`)
  return data
}

export async function previewSkillUpload(file: File) {
  const form = new FormData()
  form.append('file', file)
  const { data } = await api.post<Envelope<any>>('/skills/preview/upload', form)
  return data
}

export async function installSkillUpload(file: File, overwrite = false, allowScripts = false) {
  const form = new FormData()
  form.append('file', file)
  form.append('overwrite', String(overwrite))
  form.append('allow_scripts', String(allowScripts))
  const { data } = await api.post<Envelope<any>>('/skills/install/upload', form)
  return data
}

export async function revokeSkillScripts(name: string) {
  const { data } = await api.post<Envelope<any>>(`/skills/${encodeURIComponent(name)}/revoke-scripts`)
  return data
}

export async function previewSkillUrl(url: string) {
  const { data } = await api.post<Envelope<any>>('/skills/preview/url', { url })
  return data
}

export async function installSkillUrl(url: string, overwrite = false) {
  const { data } = await api.post<Envelope<any>>('/skills/install/url', { url, overwrite })
  return data
}

export async function previewSkillMarkdown(content_md: string) {
  const { data } = await api.post<Envelope<any>>('/skills/preview/markdown', { content_md })
  return data
}

export async function generateSkillDraft(goal: string, scenario = 'led') {
  const { data } = await api.post<Envelope<any>>('/skills/generate', { goal, scenario })
  return data
}
